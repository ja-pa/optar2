// Cache only the application. No files selected by the user enter this cache.
const assets = ["index.html", "archive.js", "vendor/cv.js", "read.js?v=10", "reader.js?v=9", "worker.js?v=9", "live.css?v=10", "vendor/reader.wasm?v=7", "vendor/format.bin",
    "ldpc.js?v=7", "vendor/decoder.wasm?v=7", "vendor/reader-simd.wasm?v=7"
  ]
  .map(path => new URL(path, self.registration.scope).href);
const cacheName = "optar2-v1:" + self.registration.scope;
self.oninstall = event => event.waitUntil(
  caches.open(cacheName).then(cache => cache.addAll(assets)).then(() => self.skipWaiting())
);
self.onactivate = event => event.waitUntil(self.clients.claim());
self.onfetch = event => {
  const path = event.request.url.split("#")[0];
  const url = path === self.registration.scope ? new URL("index.html", self.registration.scope).href : path;
  if (event.request.method === "GET" && assets.includes(url)) {
    event.respondWith(caches.open(cacheName).then(cache => cache.match(url)));
  }
};
