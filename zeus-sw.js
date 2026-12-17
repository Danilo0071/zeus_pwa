/* Zeus — service worker da casca PWA.
 * Cache da casca (abertura rápida/offline) + notificação do comando de voz.
 * Limite honesto: service worker NÃO acessa microfone nem roda escuta
 * contínua no iOS; ele só guarda a casca e avisa. A escuta vive na página
 * (zeus-voz-background.js) e o iOS pode suspendê-la em segundo plano.
 */
"use strict";
var CACHE = "zeus-casca-v1";
var ASSETS = [
  "./zeus-app.html",
  "./zeus-app.webmanifest",
  "./zeus-voz-background.js",
  "./zeus-icon-180.png",
  "./zeus-icon-192.png",
  "./zeus-icon-512.png"
];

self.addEventListener("install", function (e) {
  e.waitUntil(
    caches.open(CACHE)
      .then(function (c) { return c.addAll(ASSETS); })
      .then(function () { return self.skipWaiting(); })
      .catch(function () { return self.skipWaiting(); })
  );
});

self.addEventListener("activate", function (e) {
  e.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.map(function (k) {
        return k === CACHE ? null : caches.delete(k);
      }));
    }).then(function () { return self.clients.claim(); })
  );
});

self.addEventListener("fetch", function (e) {
  var url = new URL(e.request.url);
  // Só a casca same-origin entra no cache; o app (Streamlit) é sempre rede.
  if (url.origin !== self.location.origin || e.request.method !== "GET") return;
  e.respondWith(
    caches.match(e.request).then(function (hit) {
      var net = fetch(e.request).then(function (res) {
        var copy = res.clone();
        caches.open(CACHE).then(function (c) { c.put(e.request, copy); });
        return res;
      }).catch(function () { return hit; });
      return hit || net;
    })
  );
});

self.addEventListener("message", function (e) {
  var d = e.data || {};
  if (d.type !== "ZEUS_VOICE_TRANSCRIPT" || !d.text) return;
  if (!self.registration.showNotification) return;
  e.waitUntil(self.registration.showNotification("⚡ Zeus ouviu", {
    body: String(d.text).slice(0, 180),
    icon: "./zeus-icon-192.png",
    badge: "./zeus-icon-192.png",
    tag: "zeus-voz",
    renotify: true,
    data: { url: "./zeus-app.html" }
  }).catch(function () {}));
});

self.addEventListener("notificationclick", function (e) {
  e.notification.close();
  var target = (e.notification.data && e.notification.data.url) || "./zeus-app.html";
  e.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true })
      .then(function (clients) {
        for (var i = 0; i < clients.length; i++) {
          if ("focus" in clients[i]) return clients[i].focus();
        }
        return self.clients.openWindow(target);
      })
  );
});
