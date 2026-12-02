"""Export the trained Keras model + tokenizer + reference articles into small files the browser can load.

Why: free Hugging Face Spaces no longer run Docker apps, so the model runs in the visitor's browser
instead (web/predict.js). The model is tiny (embedding -> average -> dense, plus a 2-input dense branch),
so its forward pass is a few lines of plain JavaScript; no TensorFlow needed on the page.

Run from the project root:  python3 tools/export_for_browser.py
Reads  ../model/* + ../guardian_oil_news_prices.csv   Writes web/model/*
Needs numpy, h5py, pandas, scikit-learn.
"""
import json
import zipfile
from pathlib import Path

import h5py
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT.parent / "model"
OUT = ROOT / "web" / "model"
OUT.mkdir(parents=True, exist_ok=True)

metrics = json.loads((SRC / "metrics.json").read_text())
NUM_WORDS = metrics["max_words"]          # 5000: tokenizer cutoff and embedding size
SIM_DIMS = 1000                           # app.py compares articles on the first 1000 TF-IDF columns


# ---- 1. weights -------------------------------------------------------------------------------
# The .keras file is a zip holding model.weights.h5. Layer names in the h5 (dense, dense_1, dense_2)
# don't match the config names, but every weight has a unique shape, so we pick them by shape.
with zipfile.ZipFile(SRC / "oil_news_model.keras") as z:
    z.extract("model.weights.h5", OUT.parent.parent / "tools" / "_tmp")
h5 = h5py.File(OUT.parent.parent / "tools" / "_tmp" / "model.weights.h5", "r")
by_shape = {}
for name in h5["layers"]:
    vars_ = h5["layers"][name]["vars"]
    if "0" in vars_:
        w = np.array(vars_["0"])
        b = np.array(vars_["1"]) if "1" in vars_ else None
        by_shape[w.shape] = (w, b)

emb, _ = by_shape[(NUM_WORDS, 16)]        # embedding table
w_txt, b_txt = by_shape[(16, 8)]          # pooled text -> 8 units, relu
w_txt2, b_txt2 = by_shape[(8, 1)]         # 8 units -> 1
w_vol, b_vol = by_shape[(2, 1)]           # volatility -> 1

r6 = lambda a: np.round(a.astype(np.float64), 7).tolist()
model = {
    "maxlen": metrics["maxlen"], "num_words": NUM_WORDS,
    "num_mean": metrics["num_mean"], "num_std": metrics["num_std"],
    "median_move": metrics["median_move"],
    "embedding": r6(emb), "w_txt": r6(w_txt), "b_txt": r6(b_txt),
    "w_txt2": r6(w_txt2), "b_txt2": r6(b_txt2), "w_vol": r6(w_vol), "b_vol": r6(b_vol),
}
(OUT / "model.json").write_text(json.dumps(model, separators=(",", ":")))

# ---- 2. tokenizer -----------------------------------------------------------------------------
# Only words with index < num_words matter: anything else becomes the OOV token (index 1), exactly as
# Keras' texts_to_sequences does when oov_token is set.
tcfg = json.loads((SRC / "tokenizer.json").read_text())["config"]
word_index = json.loads(tcfg["word_index"])
index_docs = {int(k): v for k, v in json.loads(tcfg["index_docs"]).items()}
vocab = {w: i for w, i in word_index.items() if i < NUM_WORDS}
idf = [float(np.log(1 + tcfg["document_count"] / (1 + index_docs.get(j, 0)))) for j in range(SIM_DIMS)]
tok = {"filters": tcfg["filters"], "lower": tcfg["lower"], "split": tcfg["split"],
       "oov_index": word_index[tcfg["oov_token"]], "vocab": vocab, "idf": idf}
(OUT / "tokenizer.json").write_text(json.dumps(tok, separators=(",", ":"), ensure_ascii=False))

