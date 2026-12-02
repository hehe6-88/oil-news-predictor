// Node side of tools/verify.py: runs the live browser code (web/predict.js) on the cases piped in on stdin.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { expectedMove, parseNews, newsFactor } from "../web/predict.js";

const dir = join(dirname(fileURLToPath(import.meta.url)), "..", "web", "model");
const json = f => JSON.parse(readFileSync(join(dir, f)));
const model = json("model.json"), tok = json("tokenizer.json"), news = json("news.json"), meta = json("news_meta.json");
const buf = readFileSync(join(dir, "news.bin"));
const index = parseNews(buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength));

const out = JSON.parse(readFileSync(0, "utf8")).map(c => {
  const base = expectedMove(c.text, c.vol20, c.last, model, tok);
  const nf = newsFactor(c.text, news, index, meta);
  return {
    base, factor: nf.factor, move: base * nf.factor,
    top: nf.top, top_sims: nf.topSims,
    similar: nf.similar.map(s => s.index), titles: nf.similar.map(s => s.title),
    n: nf.neighbours.n, n_up: nf.neighbours.n_up,
    median_move: nf.neighbours.median_move, median_abs: nf.neighbours.median_abs_move,
  };
});
process.stdout.write(JSON.stringify(out));
