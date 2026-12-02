"""Web page: paste news text -> expected size of WTI crude's move over the next trading session.

Uses the Keras model trained in oil_news_model.ipynb. Inputs are the article text plus how volatile oil has
been recently (from live Yahoo prices, CL=F), the same two numbers the model was trained with. The output is
the expected size of the move, which is shown as a +/- range around the live price. The model does not predict
the direction: no model we tried could, from these articles.

Run:  .venv\\Scripts\\python app.py   then open http://127.0.0.1:5000
Run publicly:  powershell -ExecutionPolicy Bypass -File host_public.ps1   (app + Cloudflare Tunnel, prints a public URL)

The server (waitress) listens on 127.0.0.1 only. Public visitors reach it through the Cloudflare Tunnel,
so no router ports or firewall rules need to be opened.
"""
import json
import re
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf
from flask import Flask, jsonify, render_template, request
from sklearn.feature_extraction.text import TfidfVectorizer
from tensorflow.keras.models import load_model
from tensorflow.keras.preprocessing.sequence import pad_sequences
from tensorflow.keras.preprocessing.text import tokenizer_from_json

MODEL_DIR = Path(__file__).parent / "model"
TICKER = "CL=F"
SESSION_END = pd.Timedelta(hours=21)  # a daily close counts as known from 21:00 UTC (same rule as the training data)

metrics = json.loads((MODEL_DIR / "metrics.json").read_text())
model = load_model(MODEL_DIR / "oil_news_model.keras")
tokenizer = tokenizer_from_json((MODEL_DIR / "tokenizer.json").read_text())
NUM_MEAN = np.array(metrics["num_mean"])
NUM_STD = np.array(metrics["num_std"])

# ---- Similar past articles (used for the "news factor" and the related-articles list) ----
# TF-IDF over the full vocabulary (words + word pairs) of headline, standfirst and the start of the body.
# Each past article carries what oil did in the next session and how volatile the market was at the time.
K_NEIGHBOURS = 10     # how many similar articles feed the news factor
SHRINK = 0.1          # how quickly the news factor is trusted as similarity rises (tested on the 2023-26 hold-out:
                      # MAE 1.73 vs 1.67 for volatility alone and 1.84 for the constant baseline)

_articles = pd.read_csv(Path(__file__).parent / "guardian_oil_news_prices.csv",
                        usecols=["date", "title", "standfirst", "text", "url", "pct_change", "abs_move", "vol20"])
_articles = _articles.dropna(subset=["abs_move", "vol20", "title"]).reset_index(drop=True)


def _article_text(title, standfirst, body):
    standfirst = re.sub(r"<[^>]+>", "", standfirst if isinstance(standfirst, str) else "")
    body = body[:400] if isinstance(body, str) else ""
    return " . ".join(p for p in [title, standfirst, body] if p)


_vectorizer = TfidfVectorizer(min_df=2, max_df=0.5, ngram_range=(1, 2), sublinear_tf=True, stop_words="english")
_ref_matrix = _vectorizer.fit_transform(
    [_article_text(t, s, b) for t, s, b in zip(_articles["title"], _articles["standfirst"], _articles["text"])])
_ref_ratio = (_articles["abs_move"] / _articles["vol20"]).clip(lower=1e-3).values   # move relative to its market
_TYPICAL_RATIO = float(np.exp(np.mean(np.log(_ref_ratio))))   # geometric mean, so 1.0x = a normal da

def news_factor(text):
    """How big the next-session moves were after the most similar past articles, relative to how volatile the
    market was at the time (1.0 = a normal day for that market). Shrunk towards 1 when the matches are weak."""
    sims = (_ref_matrix @ _vectorizer.transform([text]).T).toarray().ravel()
    idx = np.argsort(-sims)[:K_NEIGHBOURS]
    w = sims[idx]
    if w.sum() <= 0:                                   # no words in common with any past article
        return 1.0, idx, sims
    neighbour = np.exp(np.sum(w * np.log(_ref_ratio[idx])) / w.sum()) / _TYPICAL_RATIO
    trust = w.mean() / (w.mean() + SHRINK)
    return float(trust * neighbour + (1 - trust)), idx, sims

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024   # reject huge request bodies
MAX_TEXT_CHARS = 20_000                         # the model only reads the first 100 tokens anyway
RATE_LIMIT, RATE_WINDOW = 20, 60                # predictions per visitor per minute
_cache = {}
_model_lock = threading.Lock()                  # waitress serves requests on several threads
_hits = defaultdict(deque)
_hits_lock = threading.Lock()


def client_ip():
    # Behind the Cloudflare Tunnel every request comes from 127.0.0.1; Cloudflare passes the visitor's IP in this
    # header. Safe to trust because the server only listens on 127.0.0.1.
    return request.headers.get("CF-Connecting-IP") or request.remote_addr or "?"


