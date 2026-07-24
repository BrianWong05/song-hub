// PROTOTYPE — throw this server away after the interaction decision is made.
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { extname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL(".", import.meta.url));
const port = Number(process.env.PORT || 4173);
const host = process.env.LAN === "1" ? "0.0.0.0" : "127.0.0.1";
const coreRoute = "/prototype/core-flow";
const lyricsRoute = "/prototype/confirm-lyrics";

const files = {
  "/": "index.html",
  [coreRoute]: "index.html",
  [`${coreRoute}/`]: "index.html",
  [lyricsRoute]: "confirm-lyrics.html",
  [`${lyricsRoute}/`]: "confirm-lyrics.html",
  "/app.js": "app.js",
  "/styles.css": "styles.css",
  "/confirm-lyrics.js": "confirm-lyrics.js",
  "/confirm-lyrics.css": "confirm-lyrics.css",
};

const types = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
};

createServer(async (request, response) => {
  const pathname = new URL(request.url, `http://${request.headers.host}`).pathname;

  if (pathname === "/favicon.ico") {
    response.writeHead(204);
    response.end();
    return;
  }

  const file = files[pathname];

  if (!file) {
    response.writeHead(404, { "content-type": "text/plain; charset=utf-8" });
    response.end("Prototype route not found.");
    return;
  }

  const body = await readFile(join(root, file));
  response.writeHead(200, {
    "content-type": types[extname(file)],
    "cache-control": "no-store",
  });
  response.end(body);
}).listen(port, host, () => {
  console.log(`Lyrics prototype: http://localhost:${port}${lyricsRoute}?variant=A`);
  console.log(`Core-flow source: http://localhost:${port}${coreRoute}?variant=A`);
  if (host === "0.0.0.0") {
    console.log("LAN mode is enabled for prototype review.");
  }
});
