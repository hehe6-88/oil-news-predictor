// Local test server: serves web/ and runs the /api/price function, like Netlify does.
//   node tools/serve_local.mjs   then open http://127.0.0.1:8888
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { join, extname, normalize } from "node:path";
import { fileURLToPath } from "node:url";
import price from "../netlify/functions/price.mjs";

const WEB = fileURLToPath(new URL("../web/", import.meta.url));
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".json": "application/json", ".bin": "application/octet-stream" };

createServer(async (req, res) => {
  const path = new URL(req.url, "http://x").pathname;
  if (path === "/api/price") {
    const r = await price();
    res.writeHead(r.status, { "Content-Type": "application/json" });
    return res.end(await r.text());
  }
  const file = normalize(join(WEB, path === "/" ? "index.html" : path));
  if (!file.startsWith(WEB)) { res.writeHead(403); return res.end(); }
  try {
    const body = await readFile(file);
    res.writeHead(200, { "Content-Type": TYPES[extname(file)] || "application/octet-stream" });
    res.end(body);
  } catch { res.writeHead(404); res.end("not found"); }
}).listen(8888, "127.0.0.1", () => console.log("http://127.0.0.1:8888"));
