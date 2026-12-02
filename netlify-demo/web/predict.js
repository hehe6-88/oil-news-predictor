// The Oil News model, run in plain JavaScript.
//
// This reproduces, step by step, what app.py does with Keras:
//   tokenizer.texts_to_sequences -> pad_sequences(maxlen=100, post) -> model.predict -> expm1
// and the "most similar articles" TF-IDF search. The weights were exported from the trained
// .keras file by tools/export_for_browser.py, and tools/verify.py checks that this file gives the
// same numbers as Keras and app.py.
//
// Works in the browser (index.html) and in Node (tools/verify.mjs), so the tested code IS the live code.

// ---- tokenizer (mirrors keras text_to_word_sequence + texts_to_sequences) ----------------------
export function tokenize(text, tok) {
  let s = tok.lower ? text.toLowerCase() : text;
  // Keras replaces every filter character with the split character, then splits on it.
  for (const ch of tok.filters) s = s.split(ch).join(tok.split);
  return s.split(tok.split).filter(w => w.length > 0);
}

// Words outside the 5000-word vocabulary become the OOV token (index 1), like Keras with oov_token set.
export function toSequence(text, tok) {
  return tokenize(text, tok).map(w => tok.vocab[w] ?? tok.oov_index);
}

// pad_sequences(..., maxlen, padding="post", truncating="post"): keep the first maxlen, pad with 0.
export function pad(seq, maxlen) {
  const out = seq.slice(0, maxlen);
  while (out.length < maxlen) out.push(0);
  return out;
}

// ---- the network --------------------------------------------------------------------------------
// text branch:  embedding(5000x16) -> average over all 100 slots (padding included; mask_zero=False)
//               -> dense 8 relu -> dense 1
// volatility:   [log(vol20), log1p(last_move)] standardised -> dense 1
// output:       sum of the two, in log1p(% move) units -> expm1 gives the expected move in %
export function expectedMove(text, vol20, lastMove, model, tok) {
  const seq = pad(toSequence(text, tok), model.maxlen);

  const pooled = new Array(16).fill(0);
  for (const idx of seq) {
    const row = model.embedding[idx];
    for (let k = 0; k < 16; k++) pooled[k] += row[k];
  }
  for (let k = 0; k < 16; k++) pooled[k] /= seq.length;

  const hidden = model.b_txt.map((b, u) => {
    let z = b;
    for (let k = 0; k < 16; k++) z += pooled[k] * model.w_txt[k][u];
    return Math.max(0, z);                                  // relu
  });
  let textOut = model.b_txt2[0];
  for (let u = 0; u < hidden.length; u++) textOut += hidden[u] * model.w_txt2[u][0];

  const num = [
    (Math.log(vol20) - model.num_mean[0]) / model.num_std[0],
    (Math.log1p(lastMove) - model.num_mean[1]) / model.num_std[1],
  ];
  const volOut = model.b_vol[0] + num[0] * model.w_vol[0][0] + num[1] * model.w_vol[1][0];

  return Math.expm1(textOut + volOut);
}

// ---- news factor + most similar past articles (mirrors app.py's news_factor) --------------------
// app.py fits a scikit-learn TfidfVectorizer(min_df=2, max_df=0.5, ngram_range=(1,2), sublinear_tf=True,
// stop_words="english") on past Guardian articles. tools/export_for_browser.py exported its vocabulary,
// idf weights and the article matrix; the functions below repeat vectorizer.transform() and the search.

// Parses news.bin (layout documented in tools/export_for_browser.py).
export function parseNews(buffer) {
  const head = new Uint32Array(buffer, 0, 2);
  const n = head[0], nnz = head[1];
  let off = 8;
  const offsets = new Uint32Array(buffer, off, n + 1); off += 4 * (n + 1);
  const cols = new Uint32Array(buffer, off, nnz);      off += 4 * nnz;
  const vals = new Uint16Array(buffer, off, nnz);      off += 2 * nnz;
  // ratio follows immediately (no padding). A Float32Array view needs a 4-byte-aligned start, which
  // isn't guaranteed when nnz is odd, so copy those bytes into their own buffer instead.
  const ratio = new Float32Array(buffer.slice(off, off + 4 * n));
  return { n, offsets, cols, vals, ratio };
}

// scikit-learn's default word analyzer: lowercase, tokens = runs of 2+ "word" characters
// (token_pattern r"(?u)\b\w\w+\b"), drop English stop words, then add word pairs from what's left.
const WORD = /[\p{L}\p{N}_]{2,}/gu;
export function analyze(text, news) {
  const stop = news._stop || (news._stop = new Set(news.stop_words));
  const words = (text.toLowerCase().match(WORD) || []).filter(w => !stop.has(w));
  const terms = [...words];
  for (let i = 0; i + 1 < words.length; i++) terms.push(words[i] + " " + words[i + 1]);
  return terms;
}

// vectorizer.transform([text]): sublinear tf (1 + log count) x idf, L2-normalised. Sparse: Map col -> value.
export function newsVector(text, news) {
  const counts = new Map();
  for (const term of analyze(text, news)) {
    const col = news.vocab[term];
    if (col !== undefined) counts.set(col, (counts.get(col) || 0) + 1);
  }
  const vec = new Map();
  let norm = 0;
  for (const [col, c] of counts) { const v = (1 + Math.log(c)) * news.idf[col]; vec.set(col, v); norm += v * v; }
  norm = Math.sqrt(norm);
  if (norm > 0) for (const [col, v] of vec) vec.set(col, v / norm);
  return vec;
}

// Returns { factor, similar, neighbours } exactly as app.py's /predict builds them.
export function newsFactor(text, news, index, meta) {
  const q = newsVector(text, news);
  const sims = new Float64Array(index.n);
  if (q.size) {
    for (let i = 0; i < index.n; i++) {
      let s = 0;
      for (let p = index.offsets[i]; p < index.offsets[i + 1]; p++) {
        const v = q.get(index.cols[p]);
        if (v !== undefined) s += (index.vals[p] / 65535) * v;
      }
      sims[i] = s;
    }
  }
  // top K by similarity (np.argsort(-sims)[:K])
  const idx = Array.from(sims.keys()).sort((a, b) => sims[b] - sims[a]).slice(0, news.k);
  const w = idx.map(i => sims[i]);
  const wSum = w.reduce((a, b) => a + b, 0);

  let factor = 1.0;                                     // no words in common with any past article
  if (wSum > 0) {
    let logSum = 0;
    idx.forEach((i, j) => { logSum += w[j] * Math.log(index.ratio[i]); });
    const neighbour = Math.exp(logSum / wSum) / news.typical_ratio;   // weighted geometric mean, 1.0 = normal day
    const wMean = wSum / w.length;
    const trust = wMean / (wMean + news.shrink);       // pulled towards 1x when the matches are weak
    factor = trust * neighbour + (1 - trust);
  }

  const matched = idx.filter(i => sims[i] > 0);
  const pct = matched.map(i => meta.pct[i]);
  const median = a => { if (!a.length) return 0; const s = [...a].sort((x, y) => x - y), m = s.length >> 1;
                        return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
  return {
    factor,
    similar: matched.slice(0, 5).map(i => ({ title: meta.title[i], date: meta.date[i], url: meta.url[i], pct: meta.pct[i], sim: sims[i], index: i })),
    neighbours: { n: pct.length, n_up: pct.filter(v => v > 0).length,
                  median_move: median(pct), median_abs_move: median(pct.map(Math.abs)) },
    top: idx, topSims: w,          // for tools/verify.mjs
  };
}
