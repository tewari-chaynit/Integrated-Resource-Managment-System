const CACHE = "irms-static-v1";
const ASSETS = ["/static/css/theme.css", "/static/js/theme.js", "/static/js/app.js",
  "/static/InterVariable.woff2", "/static/favicon.svg"];
self.addEventListener("install", event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(ASSETS)));
});
self.addEventListener("activate", event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k.startsWith("irms-static-") && k !== CACHE)
    .map(k => caches.delete(k)))));
});
self.addEventListener("fetch", event => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== self.location.origin || !ASSETS.includes(url.pathname)) return;
  event.respondWith(fetch(event.request).catch(() => caches.match(event.request)));
});
