---
title: Oil News Move Predictor
sdk: docker
app_port: 7860
pinned: false
---

# Oil News Move Predictor

**Live demo: https://oil-news-predictor.netlify.app**

Paste news text and get the expected size of WTI crude's move over the next trading session.
The model is trained in `oil_news_model.ipynb` and served by `app.py` (Flask).

## Run locally

```
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:5000

## Deploy

The `Dockerfile` runs the site with gunicorn on port 7860. It works on Hugging Face Spaces (Docker SDK)
and on any host that builds a Dockerfile and sets `PORT`.

## What's in this repo

| Path | What it is |
|---|---|
| `app.py`, `templates/` | The Flask web app: Keras volatility estimate x news factor (similar past articles) |
| `model/` | Trained model, tokenizer and metrics from `oil_news_model.ipynb` |
| `oil_news_model.ipynb` | Trains and evaluates the model. Test MAE 1.67 vs 1.84 for the constant baseline |
| `api_testing.ipynb` | Builds `guardian_oil_news_prices.csv`: Guardian articles labelled with WTI's next-session move |
| `guardian_oil_news_prices.csv` | The dataset |
| `host_public.ps1` | Windows: run the app and expose it through a Cloudflare quick tunnel |
| `netlify-demo/` | The live demo: the same model running in the browser, hosted free on Netlify (see its README) |

`api_testing.ipynb` needs a free Guardian Open Platform key in the `GUARDIAN_API_KEY` environment
variable (see `.env.example`). The other notebooks and the app don't need any keys.