def rate_limited(ip):
    now = time.time()
    with _hits_lock:
        q = _hits[ip]
        while q and now - q[0] > RATE_WINDOW:
            q.popleft()
        if len(q) >= RATE_LIMIT:
            return True
        q.append(now)
        if len(_hits) > 10_000:                 # don't let the table grow forever
            for k in [k for k, v in _hits.items() if not v]:
                del _hits[k]
        return False


@app.after_request
def allow_local_pages(resp):
    """Let the page call /predict even when it's opened outside Flask (as a file, or from a
    VS Code / Live Server preview on another port)."""
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    resp.headers["Access-Control-Allow-Methods"] = "POST, OPTIONS"
    return resp


def cached(key, ttl, fn):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    value = fn()
    _cache[key] = (time.time(), value)
    return value


def _current_price():
    """Latest WTI price (1-minute bars). Returns (price, bar_time_utc)."""
    for interval, period in [("1m", "1d"), ("1m", "5d"), ("1h", "1mo")]:  # weekends: fall back further
        d = yf.download(TICKER, interval=interval, period=period, progress=False, auto_adjust=False)
        if not d.empty:
            close = d["Close"].squeeze("columns").dropna()
            if len(close):
                return float(close.iloc[-1]), close.index[-1].tz_convert("UTC")
    raise RuntimeError("Could not fetch WTI price from Yahoo Finance")


def _volatility():
    """vol20 = mean absolute daily % move over the last 20 completed sessions; last_move_abs = size of the last one."""
    d = yf.download(TICKER, interval="1d", period="3mo", progress=False, auto_adjust=False)
    close = d["Close"].squeeze("columns").dropna()
    close = close[close > 0]
    close.index = pd.DatetimeIndex(close.index).tz_localize(None).tz_localize("UTC") + SESSION_END
    close = close[close.index <= pd.Timestamp.now("UTC")]      # drop today's session if it hasn't closed yet
    ret = (close.pct_change() * 100).dropna()
    if len(ret) < 20:
        raise RuntimeError("Not enough daily price history from Yahoo Finance")
    return float(ret.abs().iloc[-20:].mean()), float(abs(ret.iloc[-1])), ret.index[-1]


@app.get("/")
def index():
    return render_template("index.html", m=metrics)


@app.post("/predict")
def predict():
    if rate_limited(client_ip()):
        return jsonify(error="Too many requests. Please wait a minute and try again."), 429
    body = request.get_json(silent=True)
    text = body.get("text", "") if isinstance(body, dict) else ""
    text = text.strip()[:MAX_TEXT_CHARS] if isinstance(text, str) else ""
    if not text:
        return jsonify(error="Enter some news text."), 400

    try:
        price, price_time = cached("price", 60, _current_price)
        vol20, last_move, _ = cached("vol", 600, _volatility)
    except Exception:  # network / Yahoo issues; don't show internal details to the public
        app.logger.exception("price fetch failed")
        return jsonify(error="Couldn't get the live oil price from Yahoo Finance. Try again in a minute."), 502

    # same preprocessing as the notebook: tokenize -> pad/truncate; log + standardize the volatility numbers
    seq = pad_sequences(tokenizer.texts_to_sequences([text]), maxlen=metrics["maxlen"],
                        padding="post", truncating="post")
    num = (np.array([[np.log(vol20), np.log1p(last_move)]]) - NUM_MEAN) / NUM_STD
    with _model_lock:
        base_move = float(np.expm1(model.predict([seq, num], verbose=0).ravel()[0]))   # from recent volatility

    # adjust by how oil moved after similar past articles
    factor, idx, sims = news_factor(text)
    move = base_move * factor

    now = pd.Timestamp.now("UTC")
    market_stale = (now - price_time) > pd.Timedelta(minutes=30)

    matched = [i for i in idx if sims[i] > 0]
    pct = _articles["pct_change"].values[matched]
    similar = [dict(title=str(_articles["title"][i]), date=str(_articles["date"][i])[:16], url=str(_articles["url"][i]),
                    pct=float(_articles["pct_change"][i]), sim=float(sims[i])) for i in matched[:5]]

    return jsonify(
        expected_move=move,
        base_move=base_move,
        news_factor=factor,
        neighbours=dict(n=len(pct), n_up=int((pct > 0).sum()),
                        median_move=float(np.median(pct)) if len(pct) else 0.0,
                        median_abs_move=float(np.median(np.abs(pct))) if len(pct) else 0.0),
        typical_move=metrics["median_move"],
        vol20=vol20,
        last_move=last_move,
        current_price=price,
        price_time=price_time.isoformat(),
        market_stale=bool(market_stale),
        low=price * (1 - move / 100),
        high=price * (1 + move / 100),
        as_of=now.isoformat(),
        similar=similar,
    )


@app.errorhandler(413)
def too_large(_):
    return jsonify(error="That text is too long."), 413


if __name__ == "__main__":
    import os
    from waitress import serve
    port = int(os.environ.get("PORT", "5000"))   # host_public.ps1 uses its own port so it can't clash with a local run
    print(f"Serving on http://127.0.0.1:{port}")
    serve(app, host="127.0.0.1", port=port, threads=8)
