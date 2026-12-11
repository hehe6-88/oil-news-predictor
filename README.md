---
title: Oil News Move Predictor
sdk: docker
app_port: 7860
pinned: false
---

# NewsPrice: Can the news predict oil prices?

NewsPrice tests whether Guardian news articles can predict how WTI crude oil (CL=F) moves next. We collected
**10,294 oil-related articles from 2005 to 2026**, labeled each one with what oil did after it was published, and trained
text models (Keras dense networks, LSTMs, TF-IDF + logistic regression) against honest baselines. The best model is served
in a Flask web app: paste a headline and get the expected size of oil's move over the next trading session.

**Live demo:** https://oil-news-predictor.netlify.app

> Team project for I320D at UT Austin, Fall 2026. Team **WiNHA**: Warren F., Natalie M.,
> Zixuan (Helen) Liu, Arif. See [Credits](#credits).

## Results at a glance

| Question | Finding |
|---|---|
| Can article text predict the **direction** of oil's move? | **No.** About 50% accuracy at every horizon tested (next hour, same day, next day). |
| Can we predict the **size** of the next day's move? | **Yes.** Test MAE **1.67** vs **1.84** for a constant baseline (**8.9% lower**), big-move AUC **0.70** (0.5 = random). |
| Does the **text** add anything beyond recent price volatility? | **Not measurably.** A price-only model scores the same (MAE 1.67, AUC 0.70). |
| Does **FinBERT** (a finance-trained transformer) do better? | **Only on text alone.** It beats our from-scratch text models (MAE 1.80 vs 1.85) but adds nothing once volatility is included, and it can't predict direction either (fine-tuned: 46.7% accuracy). |

Why the text doesn't help: by the time a newspaper publishes a story, traders have already reacted to the same news from wire
services. Turbulent weeks produce both big moves *and* dramatic headlines, so the words don't say anything the price history
doesn't already say. To make text useful, it would need to arrive *before* the market reacts (timestamped wire headlines,
OPEC/EIA announcements) and be paired with minute-level prices.

## Data

- **Articles:** Guardian Open Platform API. Articles with "oil" in the headline or standfirst, excluding non-crude meanings
  (olive oil, oil painting...) and sections that never cover the oil market (food, lifestyle, art). Input text = headline +
  standfirst + start of the body.
- **Prices:** daily WTI futures closes (CL=F) from Yahoo Finance via `yfinance`.
- **Label:** the size of WTI's move over the **next full trading session** after publication (first close after the article
  → the close after that), so the label contains no price movement from before the article.
- **Extra inputs known at publication time:** `vol20` (mean absolute daily move over the last 20 sessions) and
  `last_move_abs` (size of the last session's move).
- Built by `api_testing.ipynb` → `guardian_oil_news_prices.csv`.

## Approach

- **Chronological split**, never random: train on the oldest 80% (2005 to Sept 2023), test on the newest 20% (Sept 2023 to
  Nov 2026). The newest 10% of the training set is the validation set, and the model is chosen on validation only.
- **Target:** `log(1 + abs_move)` with an MAE loss, so the few 10 to 40% days (2008, 2020, 2026) don't dominate.
- **Models compared** (`oil_news_model.ipynb`):

| Model | Val MAE | Test MAE | Test big-move AUC |
|---|---|---|---|
| Price-only reference (no text) | 1.302 | 1.673 | 0.699 |
| **Text + volatility (dense), chosen** | 1.303 | 1.675 | 0.699 |
| Text only (dense) | 1.413 | 1.848 | 0.494 |
| Constant baseline | 1.415 | 1.838 | 0.500 |
| Text + volatility (LSTM) | 1.434 | 1.811 | 0.596 |

- **Main model:** two inputs added together, a linear path from the volatility numbers and a regularized text path
  (embedding → global average pooling → dropout → dense), so the text can only nudge the volatility estimate.

## FinBERT comparison

`finbert_comparison.ipynb` repeats the experiment with **FinBERT** (`ProsusAI/finbert`), keeping the data, split, validation
set and metrics identical. FinBERT is used three ways: its sentiment scores, its frozen 768-number embeddings, and full
fine-tuning (PyTorch, ~5 min per epoch on an Apple-silicon GPU). It also checks that FinBERT got a fair shot (headline-only
input, `[CLS]` pooling, linear probes).

| Model | Val MAE | Test MAE | Test big-move AUC |
|---|---|---|---|
| FinBERT fine-tuned + volatility | 1.301 | 1.669 | 0.698 |
| Price-only reference (no text) | 1.303 | 1.672 | 0.698 |
| FinBERT embedding + volatility | 1.307 | 1.669 | 0.702 |
| FinBERT embedding, ridge (text only) | n/a | 1.797 | 0.543 |
| FinBERT fine-tuned, text only | 1.388 | 1.806 | 0.526 |
| Text only (dense, ours) | 1.413 | 1.848 | 0.494 |
| Constant baseline | 1.415 | 1.838 | 0.500 |

Direction of the next session (test): majority class 52.4%; FinBERT sentiment rule 48.9%; fine-tuned FinBERT classifier 46.7%
(AUC 0.464). FinBERT's sentiment *does* track the move of the session an article was published in (rank correlation +0.21 for
oil-price headlines) but not the next one (−0.01): it reads the news correctly, and the news is already priced in.

