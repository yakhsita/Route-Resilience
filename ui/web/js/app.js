/* Route Resilience: app shell, route planner, incident reports, settings and profile. */
(function () {
  'use strict';
  const { data, util: { esc, reduced } } = SN;
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const store = {
    get(k, d) { try { const v = localStorage.getItem('rr.' + k); return v == null ? d : JSON.parse(v); } catch (_) { return d; } },
    set(k, v) { try { localStorage.setItem('rr.' + k, JSON.stringify(v)); } catch (_) { /* storage unavailable */ } },
  };
  const icon = (id, cls = 'i i-sm') => `<svg class="${cls}" aria-hidden="true"><use href="#i-${id}"/></svg>`;

  /* ================= shared helpers ================= */
  function toast(msg, type = 'ok') {
    const t = document.createElement('div');
    t.className = 'toast ' + type;
    t.textContent = msg;
    $('#toasts').appendChild(t);
    setTimeout(() => { t.classList.add('out'); setTimeout(() => t.remove(), 300); }, 4200);
  }
  function showError(el, msg) { el.textContent = msg; el.hidden = !msg; }
  function segCtl(el, value, onChange) {
    const btns = $$('button', el);
    const set = (v, fire) => {
      btns.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.v === String(v))));
      if (fire && onChange) onChange(v);
    };
    btns.forEach((b) => b.addEventListener('click', () => set(b.dataset.v, true)));
    set(value, false);
    return { set };
  }
  const fmtDist = (m) => m == null ? '—' : m < 1000 ? Math.round(m) + ' m' : (m / 1000).toFixed(m < 10000 ? 2 : 1) + ' km';
  const fmtMin = (m) => { const min = Math.max(1, Math.round(m / 1000 / data.WALK_KMH * 60)); return min < 60 ? min + ' min' : Math.floor(min / 60) + ' h ' + (min % 60) + ' min'; };
  const fmtPoint = (p) => p.lat.toFixed(5) + ', ' + p.lon.toFixed(5);
  /* travel modes: icon, label, verb, typical Bengaluru city speed (km/h; same as the server) */
  const MODES = { walk: ['walk', 'Walk', 'walk', 5], bicycle: ['bike', 'Bicycle', 'ride', 14], two_wheeler: ['scooter', 'Two-wheeler', 'ride', 24], car: ['car', 'Car', 'drive', 20] };
  const fmtDur = (sec) => { const min = Math.max(1, Math.round(sec / 60)); return min < 60 ? min + ' min' : Math.floor(min / 60) + ' h ' + (min % 60) + ' min'; };
  const routeSecs = (rt) => rt.duration_s || rt.distance_m / (MODES[rt.mode || 'walk'][3] / 3.6);
  const routeTime = (rt) => fmtDur(routeSecs(rt));
  function timeAgo(iso) {
    const t = Date.parse(iso); if (!Number.isFinite(t)) return '';
    const s = Math.max(0, (Date.now() - t) / 1000);
    if (s < 60) return 'just now';
    if (s < 3600) return Math.floor(s / 60) + ' min ago';
    if (s < 86400) return Math.floor(s / 3600) + ' h ago';
    if (s < 86400 * 7) return Math.floor(s / 86400) + ' d ago';
    return new Date(t).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
  }
  function parsePoint(value) {
    const parts = value.split(',').map((v) => v.trim());
    if (parts.length !== 2 || parts.some((v) => !v)) return null;
    const [lat, lon] = parts.map(Number);
    if (!Number.isFinite(lat) || !Number.isFinite(lon) || Math.abs(lat) > 90 || Math.abs(lon) > 180) return null;
    return { lat, lon };
  }
  function nearPath(path, point, within = 50) {
    if (!path || path.length < 2) return false;
    const scale = Math.cos(point.lat * Math.PI / 180);
    for (let i = 0; i < path.length - 1; i++) {
      const [lat1, lon1] = path[i], [lat2, lon2] = path[i + 1];
      const dx = (lon2 - lon1) * scale * 111320, dy = (lat2 - lat1) * 110574;
      const px = (point.lon - lon1) * scale * 111320, py = (point.lat - lat1) * 110574;
      const len = dx * dx + dy * dy, t = len ? Math.max(0, Math.min(1, (px * dx + py * dy) / len)) : 0;
      if (Math.hypot(px - t * dx, py - t * dy) <= within) return true;
    }
    return false;
  }
  /** The part of `path` within `radius` metres of `point`, used to draw a blocked stretch. */
  function stretchNear(path, point, radius = 45) {
    const out = [];
    for (const p of path || []) if (SN.geo.metres(p, [point.lat, point.lon]) <= radius) out.push(p);
    return out.length > 1 ? out : null;
  }
  const samePath = (a, b) => a && b && a.length === b.length && a.every((p, i) => Math.abs(p[0] - b[i][0]) < 1e-6 && Math.abs(p[1] - b[i][1]) < 1e-6);

  /* Recently used places and routes, kept in this browser only (localStorage), most-used first. */
  const recent = {
    key: (p) => p.lat.toFixed(4) + ',' + p.lon.toFixed(4),
    places() { return store.get('recentPlaces', []); },
    routes() { return store.get('recentRoutes', []); },
    rank: (list) => list.sort((a, b) => (b.count - a.count) || (b.last - a.last)),
    addPlace(p) {
      if (!p || !Number.isFinite(p.lat) || !Number.isFinite(p.lon)) return;
      const list = this.places(), k = this.key(p), old = list.find((x) => this.key(x) === k);
      const label = p.label || old?.label || null;
      const entry = { lat: +p.lat.toFixed(6), lon: +p.lon.toFixed(6), label, count: (old?.count || 0) + 1, last: Date.now() };
      store.set('recentPlaces', [entry, ...list.filter((x) => this.key(x) !== k)].slice(0, 30));
    },
    addRoute(a, b) {
      if (!a || !b) return;
      const list = this.routes(), k = this.key(a) + '>' + this.key(b), old = list.find((x) => x.k === k);
      const pick = (p, o) => ({ lat: +p.lat.toFixed(6), lon: +p.lon.toFixed(6), label: p.label || o?.label || null });
      store.set('recentRoutes', [{ k, from: pick(a, old?.from), to: pick(b, old?.to), count: (old?.count || 0) + 1, last: Date.now() }, ...list.filter((x) => x.k !== k)].slice(0, 15));
    },
    /** A map-picked point got its address later: name it in the history too (no extra use counted). */
    relabel(p) {
      if (!p?.label) return;
      const k = this.key(p);
      store.set('recentPlaces', this.places().map((x) => this.key(x) === k && !x.label ? { ...x, label: p.label } : x));
      store.set('recentRoutes', this.routes().map((r) => ({ ...r,
        from: this.key(r.from) === k && !r.from.label ? { ...r.from, label: p.label } : r.from,
        to: this.key(r.to) === k && !r.to.label ? { ...r.to, label: p.label } : r.to })));
    },
    clear() { store.set('recentPlaces', []); store.set('recentRoutes', []); },
  };
  SN.history = recent;

  /** Place search field with suggestions. Accepts "lat, lon" too. */
  class Endpoint {
    constructor(input, opts = {}) {
      this.input = input;
      this.list = $('#' + input.id + '-results');
      this.sub = $('#' + input.id + '-sub');
      this.opts = opts;
      this.point = null;
      this.version = 0;
      this.timer = 0;
      input.addEventListener('input', () => {
        this.point = null; this._sub('');
        clearTimeout(this.timer);
        const coords = parsePoint(input.value);
        if (coords) { this.hide(); this.point = { ...coords, label: null }; this._sub(fmtPoint(coords)); this._changed(); return; }
        this._changed();
        if (input.value.trim().length >= 2) this.timer = setTimeout(() => this.search(), 420);
        else if (!input.value.trim()) this.showRecent();
        else this.hide();
      });
      input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); const first = this.list.querySelector('button'); if (!this.list.hidden && first) first.click(); else this.search(true); }
        else if (e.key === 'ArrowDown' && !this.list.hidden) { e.preventDefault(); this.list.querySelector('button')?.focus(); }
        else if (e.key === 'Escape') this.hide();
      });
      input.addEventListener('focus', () => { opts.onFocus && opts.onFocus(); if (!input.value.trim()) this.showRecent(); });
      input.addEventListener('click', () => { if (!input.value.trim() && this.list.hidden) this.showRecent(); });
      input.addEventListener('blur', () => setTimeout(() => { if (!this.list.contains(document.activeElement)) this.hide(); }, 160));
      this.list.addEventListener('keydown', (e) => {
        const items = $$('button', this.list), i = items.indexOf(document.activeElement);
        if (e.key === 'ArrowDown') { e.preventDefault(); items[Math.min(items.length - 1, i + 1)]?.focus(); }
        else if (e.key === 'ArrowUp') { e.preventDefault(); (i <= 0 ? input : items[i - 1]).focus(); }
        else if (e.key === 'Escape') { this.hide(); input.focus(); }
      });
    }
    _sub(text) { this.sub.textContent = text; this.sub.hidden = !text; }
    /** Recent routes (planner only) and most-used places, shown when the box is empty. */
    showRecent() {
      const places = recent.rank(recent.places()).slice(0, 6);
      const routes = this.opts.onRoute ? recent.rank(recent.routes()).slice(0, 4) : [];
      if (!places.length && !routes.length) return;
      const short = (p) => (p.label || fmtPoint(p)).split(', ')[0];
      const used = (n) => n > 1 ? ` · used ${n}×` : '';
      const items = [];
      const head = (t) => { const d = document.createElement('div'); d.className = 'suggest-head'; d.textContent = t; items.push(d); };
      if (routes.length) {
        head('Recent routes');
        routes.forEach((r) => {
          const b = document.createElement('button'); b.type = 'button'; b.setAttribute('role', 'option'); b.className = 'recent';
          b.innerHTML = `${icon('route')}<span>${esc(short(r.from))} → ${esc(short(r.to))}<small>${timeAgo(new Date(r.last).toISOString())}${used(r.count)}</small></span>`;
          b.addEventListener('click', () => { this.hide(); this.opts.onRoute(r.from, r.to); });
          items.push(b);
        });
      }
      if (places.length) {
        head(routes.length ? 'Recent places' : 'Recent places');
        places.forEach((p) => {
          const b = document.createElement('button'); b.type = 'button'; b.setAttribute('role', 'option'); b.className = 'recent';
          const [first, ...rest] = (p.label || fmtPoint(p)).split(', ');
          b.innerHTML = `${icon('pin')}<span>${esc(first)}<small>${esc(rest.join(', '))}${used(p.count)}</small></span>`;
          b.addEventListener('click', () => { this.set(p, p.label); this.hide(); this.opts.onPicked && this.opts.onPicked(this); });
          items.push(b);
        });
      }
      const clear = document.createElement('button'); clear.type = 'button'; clear.className = 'suggest-clear'; clear.textContent = 'Clear history';
      clear.addEventListener('click', () => { recent.clear(); this.hide(); toast('Search history cleared.'); });
      items.push(clear);
      this.list.replaceChildren(...items);
      this.list.hidden = false;
    }
    _changed() { this.opts.onChange && this.opts.onChange(this); }
    hide() { this.list.hidden = true; }
    async search(explicit) {
      const query = this.input.value.trim(), v = ++this.version;
      if (query.length < 2) return;
      this.list.innerHTML = '<div class="empty" style="padding:10px 12px;text-align:left">Searching…</div>';
      this.list.hidden = false;
      try {
        const places = await data.searchAddress(query, this.opts.bias ? this.opts.bias() : null);
        if (v !== this.version || this.input.value.trim() !== query) return;
        if (!places.length) { this.list.innerHTML = '<div class="empty" style="padding:12px">No matching places. Try a landmark or area name, or click the map.</div>'; this.list.hidden = false; return; }
        this.list.replaceChildren(...places.slice(0, 8).map((p) => {
          const b = document.createElement('button');
          b.type = 'button'; b.setAttribute('role', 'option');
          const [head, ...rest] = p.label.split(', ');
          b.innerHTML = `${esc(head)}<small>${esc(rest.join(', '))}${Number.isFinite(p.distance_m) ? ' · ' + fmtDist(p.distance_m) + ' away' : ''}${p.offline ? ' · built-in list' : ''}</small>`;
          b.addEventListener('click', () => { this.set(p, p.label); recent.addPlace({ ...p }); this.input.focus(); this.hide(); this.opts.onPicked && this.opts.onPicked(this); });
          return b;
        }));
        this.list.hidden = false;
      } catch (error) {
        if (v !== this.version) return;
        this.list.innerHTML = `<div class="empty" style="padding:12px;text-align:left"><b>Search unavailable</b>${esc(error.message)} You can still type coordinates (lat, lon) or click the map.</div>`;
        this.list.hidden = false;
        if (explicit) this.opts.onError && this.opts.onError(error.message);
      }
    }
    set(point, label) {
      ++this.version; clearTimeout(this.timer);
      this.point = { lat: point.lat, lon: point.lon, label: label || null };
      this.input.value = label || fmtPoint(point);
      this.input.title = this.input.value;
      this._sub(label ? '' : 'Looking up address…');
      this._changed();
      if (!label) {
        const p = this.point;
        data.reverse(point.lat, point.lon).then((a) => {
          if (this.point !== p) return;
          const name = data.formatAddress(a);
          if (!name) { this._sub(''); return; }
          p.label = name; this.input.value = name; this.input.title = name + ' (' + fmtPoint(point) + ')'; this._sub('');
          recent.relabel(p);
          this.opts.onLabel && this.opts.onLabel(this);
        });
      }
    }
    clear() { ++this.version; this.point = null; this.input.value = ''; this._sub(''); this.hide(); }
    swapWith(other) {
      const a = { p: this.point, v: this.input.value }, b = { p: other.point, v: other.input.value };
      this.point = b.p; this.input.value = b.v; this._sub('');
      other.point = a.p; other.input.value = a.v; other._sub('');
    }
  }

  function freshLocation() {
    return new Promise((resolve, reject) => {
      if (!navigator.geolocation) return reject(new Error('Location is not available in this browser.'));
      navigator.geolocation.getCurrentPosition(
        (pos) => resolve({ lat: pos.coords.latitude, lon: pos.coords.longitude, heading: pos.coords.heading }),
        (err) => reject(new Error(err.code === 1 ? 'Location permission was denied.' : 'Could not get your location. Try again outdoors or pick on the map.')),
        { enableHighAccuracy: true, timeout: 15000, maximumAge: 5000 });
    });
  }

  /** Before/after container: side by side, single, or a draggable swipe divider. */
  function makeCompare(compare, maps) {
    const handle = document.createElement('div');
    handle.className = 'swipe-handle';
    handle.innerHTML = `<button class="swipe-grip" type="button" aria-label="Drag to compare. Arrow keys move the divider.">${icon('swipe')}</button>`;
    compare.appendChild(handle);
    const grip = handle.firstChild;
    let split = 50;
    const set = (v) => { split = Math.max(2, Math.min(98, v)); compare.style.setProperty('--split', split + '%'); };
    set(50);
    grip.addEventListener('pointerdown', (e) => {
      e.preventDefault(); grip.setPointerCapture(e.pointerId);
      const move = (ev) => { const r = compare.getBoundingClientRect(); set((ev.clientX - r.left) / r.width * 100); };
      const up = () => { grip.removeEventListener('pointermove', move); grip.removeEventListener('pointerup', up); };
      grip.addEventListener('pointermove', move); grip.addEventListener('pointerup', up);
    });
    grip.addEventListener('keydown', (e) => { if (e.key === 'ArrowLeft') set(split - 5); if (e.key === 'ArrowRight') set(split + 5); });
    return {
      mode(m) {
        compare.classList.toggle('is-swipe', m === 'swipe');
        compare.classList.toggle('is-split', m === 'split');
        requestAnimationFrame(() => maps.forEach((x) => { x._resize(); x.draw(); }));
      },
    };
  }

  SN.ui = { makeCompare, toast, showError, segCtl, fmtDist, timeAgo, Endpoint, freshLocation, icon, $, $$, store };

  /* ================= settings ================= */
  const settings = SN.settings = {
    basemap: ['streets', 'satellite'].includes(store.get('basemap', 'streets')) ? store.get('basemap', 'streets') : 'streets',
    showReports: store.get('showReports', true),
    offline: false,
    theme: document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light',
  };
  const maps = SN.maps = [];
  const basemapCtls = {};
  function bindBasemap(name, mapList) {
    const el = $(`[data-basemap-for="${name}"]`);
    if (!el) return;
    basemapCtls[name] = segCtl(el, settings.basemap, (v) => mapList.forEach((m) => m.setBasemap(v)));
    mapList.forEach((m) => m.setBasemap(settings.basemap));
  }
  SN.bindBasemap = bindBasemap;

  /* ================= shell: navigation ================= */
  const shell = $('#shell');
  const VIEWS = {
    plan: ['Route planner', 'Bengaluru · routes that avoid closures, accidents and floods'],
    report: ['Incident reports', 'Flag closures, flooding and accidents for review'],
    roads: ['City roads analyser', 'Any area: network resilience, critical roads and U-Net road extraction on dated imagery'],
    cases: ['Case studies', 'Road disruptions in Bengaluru and Kathmandu on dated satellite imagery'],
    settings: ['Settings', ''],
    profile: ['Profile', ''],
  };
  let current = null;
  const onShow = {};
  SN.onShow = onShow;
  function showView(id) {
    if (!VIEWS[id]) id = 'plan';
    if (id === current) return;
    current = id; SN.currentView = id;
    $$('.view').forEach((v) => { v.hidden = v.id !== 'view-' + id; });
    $$('.nav-item, .tab-item').forEach((a) => { if (a.dataset.view === id) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); });
    $('#view-title').textContent = VIEWS[id][0];
    $('#view-sub').textContent = VIEWS[id][1];
    document.title = VIEWS[id][0] + ' · Route Resilience';
    if (location.hash !== '#' + id) history.replaceState(null, '', '#' + id);
    shell.classList.remove('nav-open');
    SN.tip.hide();
    if (id !== 'plan') setPlanMode(null);
    onShow[id] && onShow[id]();
  }
  SN.showView = showView;
  addEventListener('hashchange', () => showView(location.hash.slice(1)));
  if (document.documentElement.classList.contains('nav-collapsed')) shell.classList.add('is-collapsed');
  $('#sb-toggle').addEventListener('click', () => {
    const c = shell.classList.toggle('is-collapsed');
    store.set('navCollapsed', c);
    $('#sb-toggle').setAttribute('aria-expanded', String(!c));
    $('#sb-toggle').setAttribute('aria-label', c ? 'Expand sidebar' : 'Collapse sidebar');
  });
  $('#menu-btn').addEventListener('click', () => shell.classList.add('nav-open'));
  $('#tab-more').addEventListener('click', () => shell.classList.add('nav-open'));

  /* ================= installable phone app ================= */
  // the service worker needs a secure origin: https, or http://localhost / 127.0.0.1
  if ('serviceWorker' in navigator && window.isSecureContext) {
    addEventListener('load', () => navigator.serviceWorker.register('sw.js').catch(() => { /* app still works online */ }));
  }
  let installPrompt = null;
  const standalone = matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  addEventListener('beforeinstallprompt', (e) => { e.preventDefault(); installPrompt = e; $('#install-btn').hidden = false; });
  $('#install-btn').addEventListener('click', async () => {
    if (!installPrompt) return;
    installPrompt.prompt();
    const { outcome } = await installPrompt.userChoice;
    installPrompt = null; $('#install-btn').hidden = true;
    if (outcome === 'accepted') toast('Installed. Open Route Resilience from your home screen.');
  });
  if (standalone) $('#install-card').hidden = true;
  else if (/iPhone|iPad|iPod/.test(navigator.userAgent)) $('#install-hint').textContent = 'On iPhone: tap the Share button in Safari, then "Add to Home Screen". It opens full-screen like an app.';
  else if (!window.isSecureContext) $('#install-hint').textContent = 'Installing needs a secure address (https, or localhost on this computer). Start the server with --cert and --key, or use a tunnel; see the README.';
  $('#scrim').addEventListener('click', () => shell.classList.remove('nav-open'));

  /* ================= emergency menu ================= */
  const sosBtn = $('#sos-btn'), sosMenu = $('#sos-menu');
  function openSos(open) {
    sosMenu.hidden = !open;
    sosBtn.setAttribute('aria-expanded', String(open));
    if (open) sosMenu.querySelector('.sos-item')?.focus();
  }
  sosBtn.addEventListener('click', (e) => { e.stopPropagation(); openSos(sosMenu.hidden); });
  document.addEventListener('click', (e) => { if (!sosMenu.hidden && !sosMenu.contains(e.target)) openSos(false); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !sosMenu.hidden) { openSos(false); sosBtn.focus(); } });
  sosMenu.addEventListener('keydown', (e) => {
    const items = $$('.sos-item, .sos-tile', sosMenu), i = items.indexOf(document.activeElement);
    if (e.key === 'ArrowDown') { e.preventDefault(); items[(i + 1) % items.length].focus(); }
    if (e.key === 'ArrowUp') { e.preventDefault(); items[(i - 1 + items.length) % items.length].focus(); }
  });

  /* ================= Route planner ================= */
  const plan = {
    routes: null, loading: false, searched: false, error: null, mode: MODES[store.get('mode', 'walk')] ? store.get('mode', 'walk') : 'walk',
    currentLocation: null, hazardPath: null, inspect: null,
  };
  const avoidIds = new Set();
  let fetchId = 0, routeTimer = 0, planMode = null, journey = { active: false, watch: null, last: null, lastAt: 0, heading: null };
  const planErr = $('#plan-error');
  const planMap = new SN.Map($('#plan-map'), {
    label: 'Route map', onPick: planPick, onView: () => SN._planView && SN._planView(), onReport: (h) => openReportPopup(planMap, h), onPopupClose: () => { plan.inspect = null; drawPlan(); },
  });
  const afterMap = new SN.Map($('#plan-after-map'), { label: 'Rerouted map', onReport: (h) => openReportPopup(afterMap, h) });
  planMap.link(afterMap);
  maps.push(planMap, afterMap);
  bindBasemap('plan', [planMap, afterMap]);

  const src = new Endpoint($('#src'), { onRoute: (a, b) => { src.set(a, a.label); dst.set(b, b.label); }, onChange: () => scheduleRoute(), onFocus: () => setActive('start'), onError: (m) => showError(planErr, m), bias: () => plan.currentLocation || src.point, onLabel: () => drawPlan() });
  const dst = new Endpoint($('#dst'), { onRoute: (a, b) => { src.set(a, a.label); dst.set(b, b.label); }, onChange: () => scheduleRoute(), onFocus: () => setActive('end'), onError: (m) => showError(planErr, m), bias: () => plan.currentLocation || src.point, onLabel: () => drawPlan() });
  let activeEnd = 'start';
  function setActive(which) {
    activeEnd = which;
    $$('#plan-form .ep').forEach((e) => e.classList.toggle('is-active', e.dataset.ep === which));
  }
  $('#swap').addEventListener('click', () => { src.swapWith(dst); scheduleRoute(); });
  $('#clear-route').addEventListener('click', () => { src.clear(); dst.clear(); avoidIds.clear(); scheduleRoute(); setActive('start'); src.input.focus(); });

  function scheduleRoute() {
    ++fetchId; clearTimeout(routeTimer);
    Object.assign(plan, { routes: null, searched: false, loading: false, error: null, hazardPath: null });
    showError(planErr, '');
    $('#clear-route').hidden = !(src.point || dst.point || src.input.value || dst.input.value);
    renderPlan();
    if (src.point && dst.point) { plan.loading = true; renderPlan(); routeTimer = setTimeout(() => findRoutes(), 250); }
  }

  async function findRoutes(options = {}) {
    if (!src.point || !dst.point) return;
    const id = ++fetchId;
    if (!options.background) { plan.loading = true; renderPlan(); }
    try {
      const res = await data.getRouteResult('normal', src.point, dst.point, 0, null, {
        avoid_report_ids: [...avoidIds], force_reroute: !!options.force, journey_active: journey.active, mode: plan.mode,
        current_location: options.currentLocation || plan.currentLocation,
        heading: journey.active && options.force ? journey.heading : null,
      });
      if (id !== fetchId) return;
      const before = plan.routes?.lower_risk?.path;
      Object.assign(plan, { routes: res, loading: false, searched: true, error: null });
      if (!options.background && !journey.active) { recent.addPlace(src.point); recent.addPlace(dst.point); recent.addRoute(src.point, dst.point); }
      if (options.replan && before && JSON.stringify(before) !== JSON.stringify(res.lower_risk.path)) toast('Route updated to avoid a new incident.');
      live.routeKey = null; live.sig = null;
      setTimeout(refreshLive, 50);
      plan.hazardPath = options.force && options.previousPath && !res.hazard_blocked && res.avoided_report_ids?.length ? options.previousPath : null;
      renderPlan();
      if (!options.background) fitRoute(false);
    } catch (error) {
      if (id !== fetchId) return;
      Object.assign(plan, { routes: null, loading: false, searched: true, error: error.message });
      renderPlan();
    }
  }

  /** Zoom both maps to just the route (after the panel and split layout have settled). */
  function fitRoute(smooth) {
    const res = plan.routes; if (!res) return;
    const pts = [...res.lower_risk.path, ...res.shortest.path];
    requestAnimationFrame(() => requestAnimationFrame(() => { planMap._resize(); afterMap._resize(); planMap.fit(smooth, pts); }));
  }
  addEventListener('resize', () => { if (current === 'plan' && plan.routes) { clearTimeout(fitRoute.t); fitRoute.t = setTimeout(() => fitRoute(false), 250); } });

  /** Why the recommended route differs from the shortest one, if it does. */
  function routeChange(res) {
    if (!res) return null;
    const s = res.shortest, l = res.lower_risk;
    if (samePath(s.path, l.path) && !plan.hazardPath) return null;
    const before = plan.hazardPath || s.path;
    const reports = visibleReports().filter((h) => nearPath(before, h) && !nearPath(l.path, h, 30));
    const incidents = (res.traffic?.incidents || []).filter((i) => s.traffic_incident_ids?.includes(i.id) && !l.traffic_incident_ids?.includes(i.id));
    const blocked = [];
    reports.forEach((h) => { const seg = stretchNear(before, h); blocked.push({ path: seg || [[h.lat, h.lon], [h.lat + 1e-5, h.lon + 1e-5]], label: h.label, report: h }); });
    if (!reports.length && !incidents.length && !res.traffic?.route_changed) return null;
    return { before, after: l.path, reports, incidents, blocked };
  }

  function stepText(step) {
    const m = step.maneuver || {}, name = step.name || 'an unnamed road', mod = m.modifier || '';
    if (m.type === 'depart') return `Head out on ${name}`;
    if (m.type === 'arrive') return 'Arrive at your destination';
    if (mod === 'uturn') return `Make a U-turn on ${name}`;
    if (m.type === 'roundabout' || m.type === 'rotary') return `At the roundabout, take exit ${m.exit || ''} onto ${name}`;
    if (m.type === 'new name' || m.type === 'continue' || mod === 'straight') return `Continue on ${name}`;
    if (mod) return `${mod[0].toUpperCase() + mod.slice(1)} onto ${name}`.replace(/^(Left|Right|Slight|Sharp)/, (w) => 'Turn ' + w.toLowerCase());
    return `Continue on ${name}`;
  }
  function stepIcon(step) {
    const mod = step.maneuver?.modifier || '';
    return mod.includes('left') ? 'turn-l' : mod.includes('right') ? 'turn-r' : 'straight';
  }
  function viaRoads(steps) {
    const by = new Map();
    (steps || []).forEach((s) => { if (s.name) by.set(s.name, (by.get(s.name) || 0) + (s.distance || 0)); });
    return [...by.entries()].sort((a, b) => b[1] - a[1]).slice(0, 2).map(([n]) => n);
  }

  const EXAMPLES = [
    { from: { lat: 12.961858, lon: 77.533593, label: 'Attiguppe Metro Station, Hampi Nagar' }, to: { lat: 12.964598, lon: 77.506586, label: 'Dr. Ambedkar Institute of Technology, Mallathahalli' }, note: 'West Bengaluru · works offline too' },
    { from: { lat: 12.93705, lon: 77.62695, label: 'Sony World Junction, Koramangala' }, to: { lat: 12.92530, lon: 77.61860, label: 'Kendriya Sadan, Koramangala 2nd Block' }, note: 'Along the Ejipura flyover works' },
    { from: { lat: 12.93460, lon: 77.61150, label: 'Nexus Mall, Hosur Road' }, to: { lat: 12.94400, lon: 77.63000, label: 'Ejipura Main Road' }, note: 'Across Koramangala' },
  ];

  function renderPlan() {
    const el = $('#plan-panel');
    const res = plan.routes;
    let html = '';
    if (!src.point && !dst.point && !plan.loading) {
      html = `<div class="panel-section"><div class="sec-head"><h3>Try a route</h3></div><div class="examples">${EXAMPLES.map((e, i) =>
        `<button type="button" class="example" data-example="${i}"><span><b>${esc(e.from.label.split(',')[0])} → ${esc(e.to.label.split(',')[0])}</b><small>${esc(e.note)}</small></span>${icon('route')}</button>`).join('')}</div>
        <p class="hint">Or type a place, or click the map to drop the start and then the destination.</p></div>`;
    } else if (plan.loading) {
      html = '<div class="panel-section"><div class="skel"><i></i><i></i><i></i></div></div>';
    } else if (plan.error) {
      html = `<div class="panel-section"><div class="notice bad">${icon('alert')}<span><b>No route.</b> ${esc(plan.error)}</span></div><button class="btn sm" type="button" data-retry>Try again</button></div>`;
    } else if (!res) {
      html = `<div class="panel-section"><p class="hint">${src.point ? 'Now choose a destination, or click the map.' : 'Choose a starting point, or click the map.'}</p></div>`;
    } else {
      const route = res.lower_risk, change = routeChange(res);
      const via = viaRoads(route.steps);
      plan.why = null;
      const md = MODES[route.mode || 'walk'];
      html += `<div class="panel-section"><div class="route-sum"><span class="big">${routeTime(route)}<small>${fmtDist(route.distance_m)} ${md[2]}</small></span>${via.length ? `<span class="via">via ${esc(via.join(' and '))}</span>` : ''}</div>`;
      if (route.source === 'offline_main_roads') html += `<div class="notice">${icon('info')}<span><b>Offline route.</b> ${esc(route.offline_reason || 'The public router could not be reached.')} This route uses the built-in Bengaluru main-road network${route.connector_m > 30 ? `, with about ${fmtDist(route.connector_m)} of straight-line walking to reach it` : ''}.</span></div>`;
      if (res.hazard_blocked) html += `<div class="notice bad">${icon('alert')}<span><b>Every route found crosses a reported issue.</b> Showing the shortest one. Check the reports before you set off.</span></div>`;
      else if (res.traffic?.closure_on_recommended_route) html += `<div class="notice bad">${icon('alert')}<span><b>This route passes a reported closure</b> and no way around it was found.</span></div>`;
      if (change) {
        const why = change.reports.length
          ? change.reports.map((h) => `${esc(h.label.toLowerCase())}${h.address ? ' on ' + esc(h.address.split(',')[0]) : ''}`).join(', ')
          : change.incidents.length ? change.incidents.map((i) => esc(i.label)).join(', ') : 'live traffic incidents';
        const extra = res.lower_risk.distance_m - res.shortest.distance_m;
        plan.why = why;
        html += `<div class="notice warn">${icon('detour')}<span><b>Rerouted</b> around ${why}.${extra != null && extra > 0 ? ` +${fmtDist(extra)}.` : ''} ${journey.active ? '' : 'Compare the before and after maps.'}</span></div>`;
      }
      html += '</div>';
      html += journey.active
        ? '<div class="plan-duo"><div class="panel-section" id="plan-journey"></div><div class="panel-section" id="plan-live"></div></div>'
        : '<div class="plan-duo"><div class="panel-section ra-route" id="plan-analysis"></div><div class="panel-section" id="plan-live"></div></div>';
    }
    if (!res && !plan.loading) html += '<div class="panel-section" id="plan-live"></div>';
    el.innerHTML = html;
    $('#view-plan .workspace').classList.toggle('has-route', !!(res && !plan.loading && !plan.error));
    renderLive();
    if (res && !plan.loading && !plan.error) loadRouteAnalysis(res.lower_risk); else { ra.key = null; ra.data = null; }
    renderRouteAnalysis();
    renderJourney();
    renderNav();
    drawPlan();
  }
  $('#plan-panel').addEventListener('click', (e) => {
    const ex = e.target.closest('[data-example]');
    if (ex) { const x = EXAMPLES[+ex.dataset.example]; src.set(x.from, x.from.label); dst.set(x.to, x.to.label); return; }
    if (e.target.closest('[data-retry]')) findRoutes();
    if (e.target.closest('[data-ra-run]')) return analyseRouteArea();
    if (e.target.closest('[data-view-route]')) { fitRoute(true); return; }
    if (e.target.closest('[data-ra-open]')) { e.preventDefault(); if (ra.data?.area) SN.analyser.open(ra.data.area.id).then(() => SN.showView('roads')); return; }
    const li = e.target.closest('[data-live]');
    if (li) {
      const raw = liveIncidents().find((x) => x.id === li.dataset.live) || (plan.routes?.traffic?.incidents || []).find((x) => x.id === li.dataset.live);
      if (raw) { const g = raw.geometry, path = raw.path || SN.geo.fromLonLat(g.type === 'Point' ? [g.coordinates] : g.coordinates); planMap.fit(true, path.length > 1 ? path : [path[0], path[0]]); }
      return;
    }
    const row = e.target.closest('[data-report]');
    if (row) { const h = data.getHazards().find((r) => r.id === +row.dataset.report); if (h) { planMap.centerOn(h.lat, h.lon, 17); openReportPopup(planMap, h); } }
  });

  function visibleReports() { return settings.showReports ? data.getHazards().filter((h) => h.status !== 'resolved') : []; }

  /* ----- live incidents: TomTom (when a key is set) + open community reports, refreshed every minute ----- */
  const live = { data: null, at: 0, error: null, busy: false };
  const LIVE_MS = 60000;
  function liveBbox() {
    const res = plan.routes;
    if (res) {
      const pts = res.lower_risk.path.concat(res.shortest.path);
      const la = pts.map((p) => p[0]), lo = pts.map((p) => p[1]);
      return [Math.min(...la) - 0.004, Math.min(...lo) - 0.004, Math.max(...la) + 0.004, Math.max(...lo) + 0.004];
    }
    if (!planMap.M.w) return null;
    const b = planMap.viewBounds().bbox;
    return b[2] - b[0] > 0.4 || b[3] - b[1] > 0.4 ? null : b;
  }
  async function refreshLive() {
    if (current !== 'plan' || live.busy || document.hidden) return;
    const bbox = liveBbox();
    if (!bbox) { live.data = null; renderLive(); return; }
    live.busy = true;
    try { live.data = await data.liveIncidents(bbox.map((v) => +v.toFixed(5))); live.at = Date.now(); live.error = null; }
    catch (error) { live.error = error.message; }
    finally { live.busy = false; }
    // new or cleared incidents/reports around the route: plan again so the route avoids them
    if (plan.routes && live.data && !plan.loading) {
      const sig = [...(live.data.traffic?.incidents || []).map((i) => 't' + i.id), ...(live.data.reports || []).map((r) => 'r' + r.id + r.status)].sort().join('|');
      const routeKey = plan.routes.lower_risk.path.length + ':' + plan.routes.lower_risk.path[0];
      if (live.routeKey === routeKey && live.sig != null && live.sig !== sig) {
        live.sig = sig;
        toast('Incidents changed near your route. Checking for a better route…');
        return findRoutes({ background: true, replan: true });
      }
      if (live.routeKey !== routeKey) live.routeKey = routeKey;
      live.sig = sig;
    }
    renderLive(); drawPlan();
  }
  setInterval(refreshLive, LIVE_MS);
  let liveTimer = 0;
  const scheduleLive = () => { clearTimeout(liveTimer); liveTimer = setTimeout(refreshLive, 700); };
  SN._planView = () => { if (!plan.routes) scheduleLive(); };
  function liveIncidents() {
    return (live.data?.traffic?.incidents || []).map((i) => {
      const g = i.geometry, coords = g.type === 'Point' ? [g.coordinates] : g.coordinates;
      return { ...i, path: SN.geo.fromLonLat(coords) };
    });
  }
  /* Live traffic (TomTom) appears only when a key is connected; otherwise this section lists community reports. */
  const LIVE_FILTERS = [
    ['all', 'All', () => true],
    ['closure', 'Closures', (x) => x.cats.some((c) => c === 7 || c === 8)],
    ['accident', 'Accidents', (x) => x.cats.some((c) => c === 1 || c === 14) || x.type === 'accident'],
    ['flood', 'Flooding', (x) => x.cats.some((c) => c === 4 || c === 11) || x.type === 'disaster'],
    ['works', 'Roadworks', (x) => x.cats.includes(9) || x.type === 'construction'],
    ['jam', 'Congestion', (x) => x.cats.includes(6)],
  ];
  const DELAY = { 1: ['Minor delay', 'info'], 2: ['Moderate delay', 'warn'], 3: ['Major delay', 'bad'], 4: ['Closed', 'bad'] };
  let liveFilter = 'all';
  function renderLive() {
    const el = $('#plan-live');
    if (!el) return;
    const res = plan.routes, route = res?.lower_risk;
    const feed = live.data?.traffic?.status;
    const on = feed && feed !== 'disabled';
    const near = (path) => !route || path.some((p) => nearPath(route.path, { lat: p[0], lon: p[1] }, 60));
    let items = [];
    const toItem = (i) => {
      const g = i.geometry, path = i.path || SN.geo.fromLonLat(g.type === 'Point' ? [g.coordinates] : g.coordinates);
      return { kind: 'traffic', i: { ...i, path }, cats: i.categories || [], closure: i.categories?.includes(8),
        title: i.label, sub: i.road || (i.road_numbers || []).join(', '), text: i.description !== i.label ? i.description : '', delay: i.delay, at: i.reported_at, pos: path[Math.floor(path.length / 2)] };
    };
    const avoided = [];
    if (on && route) {
      // what the planner routed around, from the plan itself
      const onIds = new Set(route.traffic_incident_ids || []);
      (res.traffic?.incidents || []).forEach((i) => {
        if (onIds.has(i.id)) items.push(toItem(i));
        else if (res.shortest.traffic_incident_ids?.includes(i.id)) avoided.push(toItem(i));
      });
      liveIncidents().filter((i) => near(i.path) && !onIds.has(i.id) && !avoided.some((a) => a.i.id === i.id)).forEach((i) => items.push(toItem(i)));
    } else if (on) liveIncidents().forEach((i) => items.push(toItem(i)));
    const reports = route ? visibleReports().filter((h) => nearPath(route.path, h)) : (live.data?.reports || visibleReports()).filter((h) => h.status !== 'resolved');
    reports.forEach((h) => items.push({ kind: 'report', h, cats: [], type: h.hazard_type, pos: [h.lat, h.lon] }));
    if (route) visibleReports().filter((h) => nearPath(res.shortest.path, h) && !nearPath(route.path, h))
      .forEach((h) => avoided.push({ kind: 'report', h, cats: [], type: h.hazard_type, pos: [h.lat, h.lon] }));
    const counts = Object.fromEntries(LIVE_FILTERS.map(([k, , f]) => [k, items.filter(f).length]));
    items = items.filter(LIVE_FILTERS.find((x) => x[0] === liveFilter)[2]);
    const sev = (x) => x.closure ? 0 : x.cats.some((c) => c === 1 || c === 11) || x.type === 'accident' || x.type === 'disaster' ? 1 : 2;
    const c = !route && planMap.M.w ? planMap.viewBounds().center : null;
    const dist = (x) => c ? (x.pos[0] - c[0]) ** 2 + (x.pos[1] - c[1]) ** 2 : 0;
    items.sort((a, b) => sev(a) - sev(b) || (b.delay || 0) - (a.delay || 0) || dist(a) - dist(b));

    const title = on ? (route ? 'Live traffic on this route' : 'Live traffic in view') : (route ? 'Reported issues on this route' : 'Reported issues in view');
    const meta = on ? `<span class="live-dot${feed === 'available' ? '' : ' off'}"></span>${feed === 'available' ? 'TomTom live' : feed === 'area_too_large' ? 'zoom in for TomTom' : 'TomTom unavailable'}` : 'community reports';
    let html = `<div class="sec-head"><h3>${title}</h3><span class="meta">${meta}</span></div>`;
    if (on) html += `<div class="chips">${LIVE_FILTERS.map(([k, label]) => `<button type="button" class="chip${liveFilter === k ? ' is-on' : ''}" data-live-filter="${k}" aria-pressed="${liveFilter === k}">${label}<b>${counts[k]}</b></button>`).join('')}</div>`;
    const keyKinds = on ? ['closure', 'accident', 'flood', 'lane', 'works', 'hazard', 'jam', 'breakdown', 'weather'] : ['accident', 'flood', 'works', 'other'];
    html += `<details class="acc"><summary>Symbols${icon('chev', 'i i-sm chev')}</summary><div class="symbol-key acc-body">${keyKinds.map((k) => `<span>${SN.kinds.badge(k)}${SN.kinds.KINDS[k][2]}</span>`).join('')}<span class="hint">Dashed outline = unverified report</span></div></details>`;
    const K = SN.kinds;
    const rowHtml = (x) => {
      if (x.kind === 'report') {
        const h = x.h, k = K.incidentKind(null, h.hazard_type);
        return `<li class="row clickable" data-report="${h.id}">${K.badge(k)}<div><div class="row-title">${esc(data.HAZARD_TITLES[h.hazard_type] || h.label)}</div><div class="row-sub">${esc(h.address || fmtPoint(h))}</div>${h.description ? `<div class="row-sub">“${esc(h.description)}”</div>` : ''}<div class="row-meta">Community report · ${h.status === 'confirmed' ? 'confirmed' : 'unverified'}${h.reported_at ? ' · ' + timeAgo(h.reported_at) : ''}</div></div><span></span></li>`;
      }
      const i = x.i, k = K.incidentKind(x.cats), d = DELAY[x.delay];
      return `<li class="row clickable" data-live="${esc(i.id)}">${K.badge(k)}<div><div class="row-title">${esc(x.title)}</div><div class="row-sub">${esc(x.sub || '')}</div>${x.text ? `<div class="row-sub">${esc(x.text)}</div>` : ''}<div class="row-meta">TomTom${x.at ? ' · ' + timeAgo(x.at) : ''}</div></div>${d ? `<span class="pill ${d[1]}">${d[0]}</span>` : '<span></span>'}</li>`;
    };
    if (route && avoided.length) {
      const extra = route.distance_m - res.shortest.distance_m;
      html += `<div class="notice ok">${icon('detour')}<span><b>Route chosen to avoid ${avoided.length} ${avoided.length === 1 ? 'issue' : 'issues'}</b> on the direct way${extra > 5 ? `, for ${fmtDist(extra)} extra walking` : ''}.</span></div>
        <div class="live-group">Avoided</div><ul class="rows" style="margin:0 -16px">${avoided.map(rowHtml).join('')}</ul>`;
    }
    if (route && (avoided.length || items.length)) html += `<div class="live-group">${items.length ? 'Still on your route' : 'On your route'}</div>`;
    const list = items.slice(0, route ? 15 : 10).map(rowHtml).join('');
    html += items.length ? `<ul class="rows" style="margin:0 -16px">${list}</ul>` : `<p class="hint">${route ? (avoided.length ? 'Nothing left on the chosen route.' : 'Nothing reported on this route.') : 'Nothing reported in the map view.'}</p>`;
    html += `<p class="hint">${live.at ? 'Updated ' + timeAgo(new Date(live.at).toISOString()) + ' · refreshes every minute' : live.error ? esc(live.error) : 'Checking…'}${route ? '. The route is re-planned when something new appears.' : ''}</p>`;
    el.innerHTML = html;
  }
  $('#plan-panel').addEventListener('click', (e) => {
    const f = e.target.closest('[data-live-filter]');
    if (f) { liveFilter = f.dataset.liveFilter; renderLive(); }
  });

  /* ----- route analysis: uses a finished City roads analysis that covers the route ----- */
  const ra = { key: null, data: null, error: null, job: null };
  async function loadRouteAnalysis(route, force) {
    const key = route.path.length + ':' + route.path[0] + ':' + route.path.at(-1);
    if (ra.key === key && !force) return;
    ra.key = key; ra.data = null; ra.error = null;
    renderRouteAnalysis();
    try {
      const r = await data.routeAnalysis(route.path);
      if (ra.key !== key) return;
      ra.data = r;
    } catch (error) { if (ra.key === key) ra.error = error.message; }
    renderRouteAnalysis(); drawPlan();
    if (ra.data && !ra.data.covered && ra.data.fits && !ra.job && !ra.autoTried?.has(key)) {
      (ra.autoTried ||= new Set()).add(key);
      analyseRouteArea();  // prepare the full analysis straight away; cached for next time
    }
  }
  function routeCard() {
    const res = plan.routes; if (!res) return '';
    const o = res.shortest, r = res.lower_risk;
    const same = Math.abs(o.distance_m - r.distance_m) < 5 && o.path.length === r.path.length;
    const name = (ep) => esc((ep.point?.label || (ep.point ? fmtPoint(ep.point) : '')).split(',').slice(0, 2).join(','));
    const col = (cls, title, rt) => `<div class="${cls}"><small>${title}</small><b>${fmtDist(rt.distance_m)}</b><span>${routeTime(rt)} ${MODES[rt.mode || 'walk'][2]}</span></div>`;
    const dKm = r.distance_m - o.distance_m;
    const dMin = Math.round(routeSecs(r) / 60) - Math.round(routeSecs(o) / 60);
    const sign = (v) => (v >= 0 ? '+' : '−') + Math.abs(v);
    return `<div class="rc"><div class="rc-ends"><span class="a">${name(src)}</span><span class="b">${name(dst)}</span></div>
      ${same ? `<div class="rc-cmp one">${col('alt', 'Recommended route', r)}</div>`
        : `<div class="rc-cmp">${col('', 'Original route', o)}${col('alt', 'Alternative route', r)}</div>`}
      <div class="rc-foot">${same ? '<span class="rc-delta ok">Direct route is clear</span>'
        : `<span class="rc-delta${dKm <= 0 ? ' ok' : ''}"><span>${dKm >= 0 ? '+' : '−'}${fmtDist(Math.abs(dKm))}</span><span>${sign(dMin)} min</span></span>`}
        <button class="btn primary sm" type="button" data-view-route>View route →</button></div>
      ${!same && plan.why ? `<p class="rc-why">Alternative avoids ${plan.why}.</p>` : ''}</div>`;
  }
  function renderRouteAnalysis() {
    const el = $('#plan-analysis');
    if (!el) return;
    const d = ra.data;
    let more = '';
    if (ra.job) {
      const step = ra.job.steps?.find((s) => s.state === 'running');
      more = `<p class="hint"><span class="spinner" style="display:inline-block;vertical-align:-2px;margin-right:6px"></span>Analysing this area: ${esc(step ? step.label.toLowerCase() : 'starting')}…</p>`;
    } else if (ra.error) more = `<p class="hint">${esc(ra.error)}</p>`;
    else if (!d) more = '<div class="skel"><i></i><i></i></div>';
    else if (!d.covered) more = d.fits ? `<button class="btn sm" type="button" data-ra-run>${icon('ai')}Analyse this area</button>`
      : '<p class="hint">Route is longer than one analysis area (5 km); analyse its parts in the City roads analyser.</p>';
    else {
      const s = d.network;
      if (d.single_points_of_failure.length) more += `<div class="notice warn">${icon('alert')}<span><b>Single point of failure:</b> ${d.single_points_of_failure.map((x) => esc(x.name)).join(', ')}.</span></div>`;
      more += `<dl class="kv"><dt>Critical roads</dt><dd>${d.critical_roads.length ? d.critical_roads.map((c) => `<b>${esc(c.name)}</b>${c.mean_detour_pct != null ? ` (+${Math.round(c.mean_detour_pct)}% if closed)` : ''}`).join(', ') : 'none of the busiest links'}</dd>
        <dt>Robustness</dt><dd>${s.robustness_pct}% of trips survive the worst closure</dd></dl>`;
      const im = d.imagery;
      if (im) {
        const yb = im.dates.before.slice(0, 4), ya = im.dates.after.slice(0, 4);
        more += `<div class="vis-meter"><span>Road seen by U-Net, ${ya}</span><b>${im.visible_after_pct ?? '—'}%</b><div class="bar" style="grid-column:1/-1"><i style="width:${im.visible_after_pct || 0}%"></i></div>
          <span>${yb}</span><b>${im.visible_before_pct ?? '—'}%</b><div class="bar" style="grid-column:1/-1"><i style="width:${im.visible_before_pct || 0}%;opacity:.55"></i></div></div>`;
        if (im.changed_segments.length) more += `<p class="hint">${im.changed_segments.length} stretch${im.changed_segments.length > 1 ? 'es' : ''} changed between ${yb} and ${ya}, e.g. ${im.changed_segments.slice(0, 2).map((c) => esc(c.name || 'unnamed road')).join(', ')}. Model observation, not a closure.</p>`;
      }
      more += `<a class="hint" href="#roads" data-ra-open>Open full area analysis ↗</a>`;
    }
    el.innerHTML = `<div class="sec-head"><h3>Route analysis</h3></div>${routeCard()}<div class="rc-more"><h4>Road network & imagery</h4>${more}</div>`;
  }
  async function analyseRouteArea() {
    const s = ra.data?.suggest; if (!s) return;
    ra.job = { steps: [] }; renderRouteAnalysis();
    try {
      await data.areas.run({ lat: s.lat, lon: s.lon, radius_m: s.radius_m, name: (src.point?.label || '').split(',')[0] + ' → ' + (dst.point?.label || '').split(',')[0] },
        (job) => { ra.job = job; renderRouteAnalysis(); });
      ra.job = null;
      if (plan.routes) loadRouteAnalysis(plan.routes.lower_risk, true);
    } catch (error) { ra.job = null; ra.error = error.message; renderRouteAnalysis(); }
  }

  /* live traffic: a map layer you switch on and off, separate from the panels; works while navigating too */
  const trafficBtn = $('#traffic-toggle');
  let trafficOn = store.get('liveTraffic', false), trafficTimer = 0;
  function syncTraffic() {
    const ok = !!SN.tomtomConnected, on = ok && trafficOn;
    trafficBtn.disabled = !ok;
    trafficBtn.setAttribute('aria-pressed', String(on));
    trafficBtn.title = !ok ? 'Connect a TomTom key in Settings to see live traffic'
      : on ? 'Hide live traffic' : 'Show live traffic (TomTom) on the map';
    [planMap, afterMap].forEach((m) => m.setTraffic(on));
    clearInterval(trafficTimer);
    if (on) trafficTimer = setInterval(() => { if (!document.hidden) [planMap, afterMap].forEach((m) => m.refreshTraffic()); }, 120000);
  }
  trafficBtn.addEventListener('click', () => { trafficOn = !trafficOn; store.set('liveTraffic', trafficOn); syncTraffic(); });
  SN.syncTraffic = syncTraffic;

  function drawPlan() {
    const res = plan.routes, change = journey.active ? null : routeChange(res);
    const split = !!change;
    $('#plan-compare').classList.toggle('is-split', split);
    const common = {
      start: src.point ? { ...src.point } : null, end: dst.point ? { ...dst.point } : null,
      reports: visibleReports(), currentLocation: plan.currentLocation,
    };
    const incidents = (res?.traffic?.incidents || []).map((i) => {
      const g = i.geometry, coords = g.type === 'Point' ? [g.coordinates] : g.coordinates;
      return { label: i.label, closure: i.categories?.includes(8), categories: i.categories, path: SN.geo.fromLonLat(coords), id: i.id };
    });
    const liveOnly = liveIncidents().filter((i) => !incidents.some((x) => x.id === i.id)).map((i) => ({ label: i.label, closure: i.categories?.includes(8), categories: i.categories, path: i.path, id: i.id }));
    const nearRoute = (i) => res && i.path.some((p) => nearPath(res.lower_risk.path, { lat: p[0], lon: p[1] }, 60));
    if (split) {
      planMap.scene = { ...common, route: { path: change.before }, closures: change.blocked, incidents: incidents.filter((i) => res.shortest.traffic_incident_ids?.includes(i.id)),
        legend: [['route', 'Original route'], ['closed', 'Blocked'], ['report', 'Report']], popup: plan.inspect?.popup, highlight: plan.inspect?.path };
      afterMap.scene = { ...common, route: { path: change.after, kind: 'new' }, ghost: { path: change.before }, closures: change.blocked.map((b) => ({ ...b, marker: false })),
        incidents: incidents.filter((i) => res.lower_risk.traffic_incident_ids?.includes(i.id)), legend: [['new', 'New route'], ['closed', 'Avoided']],
        detourReturn: res.lower_risk.detour?.return_geometry };
      requestAnimationFrame(() => { planMap._resize(); afterMap._resize(); });
    } else {
      planMap.scene = { ...common, route: res ? { path: res.lower_risk.path, kind: journey.active ? 'new' : undefined } : null,
        incidents: res ? [...incidents.filter((i) => res.lower_risk.traffic_incident_ids?.includes(i.id)), ...liveOnly.filter(nearRoute)] : liveOnly,
        legend: res ? [[journey.active ? 'new' : 'route', journey.active ? 'Your route' : 'Route'], ...(common.reports.length ? [['report', 'Report']] : [])] : [],
        popup: plan.inspect?.popup, highlight: plan.inspect?.path, detourReturn: res?.lower_risk.detour?.return_geometry };
      requestAnimationFrame(() => planMap._resize());
    }
    planMap.draw(); afterMap.draw();
  }

  /* map modes: inspect a road / drop a report pin */
  function setPlanMode(mode) {
    planMode = planMode === mode ? null : mode;
    $('#tool-inspect').setAttribute('aria-pressed', String(planMode === 'inspect'));
    $('#tool-report').setAttribute('aria-pressed', String(planMode === 'report'));
    planMap.host.classList.toggle('is-inspecting', !!planMode);
    $('#plan-banner').hidden = !planMode;
    $('#plan-banner-text').textContent = planMode === 'inspect' ? 'Click any road to see its name, address and graph details.' : planMode === 'report' ? 'Click where the problem is.' : '';
  }
  $('#tool-inspect').addEventListener('click', () => setPlanMode('inspect'));
  $('#tool-report').addEventListener('click', () => setPlanMode('report'));
  $('#plan-banner-cancel').addEventListener('click', () => setPlanMode(null));
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && planMode) setPlanMode(null); });

  function planPick(lat, lon) {
    if (planMode === 'inspect') { setPlanMode(null); return inspectRoad(planMap, lat, lon, plan, drawPlan, `<button class="btn sm ghost" type="button" data-pop="test">${icon('network')}Analyse area here</button>`); }
    if (planMode === 'report') { setPlanMode(null); return startReportAt({ lat, lon }); }
    if (plan.inspect) { plan.inspect = null; drawPlan(); return; }
    const target = activeEnd === 'start' || !src.point ? src : dst;
    target.set({ lat, lon });
    setActive(target === src ? 'end' : 'end');
  }

  /** Road inspector, shared with the network view: graph edge + street address in a popup. */
  async function inspectRoad(map, lat, lon, holder, redraw, extraActions) {
    const loading = { lat, lon, html: '<div class="skel"><i></i><i></i></div>' };
    holder.inspect = { popup: loading, path: null };
    redraw();
    const [road, address] = await Promise.all([
      data.getNearestRoad(lat, lon).catch(() => null),
      data.reverse(lat, lon),
    ]);
    if (holder.inspect?.popup !== loading) return;
    const onGraph = road && road.distance_from_click_m <= 40;
    const path = onGraph ? SN.geo.fromLonLat(road.geometry) : null;
    const name = onGraph ? road.road_name : (address?.road || 'Unnamed road');
    const addr = data.formatAddress(address, onGraph ? road.road_name : null);
    const mid = path ? SN.geo.pathMid(path) : [lat, lon];
    holder.inspect = {
      path, road: onGraph ? road : null,
      popup: {
        lat: mid[0], lon: mid[1],
        html: `<h4>${esc(name)}</h4><p class="addr">${esc(addr || 'Address unavailable')}</p>` +
          (onGraph ? `<dl class="kv"><dt>Direction</dt><dd>${esc(road.direction)}${road.reverse_edges?.length ? ' · two-way' : ' · one-way'}</dd>
            <dt>Segment</dt><dd>${fmtDist(road.length_m)}${road.highway ? ' · ' + esc(String(road.highway).replace('_', ' ')) + ' road' : ''}</dd>
            <dt>Graph ID</dt><dd class="mono" style="font-size:11px">${esc(road.segment_id)}</dd></dl>`
            : '<p class="hint" style="margin-top:8px">Outside the built-in Koramangala graph. Use <b>Analyse area here</b> to build the road network for this place.</p>') +
          `<div class="pop-actions"><button class="btn sm" type="button" data-pop="report">${icon('alert')}Report issue here</button>${extraActions || ''}</div>`,
        onMount: (pop) => {
          pop.querySelector('[data-pop="report"]').addEventListener('click', () => { holder.inspect = null; redraw(); startReportAt({ lat, lon }); });
          const test = pop.querySelector('[data-pop="test"]');
          if (test) test.addEventListener('click', () => { holder.inspect = null; redraw(); SN.analyser.run({ lat, lon, radius_m: 1000, name: name !== 'Unnamed road' ? name : null }); });
        },
      },
    };
    redraw();
  }
  SN.inspectRoad = inspectRoad;

  $('#tool-locate').addEventListener('click', async () => {
    try { const p = await freshLocation(); plan.currentLocation = p; planMap.centerOn(p.lat, p.lon, 17); drawPlan(); }
    catch (error) { showError(planErr, error.message); }
  });
  $('#use-location').addEventListener('click', async () => {
    const b = $('#use-location'); b.disabled = true;
    try { const p = await freshLocation(); plan.currentLocation = p; src.set(p); setActive('end'); dst.input.focus(); }
    catch (error) { showError(planErr, error.message); }
    finally { b.disabled = false; }
  });

  async function rerouteAll() {
    if (!src.point || !dst.point) return showError(planErr, 'Choose a start and destination first.');
    const b = $('#tool-reroute'); b.disabled = true;
    try {
      await data.refreshHazards();
      const active = data.getHazards().filter((h) => h.status !== 'resolved');
      active.forEach((h) => avoidIds.add(h.id));
      const previous = plan.routes?.lower_risk.path;
      const hit = previous && active.some((h) => nearPath(previous, h));
      if (journey.active) { const p = await freshLocation(); plan.currentLocation = p; src.set(p); }
      await findRoutes({ force: true, previousPath: hit ? previous : null });
      if (!hit) toast('Your route does not cross any open report.');
    } catch (error) { showError(planErr, error.message); }
    finally { b.disabled = false; }
  }
  $('#tool-reroute').addEventListener('click', rerouteAll);

  /* turn-by-turn: during a journey, show only the next manoeuvre and the distance to it */
  function alongIndex(path, p) {
    let best = 0, bd = Infinity;
    path.forEach((q, i) => { const d = (q[0] - p[0]) ** 2 + ((q[1] - p[1]) * Math.cos(p[0] * Math.PI / 180)) ** 2; if (d < bd) { bd = d; best = i; } });
    return best;
  }
  function nextStep(pos) {
    const r = plan.routes?.lower_risk; if (!r || !pos) return null;
    if (!r._cum) {
      r._cum = [0];
      for (let i = 1; i < r.path.length; i++) r._cum.push(r._cum[i - 1] + SN.geo.metres(r.path[i - 1], r.path[i]));
      r._steps = (r.steps || []).filter((s) => s.maneuver?.location && s.maneuver.type !== 'depart')
        .map((s) => ({ s, along: r._cum[alongIndex(r.path, [s.maneuver.location[1], s.maneuver.location[0]])] }));
    }
    const here = r._cum[alongIndex(r.path, [pos.lat, pos.lon])];
    const n = r._steps.find((x) => x.along > here + 8) || r._steps.at(-1);
    return n && { step: n.s, dist: Math.max(0, n.along - here), left: r._cum.at(-1) - here };
  }
  function renderNav() {
    const el = $('#plan-nav');
    const n = journey.active && plan.routes ? nextStep(plan.currentLocation || src.point) : null;
    el.hidden = !n;
    if (!n) return;
    const arrive = n.step.maneuver.type === 'arrive';
    el.innerHTML = `<span class="nav-ic">${icon(arrive ? 'pin' : stepIcon(n.step))}</span><div><b>${n.dist > 15 ? 'In ' + fmtDist(n.dist) + ', ' : ''}${esc(stepText(n.step).replace(/^./, (c) => n.dist > 15 ? c.toLowerCase() : c))}</b><small>${fmtDist(n.left)} · ${fmtDur(routeSecs(plan.routes.lower_risk) * n.left / Math.max(1, plan.routes.lower_risk.distance_m))} to go</small></div>`;
  }

  /* journey mode: follow GPS and refresh the route as you move */
  function stopJourney() {
    journey.active = false;
    if (journey.watch !== null) navigator.geolocation.clearWatch(journey.watch);
    journey.watch = null;
    $('#journey-toggle span').textContent = 'Start journey';
    SN.sharing && SN.sharing.journeyStopped();
    if (plan.routes) renderPlan();
  }
  let pickedMode = plan.mode;
  function openModePicker() {
    if (!dst.point) return showError(planErr, 'Choose a destination first.');
    if (!navigator.geolocation) return showError(planErr, 'Location is not available in this browser.');
    pickedMode = plan.mode;
    const dist = plan.routes?.lower_risk.distance_m;
    $('#modes').innerHTML = Object.entries(MODES).map(([k, [ic, label, , kmh]]) =>
      `<button type="button" class="mode${k === pickedMode ? ' is-on' : ''}" role="radio" aria-checked="${k === pickedMode}" data-mode="${k}">${icon(ic, 'i')}<b>${label}</b><small>${dist ? '~' + fmtDur(dist / (kmh / 3.6)) : ''}</small></button>`).join('');
    $('#mode-pick').hidden = false;
    $('#modes [data-mode="' + pickedMode + '"]').focus();
  }
  $('#modes').addEventListener('click', (e) => {
    const b = e.target.closest('[data-mode]'); if (!b) return;
    pickedMode = b.dataset.mode;
    $$('#modes .mode').forEach((x) => { x.classList.toggle('is-on', x === b); x.setAttribute('aria-checked', String(x === b)); });
  });
  $('#mode-cancel').addEventListener('click', () => { $('#mode-pick').hidden = true; });
  $('#nav-start').addEventListener('click', () => {
    $('#mode-pick').hidden = true;
    const changed = pickedMode !== plan.mode;
    plan.mode = pickedMode; store.set('mode', pickedMode);
    startJourney(changed);
  });
  $('#journey-toggle').addEventListener('click', () => { if (journey.active) stopJourney(); else openModePicker(); });
  function startJourney(replan) {
    journey.active = true; journey.last = null; journey.lastAt = 0;
    $('#journey-toggle span').textContent = 'Stop navigation';
    SN.sharing && SN.sharing.journeyStarted();
    if (replan || !plan.routes) findRoutes(); else { renderPlan(); fitRoute(false); }
    journey.watch = navigator.geolocation.watchPosition((pos) => {
      if (!journey.active) return;
      const p = { lat: pos.coords.latitude, lon: pos.coords.longitude };
      plan.currentLocation = p;
      const moved = journey.last ? SN.geo.metres([journey.last.lat, journey.last.lon], [p.lat, p.lon]) : Infinity;
      if (Number.isFinite(pos.coords.heading)) journey.heading = pos.coords.heading;
      if (moved >= 50 || Date.now() - journey.lastAt >= 60000) { journey.last = p; journey.lastAt = Date.now(); src.set(p); }
      else drawPlan();
      renderNav(); renderJourney();
      SN.sharing && SN.sharing.moved(p);
    }, (err) => { showError(planErr, err.code === 1 ? 'Location permission was denied.' : 'Waiting for a GPS fix…'); if (err.code === 1) stopJourney(); },
    { enableHighAccuracy: true, maximumAge: 5000, timeout: 20000 });
  }
  /* during navigation: time to arrive and the directions, next step highlighted */
  function renderJourney() {
    const el = $('#plan-journey'); if (!el || !plan.routes) return;
    const r = plan.routes.lower_risk, md = MODES[r.mode || plan.mode];
    const n = nextStep(plan.currentLocation || src.point);
    const left = n ? n.left : r.distance_m;
    const secs = routeSecs(r) * (left / Math.max(1, r.distance_m));
    const eta = new Date(Date.now() + secs * 1000).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' });
    const steps = (r.steps || []).filter((st) => st.distance > 0 || st.maneuver?.type === 'arrive');
    const cur = n ? steps.indexOf(n.step) : 0;
    SN.journeyInfo = { eta, dest: (dst.point?.label || '').split(',').slice(0, 2).join(','), mode: md[1] };
    el.innerHTML = `<div id="share-prompt"></div><div class="eta"><span class="eta-ic">${icon(md[0], 'i')}</span><div><small>Arrive by</small><b>${eta}</b></div><div><small>Time left</small><b>${fmtDur(secs)}</b></div><div><small>Distance</small><b>${fmtDist(left)}</b></div></div>
      <div class="sec-head"><h3>Directions</h3><span class="meta">${md[1]} · ${steps.length} steps</span></div>
      <ol class="steps nav-steps">${steps.map((st, i) => `<li class="${i < cur ? 'done' : i === cur ? 'now' : ''}">${icon(st.maneuver?.type === 'arrive' ? 'pin' : stepIcon(st))}<span>${esc(stepText(st))}</span><small>${st.distance ? fmtDist(st.distance) : ''}</small></li>`).join('')}</ol>`;
    el.querySelector('li.now')?.scrollIntoView({ block: 'nearest' });
    SN.sharing && SN.sharing.renderPrompt();
  }
  addEventListener('pagehide', stopJourney);

  setInterval(() => {
    if (!document.hidden && current === 'plan' && plan.routes && !plan.loading) findRoutes({ background: true });
  }, 60000);

  /* ================= Incident reports ================= */
  const latEl = $('#h-lat'), lonEl = $('#h-lon'), descEl = $('#h-desc'), hErr = $('#h-error'), hBtn = $('#h-submit');
  const report = { pin: null, popup: null };
  const reportMap = new SN.Map($('#report-map'), {
    label: 'Report location. Click to place the pin.', fitReports: true,
    onPick: (lat, lon) => { if (report.popup) { report.popup = null; drawReportMap(); return; } setReportPin({ lat, lon }, true); },
    onReport: (h) => openReportPopup(reportMap, h), onPopupClose: () => { report.popup = null; },
  });
  reportMap.host.classList.add('is-pick');
  maps.push(reportMap);
  bindBasemap('report', [reportMap]);

  function setReportPin(p, drop) {
    report.pin = { lat: p.lat, lon: p.lon, _drop: drop };
    latEl.value = p.lat.toFixed(6); lonEl.value = p.lon.toFixed(6);
    $('#h-coords').textContent = fmtPoint(p);
    $('#h-address').textContent = 'Looking up the address…';
    const pin = report.pin;
    data.reverse(p.lat, p.lon).then((a) => { if (report.pin === pin) $('#h-address').textContent = data.formatAddress(a) || 'Address not found · coordinates will be used'; });
    drawReportMap();
    setTimeout(() => { if (report.pin) delete report.pin._drop; }, 600);
  }
  function drawReportMap() {
    const route = plan.routes?.lower_risk.path;
    reportMap.scene = {
      reports: settings.showReports ? data.getHazards() : [], pin: report.pin, route: route ? { path: route } : null,
      start: src.point ? { ...src.point } : null, end: dst.point ? { ...dst.point } : null,
      popup: report.popup, legend: [['report', 'Reports'], ...(route ? [['route', 'Your planned route']] : []), ...(src.point || dst.point ? [['start', 'Start'], ['end', 'Destination']] : [])],
    };
    reportMap.draw();
  }
  [latEl, lonEl].forEach((el) => el.addEventListener('change', () => {
    const p = parsePoint(latEl.value + ',' + lonEl.value);
    if (p) { setReportPin(p, false); reportMap.centerOn(p.lat, p.lon, 17); }
  }));
  $('#h-here').addEventListener('click', async () => {
    try { const p = await freshLocation(); setReportPin(p, true); reportMap.centerOn(p.lat, p.lon, 17); }
    catch (error) { showError(hErr, error.message); }
  });
  descEl.addEventListener('input', () => { $('#h-count').textContent = `${descEl.value.length} / 200`; });

  function startReportAt(p) {
    showView('report');
    setReportTab('new');
    setReportPin(p, true);
    requestAnimationFrame(() => reportMap.centerOn(p.lat, p.lon, 17));
  }
  SN.startReportAt = startReportAt;

  $('#rpanel-new').addEventListener('submit', async (e) => {
    e.preventDefault();
    const type = $('input[name="htype"]:checked');
    if (!type) return showError(hErr, 'Choose what is happening.');
    if (!report.pin) return showError(hErr, 'Click the map to mark where it is.');
    showError(hErr, '');
    hBtn.classList.add('is-busy'); hBtn.disabled = true;
    const r = await data.submitHazard(report.pin.lat, report.pin.lon, type.value, descEl.value.trim());
    hBtn.classList.remove('is-busy'); hBtn.disabled = false;
    if (!r.ok) return showError(hErr, r.message);
    avoidIds.add(r.hazard.id);
    descEl.value = ''; $('#h-count').textContent = '0 / 200'; type.checked = false;
    report.pin = null; $('#h-address').textContent = 'Click the map to set the location'; $('#h-coords').textContent = '';
    toast('Report submitted. It shows as unverified until reviewed.');
    renderReports(); drawReportMap();
    setReportTab('list');
    if (src.point && dst.point) findRoutes({ force: true, previousPath: plan.routes?.lower_risk.path });
  });

  function setReportTab(which) {
    const isNew = which === 'new';
    $('#rtab-new').setAttribute('aria-selected', String(isNew));
    $('#rtab-list').setAttribute('aria-selected', String(!isNew));
    $('#rpanel-new').hidden = !isNew; $('#rpanel-list').hidden = isNew;
  }
  $('#rtab-new').addEventListener('click', () => setReportTab('new'));
  $('#rtab-list').addEventListener('click', () => setReportTab('list'));

  const TYPE_ICON = { accident: 'crash', disaster: 'water', construction: 'cone', other_issue: 'dots' };
  const STATUS = { new: ['Unverified', 'warn'], confirmed: ['Confirmed', 'bad'], resolved: ['Resolved', 'ok'] };
  function reportRow(h, actions = true) {
    const [label, cls] = STATUS[h.status] || STATUS.new;
    return `<li class="row clickable" data-report="${h.id}">
      <span class="type-ic ${h.hazard_type}">${icon(TYPE_ICON[h.hazard_type] || 'dots')}</span>
      <div><div class="row-title">${esc(data.HAZARD_TITLES[h.hazard_type] || h.label)}</div>
        <div class="row-sub" data-addr="${h.id}">${esc(h.address || fmtPoint(h))}</div>
        ${h.description ? `<div class="row-meta">“${esc(h.description)}”</div>` : ''}
        <div class="row-meta">${esc(timeAgo(h.reported_at))}</div>
        ${actions && h.status !== 'resolved' ? `<div class="row-actions">${h.status !== 'confirmed' ? `<button class="btn sm" type="button" data-review="${h.id}" data-status="confirmed">${icon('check')}Confirm</button>` : ''}<button class="btn sm ghost" type="button" data-review="${h.id}" data-status="resolved">Mark resolved</button></div>` : ''}
      </div><span class="pill ${cls}">${label}</span></li>`;
  }
  function lookupAddresses(list) {
    list.filter((h) => !h.address).forEach((h) => {
      data.reverse(h.lat, h.lon).then((a) => {
        const text = data.formatAddress(a);
        if (!text) return;
        data.getHazards().filter((x) => x.id === h.id).forEach((x) => { x.address = text; });
        $$(`[data-addr="${h.id}"]`).forEach((n) => { n.textContent = text; });
      });
    });
  }
  function renderReports() {
    const list = data.getHazards().slice().sort((a, b) => (Date.parse(b.reported_at) || 0) - (Date.parse(a.reported_at) || 0));
    const open = list.filter((h) => h.status !== 'resolved').length;
    $('#rep-count').textContent = list.length ? ' ' + list.length : '';
    $('#nav-report-count').textContent = open || '';
    $('#reports').innerHTML = list.length ? list.map((h) => reportRow(h)).join('')
      : '<li class="empty"><b>No reports yet</b>When someone reports a closure, flooding or accident it shows up here.</li>';
    lookupAddresses(list);
  }
  $('#reports').addEventListener('click', async (e) => {
    const b = e.target.closest('[data-review]');
    if (b) {
      b.disabled = true;
      try { await data.setHazardStatus(+b.dataset.review, b.dataset.status); toast(b.dataset.status === 'confirmed' ? 'Report confirmed. Routes now avoid it.' : 'Report marked resolved.'); refreshAll(); if (src.point && dst.point) findRoutes(); }
      catch (error) { toast(error.message, 'bad'); b.disabled = false; }
      return;
    }
    const row = e.target.closest('[data-report]');
    if (row) { const h = data.getHazards().find((x) => x.id === +row.dataset.report); if (h) { reportMap.centerOn(h.lat, h.lon, 17); openReportPopup(reportMap, h); } }
  });
  function openReportPopup(map, h) {
    const [label, cls] = STATUS[h.status] || STATUS.new;
    const popup = { lat: h.lat, lon: h.lon, offset: 8, html: `<h4>${esc(data.HAZARD_TITLES[h.hazard_type] || h.label)}</h4><p class="addr">${esc(h.address || fmtPoint(h))}</p>
      <dl class="kv"><dt>Status</dt><dd><span class="pill ${cls}">${label}</span></dd><dt>Reported</dt><dd>${esc(timeAgo(h.reported_at))}</dd>${h.description ? `<dt>Details</dt><dd>${esc(h.description)}</dd>` : ''}</dl>` };
    if (map === reportMap) { report.popup = popup; drawReportMap(); }
    else if (map === planMap) { plan.inspect = { popup, path: null }; drawPlan(); }
    else { map.scene.popup = popup; map.draw(); }
  }
  function refreshAll() {
    renderReports(); drawReportMap(); renderPlan();
    if (plan.routes && !plan.loading) findRoutes({ background: true, replan: true });  // a new or changed report may block the route
    refreshLive();
  }
  SN.onKeyChanged = () => { live.data = null; if (plan.routes) findRoutes({ background: true, replan: true }); else refreshLive(); };
  SN.refreshReports = refreshAll;

  /* ================= settings view ================= */
  const themeCtl = segCtl($('#set-theme'), settings.theme, (v) => setTheme(v));
  segCtl($('#set-basemap'), settings.basemap, (v) => {
    settings.basemap = v; store.set('basemap', v);
    Object.values(basemapCtls).forEach((c) => c.set(v));
    maps.forEach((m) => { if (!m.fixedBasemap) m.setBasemap(v); });
  });
  $('#set-reports').checked = settings.showReports;
  $('#set-reports').addEventListener('change', (e) => { settings.showReports = e.target.checked; store.set('showReports', settings.showReports); refreshAll(); });
  $('#set-offline').addEventListener('change', (e) => { settings.offline = e.target.checked; maps.forEach((m) => m._tiles()); });
  function setTheme(t) {
    settings.theme = t;
    document.documentElement.dataset.theme = t;
    store.set('theme', t);
    SN.refreshColors();
    maps.forEach((m) => m.themeChanged());
    themeCtl.set(t);
  }

  /* ================= profile ================= */
  const auth = data.auth;
  let profile = auth.current(), authMode = 'in';
  const initials = (n) => (n || '').replace(/[^\p{L}\s]/gu, ' ').trim().split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase() || '?';
  segCtl($('#auth-mode'), 'in', (v) => {
    authMode = v;
    const up = v === 'up';
    $('#auth-name-fld').hidden = !up; $('#auth-pass-hint').hidden = !up; $('#auth-up-extra').hidden = !up;
    $('#auth-title').textContent = up ? 'Create an account' : 'Sign in';
    $('#auth-submit-txt').textContent = up ? 'Create account' : 'Sign in';
    $('#auth-pass').setAttribute('autocomplete', up ? 'new-password' : 'current-password');
    showError($('#auth-error'), '');
  });
  $('#auth-peek').addEventListener('click', (e) => {
    const i = $('#auth-pass'), show = i.type === 'password';
    i.type = show ? 'text' : 'password';
    e.currentTarget.setAttribute('aria-pressed', String(show));
    e.currentTarget.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
  });
  $('#auth-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn = $('#auth-submit');
    btn.classList.add('is-busy'); btn.disabled = true;
    const r = authMode === 'up'
      ? await auth.signUp($('#auth-name').value, $('#auth-email').value, $('#auth-pass').value, { phone: $('#auth-phone').value, gender: $('#auth-gender').value, dob: $('#auth-dob').value })
      : await auth.signIn($('#auth-email').value, $('#auth-pass').value);
    btn.classList.remove('is-busy'); btn.disabled = false;
    if (!r.ok) return showError($('#auth-error'), r.message);
    $('#auth-pass').value = '';
    profile = r.profile; renderProfile();
    toast(authMode === 'up' ? `Account created. Welcome, ${r.profile.name}.` : `Signed in as ${r.profile.name}.`);
  });
  $('#p-signout').addEventListener('click', async () => {
    const r = await auth.signOut();
    if (!r.ok) return toast(r.message, 'bad');
    profile = null; renderProfile(); toast('Signed out.');
  });
  const FIELDS = [
    { k: 'name', label: 'Name', type: 'text', ac: 'name', req: true },
    { k: 'phone', label: 'Phone', type: 'tel', ac: 'tel', req: true },
    { k: 'email', label: 'Email', type: 'email', ac: 'email', req: true },
    { k: 'gender', label: 'Gender', type: 'select' },
    { k: 'dob', label: 'Date of birth', type: 'date', ac: 'bday' },
    { k: 'memberSince', label: 'Member since', readonly: true },
  ];
  const fmtDob = (v) => { const [y, m, d] = v.split('-').map(Number); return new Date(y, m - 1, d).toLocaleDateString('en-IN', { day: 'numeric', month: 'long', year: 'numeric' }); };
  const fmtMonth = (v) => { const [y, m] = v.split('-').map(Number); return new Date(y, m - 1, 1).toLocaleDateString('en-IN', { month: 'long', year: 'numeric' }); };
  function detailValue(f) {
    const v = profile[f.k] || '';
    if (!v) return f.req ? { text: 'Add', req: true } : { text: 'Not set', muted: true };
    if (f.k === 'dob') return { text: fmtDob(v) };
    if (f.k === 'memberSince') return { text: fmtMonth(v) };
    return { text: v };
  }
  function renderProfile() {
    const p = profile;
    $('#auth-out').hidden = !!p; $('#auth-in').hidden = !p;
    $('#nav-profile-label').textContent = p ? p.name : 'Sign in';
    $('#nav-avatar').innerHTML = p ? esc(initials(p.name)) : icon('user');
    renderSosContacts();
    if (!p) return;
    $('#p-avatar').textContent = initials(p.name);
    $('#p-name').textContent = p.name;
    $('#p-email').textContent = p.email;
    $('#p-details').innerHTML = FIELDS.map((f) => {
      const val = detailValue(f);
      const inner = `<b>${f.label}</b><span class="d-val${val.req ? ' req' : ''}${val.muted ? ' muted' : ''}">${esc(val.text)}</span>`;
      return f.readonly ? `<li class="drow"><div class="d-btn static">${inner}<span></span></div></li>`
        : `<li class="drow" data-k="${f.k}"><button type="button" class="d-btn" aria-expanded="false">${inner}<span class="link-btn">Edit</span></button></li>`;
    }).join('');
    renderContacts();
  }
  $('#p-details').addEventListener('click', (e) => {
    const btn = e.target.closest('button.d-btn'); if (!btn) return;
    const li = btn.closest('.drow');
    const open = li.querySelector('.d-edit');
    $$('.d-edit', $('#p-details')).forEach((f) => f.remove());
    if (open) return;
    const f = FIELDS.find((x) => x.k === li.dataset.k), cur = profile[f.k] || '';
    const form = document.createElement('form');
    form.className = 'd-edit'; form.noValidate = true;
    form.innerHTML = (f.type === 'select'
      ? `<select class="input" name="v" aria-label="${f.label}">${['', ...auth.GENDERS].map((g) => `<option value="${esc(g)}"${g === cur ? ' selected' : ''}>${g || 'Select'}</option>`).join('')}</select>`
      : `<input class="input" name="v" aria-label="${f.label}" type="${f.type}" autocomplete="${f.ac || 'off'}" value="${esc(cur)}">`) +
      '<p class="form-error" hidden></p><div class="d-actions"><button class="btn sm ghost" type="button" data-cancel>Cancel</button><button class="btn sm primary" type="submit"><span class="spinner"></span>Save</button></div>';
    li.appendChild(form);
    const inp = form.querySelector('[name="v"]'); inp.focus();
    form.querySelector('[data-cancel]').addEventListener('click', () => form.remove());
    form.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const r = await auth.update({ [f.k]: inp.value });
      if (!r.ok) return showError(form.querySelector('.form-error'), r.message);
      profile = r.profile; renderProfile(); toast(`${f.label} saved.`);
    });
  });
  function renderContacts() {
    const list = profile.contacts || [];
    $('#c-count').textContent = list.length ? list.length + (list.length === 1 ? ' contact' : ' contacts') : '';
    $('#c-list').innerHTML = list.length ? list.map((c, i) => `<li class="contact"><span class="c-ava">${esc(initials(c.name))}</span>
        <div class="c-main"><b>${esc(c.name)}</b><span>${esc(c.phone || 'No number')}</span></div>
        ${c.phone ? `<a class="icon-btn" href="tel:${esc(c.phone.replace(/[^\d+]/g, ''))}" aria-label="Call ${esc(c.name)}">${icon('phone')}</a>` : '<span></span>'}
        <label class="c-share" title="Offer my live location to ${esc(c.name)} during navigation"><input type="checkbox" data-share="${i}" ${c.share !== false ? 'checked' : ''} ${c.phone ? '' : 'disabled'}> Share</label>
        <button type="button" class="icon-btn" data-del="${i}" aria-label="Remove ${esc(c.name)}">${icon('x')}</button></li>`).join('')
      : '<li class="hint" style="padding:12px 0">No contacts yet.</li>';
  }
  SN.getProfile = () => profile;
  function renderSosContacts() {
    SN.sharing && SN.sharing.profileChanged(profile);
    const list = (profile?.contacts || []).filter((c) => c.phone);
    $('#sos-contacts').innerHTML = list.length ? '<div class="sos-group">Your contacts</div>' + list.map((c) =>
      `<a class="sos-item" role="menuitem" href="tel:${esc(c.phone.replace(/[^\d+]/g, ''))}"><span><b>${esc(c.name)}</b><small>${esc(c.phone)}</small></span>${icon('phone')}</a>`).join('') : '';
  }
  $('#c-list').addEventListener('change', async (e) => {
    const box = e.target.closest('[data-share]'); if (!box) return;
    const i = +box.dataset.share;
    const r = await auth.update({ contacts: profile.contacts.map((c, j) => j === i ? { ...c, share: box.checked } : c) });
    if (!r.ok) { box.checked = !box.checked; return toast(r.message, 'bad'); }
    profile = r.profile; renderProfile();
  });
  $('#c-list').addEventListener('click', async (e) => {
    const b = e.target.closest('[data-del]'); if (!b) return;
    b.disabled = true;
    const r = await auth.update({ contacts: profile.contacts.filter((_, i) => i !== +b.dataset.del) });
    if (!r.ok) { b.disabled = false; return toast(r.message, 'bad'); }
    profile = r.profile; renderProfile();
  });
  $('#c-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const n = $('#c-name').value.trim(), ph = $('#c-phone').value.trim(), err = $('#c-error');
    if (!n) return showError(err, 'Add a name.');
    if (ph && !/^\+?[\d\s()-]{6,}$/.test(ph)) return showError(err, 'That phone number does not look right.');
    showError(err, '');
    const r = await auth.update({ contacts: (profile.contacts || []).concat({ name: n, phone: ph }) });
    if (!r.ok) return showError(err, r.message);
    profile = r.profile; $('#c-name').value = ''; $('#c-phone').value = '';
    renderProfile(); toast(`${n} added to your guardians.`);
  });

  /* ================= boot ================= */
  onShow.plan = () => requestAnimationFrame(() => { planMap._resize(); afterMap._resize(); refreshLive(); });
  onShow.report = () => {
    data.refreshHazards().then(() => { renderReports(); drawReportMap(); }).catch((error) => showError(hErr, error.message));
    requestAnimationFrame(() => { reportMap._resize(); if (!report.pin) reportMap.fit(false); });
  };
  onShow.profile = () => renderProfile();
  setActive('start');
  renderPlan(); renderReports(); renderProfile();
  auth.restore().then((p) => { profile = p; renderProfile(); });
  data.refreshHazards().then(() => refreshAll()).catch((error) => toast(error.message, 'bad'));
  // Show the user's position on the planner if they already granted permission; never prompt on load.
  if (navigator.permissions?.query) navigator.permissions.query({ name: 'geolocation' }).then((s) => {
    if (s.state === 'granted') freshLocation().then((p) => { plan.currentLocation = p; drawPlan(); }).catch(() => {});
  }).catch(() => {});
  SN.app = { showView, startReportAt, maps };
  document.addEventListener('DOMContentLoaded', () => showView(location.hash.slice(1) || 'plan'));
})();
