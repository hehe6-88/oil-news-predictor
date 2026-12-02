// GET /api/price -> live WTI (CL=F) price + the two volatility inputs the model needs.
//
// The browser can't call Yahoo Finance directly (no CORS), so this small Netlify Function does it.
// It mirrors app.py's _current_price() and _volatility(), which used yfinance; yfinance calls the
// same Yahoo chart API used here.

const TICKER = "CL=F";
const HOSTS = ["query1.finance.yahoo.com", "query2.finance.yahoo.com"];   // try the second if the first refuses
const SESSION_END_H = 21;   // a daily close counts as known from 21:00 UTC (same rule as the training data)

async function chart(interval, range) {
  let lastErr;
  for (const host of HOSTS) {
    try {
      const url = `https://${host}/v8/finance/chart/${encodeURIComponent(TICKER)}?interval=${interval}&range=${range}`;
      const r = await fetch(url, { headers: { "User-Agent": "Mozilla/5.0", "Accept": "application/json" } });
      if (!r.ok) throw new Error(`Yahoo ${host} answered HTTP ${r.status}`);
      const res = (await r.json())?.chart?.result?.[0];
      const ts = res?.timestamp || [];
      const close = res?.indicators?.quote?.[0]?.close || [];
      // keep only bars with a real close (Yahoo returns null for empty minutes)
      return ts.map((t, i) => ({ t: t * 1000, c: close[i] })).filter(b => b.c != null && b.c > 0);
    } catch (e) { lastErr = e; }
  }
  throw lastErr;
}

// Latest price: 1-minute bars today, falling back further on weekends (same order as app.py).
async function currentPrice() {
  for (const [interval, range] of [["1m", "1d"], ["1m", "5d"], ["1h", "1mo"]]) {
    const bars = await chart(interval, range);
    if (bars.length) { const b = bars[bars.length - 1]; return { price: b.c, time: new Date(b.t) }; }
  }
  throw new Error("Could not fetch WTI price from Yahoo Finance");
}

// vol20 = mean absolute daily % move over the last 20 completed sessions; lastMove = size of the last one.
async function volatility() {
  const bars = await chart("1d", "3mo");
  // app.py takes each daily bar's date label (as yfinance gives it), treats it as a UTC date and adds 21h.
  // Completed bars are stamped at New York midnight, but the in-progress bar is stamped with the current
  // time, and the CME session that opens at 18:00 New York belongs to the NEXT trading day. Shifting by
  // +6h before reading the New York date reproduces yfinance's labels in both cases.
  const nyDate = t => new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" }).format(new Date(t + 6 * 3600e3)); // YYYY-MM-DD
  const now = Date.now();
  const closed = bars
    .map(b => ({ known: Date.parse(nyDate(b.t) + "T00:00:00Z") + SESSION_END_H * 3600e3, c: b.c }))
    .filter(b => b.known <= now);              // drop today's session if it hasn't closed yet
  const ret = [];
  for (let i = 1; i < closed.length; i++) ret.push((closed[i].c / closed[i - 1].c - 1) * 100);
  if (ret.length < 20) throw new Error("Not enough daily price history from Yahoo Finance");
  const last20 = ret.slice(-20).map(Math.abs);
  return { vol20: last20.reduce((a, b) => a + b, 0) / 20, lastMove: Math.abs(ret[ret.length - 1]) };
}

export default async () => {
  try {
    const [{ price, time }, { vol20, lastMove }] = await Promise.all([currentPrice(), volatility()]);
    const body = {
      current_price: price,
      price_time: time.toISOString(),
      market_stale: Date.now() - time.getTime() > 30 * 60e3,
      vol20, last_move: lastMove,
      as_of: new Date().toISOString(),
    };
    return new Response(JSON.stringify(body), {
      headers: {
        "Content-Type": "application/json",
        // Netlify's CDN reuses the answer for 60 s (app.py cached the price for 60 s too), so a room
        // full of people clicking Predict doesn't hammer Yahoo.
        "Netlify-CDN-Cache-Control": "public, max-age=60, stale-while-revalidate=300",
        "Cache-Control": "no-store",
      },
    });
  } catch (e) {
    return new Response(JSON.stringify({ error: String(e.message || e) }), {
      status: 502, headers: { "Content-Type": "application/json" },
    });
  }
};

export const config = { path: "/api/price" };
