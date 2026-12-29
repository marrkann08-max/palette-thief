// Offline support: the page, its code and the demo scenes are cached on the first visit.
// Each request is answered from the cache at once and refreshed from the network in the
// background, so the app works offline and picks up a new version on the next visit.
const CACHE = "palette-thief-v4";
const SHELL = ["./", "index.html", "app.js", "palette.js", "palette-wasm.js", "worker.js", "manifest.webmanifest",
  "scenes/sunset.jpg", "scenes/forest.jpg", "scenes/neon.jpg", "icons/icon-192.png", "icons/icon-512.png", "icons/logo.svg"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  // Videos stream in byte ranges, which a cache can't store: leave them to the network.
  if (e.request.headers.has("range") || url.pathname.includes("/media/")) return;
  e.respondWith(caches.open(CACHE).then(async (cache) => {
    const cached = await cache.match(e.request, { ignoreSearch: true });
    const fresh = fetch(e.request).then((res) => {
      if (res.ok) cache.put(e.request, res.clone());
      return res;
    }).catch(() => cached);
    return cached || fresh;
  }));
});
