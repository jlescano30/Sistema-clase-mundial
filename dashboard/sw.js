// Service worker mínimo: cachea la "cáscara" de la app para que abra rápido en el celular.
// Los datos (/api/*) siempre van a la red: nunca se muestran cifras viejas como si fueran de hoy.
const CACHE = "scm-v1";
const SHELL = ["/", "/captura", "/static/manifest.webmanifest", "/static/icon.svg"];
self.addEventListener("install", e => e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())));
self.addEventListener("activate", e => e.waitUntil(caches.keys().then(k => Promise.all(k.filter(x => x !== CACHE).map(x => caches.delete(x))))));
self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.pathname.startsWith("/api/")) return;
  e.respondWith(fetch(e.request).then(r => { const c = r.clone(); caches.open(CACHE).then(x => x.put(e.request, c)); return r; })
    .catch(() => caches.match(e.request)));
});