The slow steps are cached (`finbert_features.npz`, `finbert_finetune_*.npy`, `finbert_direction_preds.npz`); set
`RETRAIN = True` in the notebook to redo the fine-tuning. Extra requirements: `pip install torch transformers`.

## Final report

`report/final_report.pdf` is the course report. Every figure in it is a screenshot of a cell in `report_figures.ipynb` (or of
the other notebooks' outputs), which draws them from the dataset and the saved predictions above.

## Web app

`app.py` (Flask) loads the saved model from `model/`, fetches the live WTI price and recent volatility from Yahoo Finance,
and estimates the size of the next move from recent volatility. It then finds the 10 most similar past articles (TF-IDF
over words and word pairs) and computes a **news factor**: how big oil's next move was after those articles, relative to
how volatile the market was at the time. The volatility estimate is multiplied by this factor (pulled towards 1× when the
matches are weak), so the headline changes the prediction. On the held-out period this is slightly less accurate than the
model alone (MAE 1.73 vs 1.67) and still clearly better than the constant baseline (1.84). Includes per-visitor rate
limiting and request size limits.

## Run it

```bash
pip install -r requirements.txt
python app.py              # then open http://127.0.0.1:5000
```

To rebuild the dataset, get a free Guardian API key at https://open-platform.theguardian.com/access/ and set it first:

```bash
export GUARDIAN_API_KEY=your-key-here     # Windows PowerShell: $env:GUARDIAN_API_KEY="your-key-here"
jupyter notebook api_testing.ipynb
```

**Deploy:** the `Dockerfile` runs the site with gunicorn on port 7860 on any host that builds a Dockerfile and sets `PORT`
(Hugging Face Docker Spaces now need a PRO plan). `host_public.ps1` hosts it from a Windows machine through a Cloudflare
quick tunnel. The live demo uses neither: `netlify-demo/` runs the same model in the visitor's browser and is hosted free on
Netlify (see `netlify-demo/README.md`).

## Repository layout

```
app.py                         Flask web app
templates/index.html           front end
api_testing.ipynb              data collection and labeling
oil_news_model.ipynb           main model: size of next-day move
finbert_comparison.ipynb       FinBERT: sentiment, embeddings, fine-tuning, fairness checks, full comparison
report_figures.ipynb           draws every figure in the final report
finbert_*.npz / *.npy          cached FinBERT features and predictions (so the notebooks re-run in minutes)
report/                        final report (PDF + HTML source) and its figure screenshots
model/                         saved main model, tokenizer, metrics, similar-article index
guardian_oil_news_prices.csv   10,294 labeled articles
netlify-demo/                  the live demo: the model ported to run in the browser, plus a Netlify Function for prices
.env.example                   GUARDIAN_API_KEY, needed only by api_testing.ipynb
```

## Credits

Built by team WiNHA for I320D at UT Austin: **Warren F., Natalie M., Zixuan (Helen) Liu, and Arif**.
The original repository is maintained by Arif.

### My contributions (Zixuan (Helen) Liu)

- Built the prediction model with Warren F.
- Deployed the live demo on Netlify.

Article data © Guardian News & Media, via the Guardian Open Platform. Price data from Yahoo Finance. This is a class
project and a demo, not a trading signal.
