// TV Remote app: keeps a copy of the app's page on the phone, so it opens even away from home
// and can say "you're not on the home Wi-Fi" instead of Chrome's error page. Never caches /api/.
"use strict";
const CACHE = "tv-remote-v1";
const SHELL = ["/", "/manifest.webmanifest", "/icon-192.png", "/icon-512.png", "/icon.svg"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

function withTimeout(promise, ms) {
  return Promise.race([promise, new Promise((_, reject) => setTimeout(() => reject(new Error("timeout")), ms))]);
}

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== self.location.origin || !SHELL.includes(url.pathname)) return;
  // Fresh from the Pi when at home (so updates show up), the saved copy when the Pi can't be reached.
  e.respondWith(withTimeout(fetch(e.request), 4000)
    .then((res) => {
      if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(url.pathname, copy)); }
      return res;
    })
    .catch(() => caches.match(url.pathname).then((hit) => hit || caches.match("/"))));
});
