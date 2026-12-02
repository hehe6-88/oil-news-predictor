# Netlify demo

Live: https://oil-news-predictor.netlify.app

Static deploy of the model in this repo. The original app was a Flask
server; this version runs the **same trained model in the visitor's browser**, so it can be hosted free
on Netlify with no server to wake up.

```
web/                     the site Netlify publishes
  index.html             the original page, metrics baked in, now calls predict.js
  predict.js             JS port of the Keras model + app.py's news factor (TF-IDF nearest neighbours)
  model/                 weights and data exported from ../model by tools/export_for_browser.py
netlify/functions/
  price.mjs              GET /api/price: live WTI price + volatility from Yahoo (browsers can't call Yahoo)
../                      the Flask app, template, model files and dataset (source of truth for the export and page)
tools/
  export_for_browser.py  ../model + CSV -> web/model  (needs numpy, h5py, pandas, scikit-learn)
  build_page.py          ../templates/index.html -> web/index.html  (needs jinja2)
  verify.py / .mjs       checks predict.js against the real app.py (imports it; needs tensorflow==2.22.0,
                         keras==3.15.1, scikit-learn, flask, yfinance)
  serve_local.mjs        local test server: node tools/serve_local.mjs -> http://127.0.0.1:8888
netlify.toml             publish dir + functions dir
```

No environment variables or API keys are needed.

## Deploy
```
npx netlify-cli login            # once, opens the browser
npx netlify-cli deploy --prod    # from netlify-demo/
```
Netlify Drop (drag-and-drop) does NOT work here: it can't deploy the price function.

## After changing the app, model or data
Run these from `netlify-demo/`:
```
python3 tools/export_for_browser.py     # if the model, the CSV or news_factor changed
python3 tools/build_page.py             # if the template changed
<venv>/bin/python tools/verify.py       # must say ALL PASS
npx netlify-cli deploy --prod
```
If app.py's logic changes (not just its data), predict.js has to be updated to match; verify.py will fail until it is.

## How the estimate is made (from the team's app.py, 2026-12-01 version)
expected move = Keras volatility estimate x news factor. The Keras text branch is effectively a constant
(its embedding shrank to ~0 under L2), so the headline's influence comes entirely from the news factor:
the 10 most similar past articles and how big oil's next move was after them, relative to the volatility then.
