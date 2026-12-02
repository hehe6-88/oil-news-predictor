"""Check that web/predict.js gives the same answers as the real app.py.

Imports ../app.py itself (so the ground truth is the team's actual code: Keras model + news_factor),
runs it on a set of texts and volatility inputs, runs the JS port on the same inputs via Node
(tools/verify.mjs), and compares every number the page shows.

Run (venv with tensorflow==2.22.0, keras==3.15.1, scikit-learn, pandas, flask, yfinance):
    <venv>/bin/python tools/verify.py
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT.parent))
import app  # noqa: E402  (loads the model, tokenizer and fits the news vectorizer, like the server does)

from tensorflow.keras.preprocessing.sequence import pad_sequences  # noqa: E402

TEXTS = [
    "OPEC+ agrees surprise production cut of 1m barrels a day",
    "Oil prices slump as US inventories swell and demand fears grow; Brent falls below $70",
    "Iran threatens to close the Strait of Hormuz after tanker seized in the Gulf",
    "Saudi Aramco reports record quarterly profit",
    "zzzz qqqq xyzzy",                                     # nothing in common with any article -> factor 1.0
    "a",                                                    # a single 1-letter word: no tokens at all
    "the and of to",                                        # only stop words
    ("The price of crude oil rose sharply on Monday as traders weighed fresh sanctions, " * 12),  # long, repeats
    "Oil—prices (WTI) jumped 5% overnight!!! \"Shock\" as\tpipeline\nexplodes: Libya's output halted",
    "Russia’s invasion of Ukraine sends Brent crude past $100 — Europe scrambles for gas",  # curly quote, em dash
    "Café owners in São Paulo protest fuel costs; Petrobras cuts diesel price",            # accents
    "Biden releases 50m barrels from the Strategic Petroleum Reserve",
]
VOLS = [(1.2, 0.5), (2.8, 4.1), (0.6, 0.05), (1.9, 1.3)]

cases = []
for i, text in enumerate(TEXTS):
    vol20, last = VOLS[i % len(VOLS)]
    # identical to app.py's /predict, minus the live price fetch
    seq = pad_sequences(app.tokenizer.texts_to_sequences([text]), maxlen=app.metrics["maxlen"],
                        padding="post", truncating="post")
    num = (np.array([[np.log(vol20), np.log1p(last)]]) - app.NUM_MEAN) / app.NUM_STD
    base = float(np.expm1(app.model.predict([seq, num], verbose=0).ravel()[0]))
    factor, idx, sims = app.news_factor(text)
    matched = [int(i) for i in idx if sims[i] > 0]
    pct = app._articles["pct_change"].values[matched]
    cases.append(dict(
        text=text, vol20=vol20, last=last, base=base, factor=factor, move=base * factor,
        top=[int(i) for i in idx], top_sims=[float(sims[i]) for i in idx], similar=matched[:5],
        n=len(pct), n_up=int((pct > 0).sum()),
        median_move=float(np.median(pct)) if len(pct) else 0.0,
        median_abs=float(np.median(np.abs(pct))) if len(pct) else 0.0,
        titles=[str(app._articles["title"][i]) for i in matched[:5]],
    ))

js = json.loads(subprocess.run(["node", str(ROOT / "tools" / "verify.mjs")], input=json.dumps(cases),
                               capture_output=True, text=True, check=True).stdout)

def positive(r):
    """The top-10 articles with similarity > 0, in order (these drive the factor and the list)."""
    return [i for i, s in zip(r["top"], r["top_sims"]) if s > 0]


ok = True
for c, j in zip(cases, js):
    checks = {
        "base": abs(c["base"] - j["base"]) < 1e-4,
        "factor": abs(c["factor"] - j["factor"]) < 1e-4,
        "move": abs(c["move"] - j["move"]) < 1e-4,
        # top-10 must be the same articles; positive-similarity ones in the same order (they're what's shown).
        # Zero-similarity padding can come in any order: numpy's argsort doesn't order ties.
        "top10": positive(c) == positive(j),
        "sims": max(abs(a - b) for a, b in zip(sorted(c["top_sims"]), sorted(j["top_sims"]))) < 1e-3,
        "shown5": c["similar"] == j["similar"],
        "counts": (c["n"], c["n_up"]) == (j["n"], j["n_up"]),
        "medians": abs(c["median_move"] - j["median_move"]) < 1e-5 and abs(c["median_abs"] - j["median_abs"]) < 1e-5,
        "titles": c["titles"] == j["titles"],
    }
    good = all(checks.values())
    ok &= good
    bad = [k for k, v in checks.items() if not v]
    print(f"{'PASS' if good else 'FAIL ' + ','.join(bad)}  base {c['base']:.4f}/{j['base']:.4f}  "
          f"factor {c['factor']:.5f}/{j['factor']:.5f}  move ±{c['move']:.4f}/±{j['move']:.4f}  "
          f"rose {c['n_up']}/{c['n']}  | {c['text'][:48]!r}")
print("\nALL PASS (app.py / js)" if ok else "\nSOME FAILED")
raise SystemExit(0 if ok else 1)
