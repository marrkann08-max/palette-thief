// Offline support. The page and its code are fetched from the network first (revalidating any HTTP cache), so a new
// version is used as soon as it is published, with the cached copy as the fallback offline. Pictures and icons are
// served from the cache. VERSION is a hash of the files below (js/sw-version.mjs writes it; CI checks it), so every
// release gets a fresh cache and the old one of this app, and only this app, is deleted.
const VERSION = "1bfefb1df3892444";
const PREFIX = "palette-thief-";
const CACHE = PREFIX + VERSION;
const SHELL = ["./", "index.html", "app.js", "pool.js", "history.js", "settings.js", "worker.js",
  "palette.js", "palette-wasm.js", "lib/colour.js", "lib/constants.js", "lib/design.js", "lib/export.js", "lib/kmeans.js",
  "lib/palettes.js", "lib/transfer.js", "lib/transport.js", "lib/validate.js", "lib/wasm.js",
  "manifest.webmanifest", "scenes/sunset.jpg", "scenes/forest.jpg", "scenes/neon.jpg", "icons/icon-192.png", "icons/icon-512.png",
  "icons/logo.svg"];
const NETWORK_TIMEOUT = 4000;   // ms before a slow network gives way to the cached copy

self.addEventListener("install", (e) => {
  // "reload" skips the HTTP cache, so a new version never caches an older file.
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL.map((u) => new Request(u, { cache: "reload" }))))
    .then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k.startsWith(PREFIX) && k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

const isCode = (req, url) => req.mode === "navigate" || url.pathname.endsWith("/") || /\.(html|js|mjs|webmanifest|wasm|json)$/.test(url.pathname);

// Code is always revalidated: without this the browser may reuse an in-memory copy and never ask this worker.
function revalidate(res) {
  if (!res || res.type === "opaque") return res;
  const headers = new Headers(res.headers);
  headers.set("Cache-Control", "no-cache");
  return new Response(res.body, { status: res.status, statusText: res.statusText, headers });
}

async function networkFirst(req, cache) {
  // A navigation request can't be copied with new options, so ask for its URL instead.
  const fresh = req.mode === "navigate" ? new Request(req.url, { cache: "no-cache", credentials: "same-origin" }) : new Request(req, { cache: "no-cache" });
  const network = fetch(fresh).then((res) => {
    if (res.ok) cache.put(req, res.clone());
    return res;
  });
  const cached = await cache.match(req, { ignoreSearch: true });
  if (!cached) return network;
  const timeout = new Promise((resolve) => setTimeout(() => resolve(null), NETWORK_TIMEOUT));
  try {
    return (await Promise.race([network, timeout])) || cached;
  } catch {
    return cached;   // offline
  }
}

async function cacheFirst(req, cache) {
  const cached = await cache.match(req, { ignoreSearch: true });
  if (cached) return cached;
  const res = await fetch(req);
  if (res.ok) cache.put(req, res.clone());
  return res;
}

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  // Videos stream in byte ranges, which a cache can't store: leave them to the network.
  if (e.request.headers.has("range") || url.pathname.includes("/media/")) return;
  e.respondWith(caches.open(CACHE).then((cache) => (isCode(e.request, url) ? networkFirst(e.request, cache).then(revalidate) : cacheFirst(e.request, cache))));
});
