/* Cache only StockScope's own app shell. Never cache quotes, URLs with keys or relay replies. */
const PREFIX = "stockscope-genesis-";
const CACHE = PREFIX + "nexus-10.0-6e900106f8df9a42";
const SHELL = ["./", "./index.html", "./manifest.webmanifest", "./icons/icon.svg"];
const paths = new Set(SHELL.map(path => new URL(path, self.registration.scope).pathname));

self.addEventListener("install", event => {
  event.waitUntil(caches.open(CACHE)
    .then(cache => cache.addAll(SHELL.map(path => new Request(path, {cache: "reload"}))))
    .then(() => self.skipWaiting()));
});
self.addEventListener("activate", event => {
  event.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(k => k.startsWith(PREFIX) && k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", event => {
  const req = event.request, url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin || !paths.has(url.pathname)) return;
  event.respondWith((async () => {
    const cache = await caches.open(CACHE);
    if (req.mode !== "navigate") return (await cache.match(req, {ignoreSearch: true})) || fetch(req);
    try {
      const res = await fetch(req);
      if (res.ok && !res.redirected && !url.search && res.headers.get("Content-Type")?.includes("text/html")) {
        await cache.put("./index.html", res.clone()).catch(() => {});
      }
      if (res.status < 500) return res;
      return (await cache.match("./index.html")) || res;
    } catch {
      return (await cache.match("./index.html")) || Response.error();
    }
  })());
});