# ---- 3. news index (app.py's news_factor + "most similar past articles") -----------------------
# Rebuilds app.py's TfidfVectorizer from the same CSV with the same settings, then exports what the
# browser needs to repeat vectorizer.transform() and the nearest-neighbour search. Needs scikit-learn + pandas.
import re
import pandas as pd
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer

articles = pd.read_csv(ROOT.parent / "guardian_oil_news_prices.csv",
                       usecols=["date", "title", "standfirst", "text", "url", "pct_change", "abs_move", "vol20"])
articles = articles.dropna(subset=["abs_move", "vol20", "title"]).reset_index(drop=True)


def article_text(title, standfirst, body):          # copied from app.py's _article_text
    standfirst = re.sub(r"<[^>]+>", "", standfirst if isinstance(standfirst, str) else "")
    body = body[:400] if isinstance(body, str) else ""
    return " . ".join(p for p in [title, standfirst, body] if p)


vectorizer = TfidfVectorizer(min_df=2, max_df=0.5, ngram_range=(1, 2), sublinear_tf=True, stop_words="english")
matrix = vectorizer.fit_transform(
    [article_text(t, s, b) for t, s, b in zip(articles["title"], articles["standfirst"], articles["text"])]).tocsr()
matrix.sort_indices()
ratio = (articles["abs_move"] / articles["vol20"]).clip(lower=1e-3).values
typical_ratio = float(np.exp(np.mean(np.log(ratio))))

# Analyzer settings the JS has to reproduce. Fail loudly if app.py's vectorizer ever changes shape.
assert vectorizer.token_pattern == r"(?u)\b\w\w+\b" and vectorizer.lowercase and vectorizer.norm == "l2"
assert vectorizer.smooth_idf and vectorizer.sublinear_tf and vectorizer.ngram_range == (1, 2)
assert matrix.data.min() > 0 and matrix.data.max() <= 1 + 1e-9

news = {
    "vocab": {t: int(i) for t, i in vectorizer.vocabulary_.items()},
    "idf": np.round(vectorizer.idf_, 9).tolist(),
    "stop_words": sorted(ENGLISH_STOP_WORDS),
    "k": 10, "shrink": 0.1,                              # K_NEIGHBOURS, SHRINK in app.py
    "typical_ratio": typical_ratio,
}
(OUT / "news.json").write_text(json.dumps(news, separators=(",", ":"), ensure_ascii=False))

# news.bin layout (little-endian):
#   uint32 n, uint32 nnz
#   uint32 offsets[n+1]     row i's entries live in [offsets[i], offsets[i+1])
#   uint32 cols[nnz]        70k+ terms, too many for uint16
#   uint16 vals[nnz]        TF-IDF value * 65535 (rows are L2-normalised, so values are in (0, 1])
#   float32 ratio[n]        abs_move / vol20 for each article (app.py's _ref_ratio)
n = matrix.shape[0]
with open(OUT / "news.bin", "wb") as f:
    f.write(np.array([n, matrix.nnz], dtype=np.uint32).tobytes())
    f.write(matrix.indptr.astype(np.uint32).tobytes())
    f.write(matrix.indices.astype(np.uint32).tobytes())
    f.write(np.round(matrix.data * 65535).astype(np.uint16).tobytes())
    f.write(ratio.astype(np.float32).tobytes())

meta = {"title": articles["title"].astype(str).tolist(), "date": articles["date"].astype(str).str[:16].tolist(),
        "url": articles["url"].astype(str).tolist(), "pct": np.round(articles["pct_change"].values, 6).tolist()}
(OUT / "news_meta.json").write_text(json.dumps(meta, separators=(",", ":"), ensure_ascii=False))

# the old similarity files (ref.bin / ref_meta.json) are no longer used by the page
for old in ("ref.bin", "ref_meta.json"):
    if (OUT / old).exists():
        (OUT / old).rename(ROOT / "tools" / "_tmp" / old)    # moved aside, not deleted

for p in sorted(OUT.iterdir()):
    print(f"{p.name:16s} {p.stat().st_size / 1e6:6.2f} MB")
