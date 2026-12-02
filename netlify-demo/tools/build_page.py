"""Build web/index.html from the team's Flask template (../templates/index.html).

The template is rendered with metrics.json (what Flask's render_template did), then its <script> is
rewired: instead of POSTing to Flask's /predict, it runs the model in the browser (predict.js) and
fetches only the live price from the /api/price Netlify Function. The page builds the same response
object /predict returned, so the template's display code runs unchanged.

Run from the project root:  python3 tools/build_page.py     (needs jinja2)
Re-run whenever the team changes templates/index.html.
"""
import json
from pathlib import Path

import jinja2

ROOT = Path(__file__).resolve().parent.parent
src = (ROOT.parent / "templates" / "index.html").read_text()
metrics = json.loads((ROOT.parent / "model" / "metrics.json").read_text())
html = jinja2.Template(src).render(m=metrics)


def replace_once(text, old, new):
    """Replace exactly one occurrence, or stop: a silent no-op would ship a page still calling Flask."""
    n = text.count(old)
    if n != 1:
        raise SystemExit(f"Expected exactly 1 match, found {n}, for:\n{old[:200]}\nThe template changed; update build_page.py.")
    return text.replace(old, new)


# 1. head: drop the Flask-detection meta, keep the draft out of search engines
html = replace_once(
    html, '<meta name="served-by" content="flask"><!-- Jinja turns this into "flask"; opened as a plain file it stays unrendered -->\n',
    '<meta name="robots" content="noindex">\n')
html = replace_once(html, '  .error { color: var(--down); }', '  .error { color: var(--down); }\n  .ready { color: var(--up); }')
html = replace_once(html, '<span class="hint">Ctrl + Enter</span>',
                    '<span class="hint">Ctrl + Enter</span>\n      <span id="status" class="hint"></span>')

# 2. script head: everything from <script> up to run() becomes the browser-model loader
start, end = html.index("<script>"), html.index("async function run() {")
html = html[:start] + '''<script type="module">
// The model runs right here in the browser (predict.js: a verified port of app.py's Keras model and
// news factor). Only the live oil price comes from a server: the /api/price Netlify Function,
// because Yahoo doesn't let browsers fetch it directly.
import { expectedMove, newsFactor, parseNews } from "./predict.js";

const $ = id => document.getElementById(id);
const fmt = v => "$" + v.toFixed(2);
const t = s => new Date(s).toLocaleString([], {dateStyle: "medium", timeStyle: "short"});
const signed = v => (v >= 0 ? "+" : "") + v.toFixed(2) + "%";

// Load the model files once, as soon as the page opens, and warm the price function,
// so the first Predict click is instant.
const getJSON = url => fetch(url).then(r => { if (!r.ok) throw new Error(url + " " + r.status); return r.json(); });
const ready = Promise.all([
  getJSON("model/model.json"),
  getJSON("model/tokenizer.json"),
  getJSON("model/news.json"),
  getJSON("model/news_meta.json"),
  fetch("model/news.bin").then(r => { if (!r.ok) throw new Error("news.bin " + r.status); return r.arrayBuffer(); }).then(parseNews),
]).then(([model, tok, news, meta, index]) => ({model, tok, news, meta, index}));

$("status").textContent = "Loading model…";
ready.then(() => { $("status").textContent = "● Model ready"; $("status").className = "hint ready"; })
     .catch(e => { $("status").textContent = ""; $("err").textContent = "Couldn't load the model: " + e.message; });
fetch("/api/price").catch(() => {});

async function getPrice() {
  let r;
  try { r = await fetch("/api/price"); }
  catch (e) { throw new Error("Can't reach the price service. Check the internet connection and try again."); }
  let d;
  try { d = await r.json(); } catch (e) { throw new Error(`Price service error ${r.status}.`); }
  if (!r.ok) throw new Error(d.error || r.statusText);
  return d;
}

''' + html[end:]

# 3. run(): replace the POST to Flask with the in-browser computation (same response shape as /predict)
a = html.index("    let r;\n    try {\n      r = await fetch(API")
b = html.index('    $("pred").textContent')
html = html[:a] + '''    const [{model, tok, news, meta, index}, price] = await Promise.all([ready, getPrice()]);
    // mirrors app.py's /predict: volatility estimate from the Keras model, times the news factor
    const baseMove = expectedMove(text, price.vol20, price.last_move, model, tok);
    const nf = newsFactor(text, news, index, meta);
    const move = baseMove * nf.factor;
    const d = {
      ...price,
      expected_move: move,
      base_move: baseMove,
      news_factor: nf.factor,
      neighbours: nf.neighbours,
      typical_move: model.median_move,
      low: price.current_price * (1 - move / 100),
      high: price.current_price * (1 + move / 100),
      similar: nf.similar,
    };
''' + html[b:]

for leftover in ("{{", "{%", "API +", "SERVED_BY_FLASK", "127.0.0.1"):
    if leftover in html:
        raise SystemExit(f"Leftover {leftover!r} in the built page; the template changed, update build_page.py.")

(ROOT / "web" / "index.html").write_text(html)
print("wrote web/index.html", len(html), "chars")
