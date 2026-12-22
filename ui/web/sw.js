/* Service worker: makes Route Resilience installable and usable with a weak connection.
   - App shell (HTML, CSS, JS, icons): network first, cached copy when offline, so updates show at once.
   - Map tiles: cached as you view them (up to TILE_LIMIT), served from cache when offline.
   - API calls (/api/...) are never cached: routes, reports and live traffic must be current. */
const SHELL = 'rr-shell-v1';
const TILES = 'rr-tiles-v1';
const TILE_LIMIT = 600;
const SHELL_FILES = [
  '/', '/index.html', '/share.html', '/manifest.webmanifest',
  '/css/styles.css',
  '/js/data.js', '/js/map.js', '/js/app.js', '/js/cases.js', '/js/analyser.js', '/js/traffic.js', '/js/sharing.js',
  '/img/logo.svg', '/img/icon-192.png', '/img/icon-512.png', '/img/apple-touch-icon.png',
];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(SHELL).then((c) => c.addAll(SHELL_FILES)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k !== SHELL && k !== TILES).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

async function trimTiles() {
  const cache = await caches.open(TILES);
  const keys = await cache.keys();
  await Promise.all(keys.slice(0, Math.max(0, keys.length - TILE_LIMIT)).map((k) => cache.delete(k)));
}

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);

  // map tiles (Esri, Wayback): cache first, fill the cache as you browse
  if (/arcgisonline\.com|wayback\.maptiles\.arcgis\.com/.test(url.hostname)) {
    event.respondWith(caches.open(TILES).then(async (cache) => {
      const hit = await cache.match(req);
      if (hit) return hit;
      const res = await fetch(req);
      if (res.ok || res.type === 'opaque') { cache.put(req, res.clone()); trimTiles(); }
      return res;
    }).catch(() => caches.match(req)));
    return;
  }

  if (url.origin !== location.origin || url.pathname.startsWith('/api/')) return;

  // app shell and share pages: network first, cache as fallback
  event.respondWith(fetch(req).then((res) => {
    if (res.ok && !url.pathname.startsWith('/share/')) { const copy = res.clone(); caches.open(SHELL).then((c) => c.put(req, copy)); }
    return res;
  }).catch(async () => (await caches.match(req)) || (req.mode === 'navigate' ? caches.match('/index.html') : Response.error())));
});
