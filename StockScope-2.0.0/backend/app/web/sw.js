// Keep the running shell intact until all tabs have closed, including unsaved forms.
const CACHE = "stockscope-shell-v11";
const FILES = ["index.html", "styles.css", "app.js", "command-center.js", "chart.js",
  "research.js", "money.js", "money.css", "alerts.js", "manifest.webmanifest",
  "icon.svg", "touch.png", "icon-192.png", "icon-512.png"];
const scope = self.registration.scope;
const shell = new Set(FILES.map(file => new URL(file, scope).href));
self.addEventListener("install", event => event.waitUntil(
  caches.open(CACHE).then(cache => cache.addAll([...shell].map(
    url => new Request(url, {cache: "reload"}))))
));
self.addEventListener("activate", event => event.waitUntil(
  caches.keys().then(keys => Promise.all(keys.filter(key =>
    key.startsWith("stockscope-shell-") && key !== CACHE).map(key => caches.delete(key))))
    .then(() => self.clients.claim())
));
self.addEventListener("fetch", event => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  const key = request.mode === "navigate" && url.pathname === new URL(scope).pathname
    ? new URL("index.html", scope).href : url.href;
  if (!shell.has(key)) return;
  event.respondWith(caches.open(CACHE).then(cache => cache.match(key)).then(hit => hit || fetch(request))
    .catch(() => {
      // Offline cold start: a navigation must still land on the cached shell
      // even if the exact key was evicted, never on a browser error page.
      if (request.mode === "navigate") return caches.match(new URL("index.html", scope).href);
      throw new Error("offline");
    }));
});
self.addEventListener("push", event => {
  let data;
  try { data = event.data.json(); } catch { data = {}; }
  const id = /^[a-f0-9]{32}$/.test(data?.id) ? data.id : "";
  const notification = self.registration.showNotification("StockScope", {
    body: data?.body || "Open StockScope to review your inbox.",
    icon: new URL("icon-192.png", scope).href,
    tag: id || undefined,
    data: {id}
  });
  const badge = Number.isInteger(data?.unread) && navigator.setAppBadge
    ? navigator.setAppBadge(data.unread).catch(() => {}) : null;
  event.waitUntil(Promise.all([notification, badge]));
});
self.addEventListener("notificationclick", event => {
  event.notification.close();
  const id = event.notification.data?.id;
  const url = new URL(scope);
  url.hash = /^[a-f0-9]{32}$/.test(id) ? "alerts?id=" + id : "alerts";
  // Opening a window preserves any in-progress edits in an existing tab.
  event.waitUntil(self.clients.openWindow(url.href));
});
