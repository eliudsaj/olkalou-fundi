const CACHE_NAME = "kazipro-static-v18";
const OFFLINE_URL = "/static/offline.html";
const PRECACHE_URLS = [
  OFFLINE_URL,
  "/static/style.css?v=18",
  "/static/app.js?v=18",
  "/static/icons/app-icon-192.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE_NAME)
      .then((cache) => cache.addAll(PRECACHE_URLS))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter(
              (key) =>
                (key.startsWith("kazipro-static-") ||
                  key.startsWith("olkalou-static-")) &&
                key !== CACHE_NAME,
            )
            .map((key) => caches.delete(key)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((clients) => {
      const target = new URL("/fundis", self.location.origin);
      const existingClient = clients.find(
        (client) => new URL(client.url).origin === self.location.origin,
      );
      if (existingClient) {
        return existingClient.navigate(target.href).then(() => existingClient.focus());
      }
      return self.clients.openWindow(target.href);
    }),
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (
    url.pathname.startsWith("/admin") ||
    url.pathname.startsWith("/fundis") ||
    url.pathname.startsWith("/api/") ||
    url.pathname === "/manifest.json" ||
    url.pathname === "/sw.js"
  ) {
    return;
  }

  if (url.pathname.startsWith("/static/")) {
    event.respondWith(
      fetch(request, { cache: "no-cache" }).then(
        (response) => {
          if (!response.ok) return response;
          const responseToCache = response.clone();
          return caches
            .open(CACHE_NAME)
            .then((cache) => cache.put(request, responseToCache))
            .then(() => response)
            .catch((error) => {
              console.warn("Could not update the static asset cache:", error);
              return response;
            });
        },
        () => caches.match(request),
      ),
    );
    return;
  }

  if (request.mode === "navigate") {
    event.respondWith(fetch(request).catch(() => caches.match(OFFLINE_URL)));
  }
});
