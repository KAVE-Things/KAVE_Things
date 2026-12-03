/* KAVE Things service worker – safe static caching + Web Push. */
const CACHE_NAME = "kave-things-v5";
const OFFLINE_URL = "/offline/";

const PRECACHE_URLS = [
  "/static/css/app.css",
  "/static/js/app.js",
  "/static/vendor/bootstrap/bootstrap.min.css",
  "/static/vendor/bootstrap/bootstrap.bundle.min.js",
  "/static/vendor/bootstrap-icons/bootstrap-icons.min.css",
  "/static/manifest.webmanifest",
  "/static/images/kave-logo.png",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
  "/static/icons/maskable-512.png",
  "/static/icons/favicon-32.png",
  OFFLINE_URL
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) =>
      Promise.all(
        PRECACHE_URLS.map((url) => fetch(new Request(url, { cache: "reload" })).then((res) => cache.put(url, res)))
      )
    ).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((key) => key !== CACHE_NAME).map((key) => caches.delete(key)))).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET") return;

  if (url.pathname.startsWith("/static/")) {
    event.respondWith(
      caches.match(request).then((cached) => {
        const fetchAndPut = fetch(request).then((response) => {
          if (response && response.ok) {
            const copy = response.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
          }
          return response;
        });
        return cached || fetchAndPut;
      })
    );
    return;
  }

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).then((response) => response).catch(() => caches.match(OFFLINE_URL))
    );
    return;
  }
});

/* -------------------------------------------------------------------------
 * Web Push: deliver reminders from the server scheduler. When a tab of the
 * app is focused we hand the payload to it for an in-app toast instead of a
 * duplicate system notification; otherwise we show a device notification.
 * ---------------------------------------------------------------------- */
self.addEventListener("push", (event) => {
  let data = { id: null, title: "KAVE Things", body: "", url: "/notifications/" };
  if (event.data) {
    try {
      data = Object.assign(data, event.data.json());
    } catch (error) {
      data.body = event.data.text();
    }
  }
  event.waitUntil(
    (async () => {
      const clientsList = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      const focused = clientsList.find((client) => client.focused);
      if (focused) {
        focused.postMessage({ type: "kave-notify", id: data.id, title: data.title, body: data.body, url: data.url });
        return;
      }
      await self.registration.showNotification(data.title, {
        body: data.body,
        icon: data.icon || "/static/icons/icon-192.png",
        badge: "/static/icons/favicon-32.png",
        tag: data.id ? `kave-${data.id}` : "kave-reminder",
        renotify: true,
        data: { url: data.url || "/notifications/" },
      });
    })()
  );
});

/* Clicking a notification opens (or focuses) the app at the right page. */
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const targetUrl = (event.notification.data && event.notification.data.url) || "/notifications/";
  event.waitUntil(
    (async () => {
      const clientsList = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      for (const client of clientsList) {
        if ("focus" in client) {
          await client.focus();
          if ("navigate" in client) await client.navigate(targetUrl);
          return;
        }
      }
      await self.clients.openWindow(targetUrl);
    })()
  );
});
