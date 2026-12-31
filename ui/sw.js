// ZiMiL Offline App Mode Service Worker (v2.8.4)
const CACHE_NAME = 'zimil-v2.8.4';
const SHELL_ASSETS = [
  '/',
  '/app.css',
  '/zimil-pages.css',
  '/zimil-design-v4.css',
  '/hq-immersive.css',
  '/hq-immersive.js',
  '/three.module.min.js',
  '/app.js',
  '/zimil-v2.js',
  '/zimil-avatar.js',
  '/v250-hub.js',
  '/analyze-me',
  '/coaches',
  '/logic-lab',
  '/hub',
  '/manifest.json',
  '/terms',
  '/icon.svg',
  '/icon-192.png',
  '/icon-512.png',
  '/api/templates',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(SHELL_ASSETS).catch(() => {}))
  );
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(Promise.all([
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    ),
    caches.open(CACHE_NAME).then((cache) =>
      cache.keys().then((requests) =>
        Promise.all(requests.filter((request) => new URL(request.url).pathname === '/hq')
          .map((request) => cache.delete(request)))
      )
    ),
  ]));
  self.clients.claim();
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  event.waitUntil(self.clients.openWindow('/hub'));
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  // Owner-only HQ HTML must never enter the offline cache.
  if (url.pathname === '/hq' || url.pathname === '/hq/') return;
  if (url.pathname.startsWith('/api/') && !['/api/templates', '/api/docs', '/api/playbooks', '/api/routines'].includes(url.pathname)) {
    return;
  }
  event.respondWith(
    fetch(req)
      .then((res) => {
        if (res.ok) {
          const copy = res.clone();
          caches.open(CACHE_NAME).then((c) => c.put(req, copy)).catch(() => {});
        }
        return res;
      })
      // Record 37: a navigation that fails must NEVER silently land on the
      // cached home page (that made hub buttons like /logic-lab look dead).
      // Serve the same-path cached page, or let the browser show its honest
      // offline page. Assets match ignoring the ?v= cache-buster.
      .catch(() => {
        if (req.mode === 'navigate') {
          return caches.match(req, { ignoreSearch: true }).then((hit) => {
            if (hit) return hit;
            throw new Error('offline-navigation');
          });
        }
        return caches.match(req, { ignoreSearch: true }).then((hit) => hit || caches.match('/'));
      })
  );
});
