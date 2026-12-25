// SafeStep Citizen App Shell Service Worker
// Bump CACHE_VERSION whenever static shell files change so old caches are replaced.
const CACHE_PREFIX = "safestep-shell-";
const CACHE_VERSION = "safestep-shell-v28";

const APP_SHELL = [
  "/",
  "/static/vendor/leaflet/leaflet.css",
  "/static/vendor/leaflet/leaflet.js",
  "/static/css/atmosphere.css",
  "/static/css/home.css",
  "/static/css/mobile_sidebar.css",
  "/static/js/scenes.js",
  "/static/js/sky.js",
  "/static/js/labels.js",
  "/static/vendor/manrope.woff2",
  "/static/icons.svg",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
  "/static/js/india_map.js",
  "/static/js/disasters.js",
  "/static/js/citizen.js",
  "/static/js/mobile_nav.js",
  "/static/js/alerts.js",
  "/manifest.webmanifest",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE_VERSION)
      .then((cache) => cache.addAll(APP_SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((k) => k.startsWith(CACHE_PREFIX) && k !== CACHE_VERSION)
            .map((k) => caches.delete(k))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  if (event.request.method !== "GET") return;

  const url = new URL(event.request.url);
  if (url.origin !== self.location.origin) return;

  // NEVER cache coordinator/volunteer pages, their JS, or ANY /api/ responses.
  if (
    url.pathname.startsWith("/api/") ||
    url.pathname.startsWith("/coordinator") ||
    url.pathname.startsWith("/volunteer") ||
    url.pathname.includes("coordinator.js") ||
    url.pathname.includes("volunteer.js")
  ) {
    event.respondWith(fetch(event.request));
    return;
  }

  // Citizen page navigation: network-first, fall back to cached shell "/".
  if (event.request.mode === "navigate" && url.pathname === "/") {
    event.respondWith(
      fetch(event.request)
        .then((resp) => {
          if (resp && resp.ok) {
            const copy = resp.clone();
            caches.open(CACHE_VERSION).then((cache) => cache.put("/", copy));
          }
          return resp;
        })
        .catch(() => caches.match("/"))
    );
    return;
  }

  // Static citizen shell assets: network-first so updates apply immediately, cache fallback for offline.
  if (APP_SHELL.includes(url.pathname)) {
    event.respondWith(
      fetch(event.request)
        .then((resp) => {
          if (resp && resp.ok) {
            const copy = resp.clone();
            caches.open(CACHE_VERSION).then((cache) => cache.put(event.request, copy));
          }
          return resp;
        })
        .catch(() => caches.match(event.request))
    );
  }
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil((async () => {
    const destination = new URL(event.notification.data?.path || "/",self.location.origin);
    if(destination.origin!==self.location.origin || destination.pathname!=="/")return;
    const tabs=await self.clients.matchAll({type:"window",includeUncontrolled:true});
    const matching=tabs.find(tab=>tab.url.split("#")[0]===destination.href);
    if(matching)return matching.focus();
    return self.clients.openWindow(destination.href)
  })());
});
