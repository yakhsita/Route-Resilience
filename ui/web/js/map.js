/* Route Resilience map engine: slippy tile map with an SVG overlay.
   All overlay paths are [lat, lon]. Backend GeoJSON ([lon, lat]) goes through SN.geo.fromLonLat. */
(function () {
  'use strict';
  const SN = (window.SN = window.SN || {});
  const NS = 'http://www.w3.org/2000/svg';
  const ZMIN = 3, ZMAX = 19, TS = 256;

  const BASEMAPS = {
    streets: { max: 17, url: (z, x, y) => `https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/${z}/${y}/${x}`,
      attr: 'Esri, HERE, Garmin, © OpenStreetMap contributors' },
    light: { max: 16, url: (z, x, y, dark) => `https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_${dark ? 'Dark' : 'Light'}_Gray_Base/MapServer/tile/${z}/${y}/${x}`,
      attr: 'Esri, HERE, Garmin, © OpenStreetMap contributors' },
    satellite: { max: 18, url: (z, x, y) => `https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/${z}/${y}/${x}`,
      attr: 'Imagery © Esri, Maxar, Earthstar Geographics' },
  };
  const waybackURL = (release) => (z, x, y) =>
    `https://wayback.maptiles.arcgis.com/arcgis/rest/services/World_Imagery/WMTS/1.0.0/default028mm/MapServer/tile/${release}/${z}/${y}/${x}`;

  const reduced = () => !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const lerp = (a, b, t) => a + (b - a) * t;
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function proj(lat, lon, z) {
    const s = TS * 2 ** z, sn = Math.sin((lat * Math.PI) / 180);
    return [((lon + 180) / 360) * s, (0.5 - Math.log((1 + sn) / (1 - sn)) / (4 * Math.PI)) * s];
  }
  function unproj(x, y, z) {
    const s = TS * 2 ** z, n = Math.PI - (2 * Math.PI * y) / s;
    return [(180 / Math.PI) * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n))), (x / s) * 360 - 180];
  }
  function el(name, attrs, parent) {
    const e = document.createElementNS(NS, name);
    for (const k in attrs) if (attrs[k] != null) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  const metres = (a, b) => {
    const dy = (b[0] - a[0]) * 110574, dx = (b[1] - a[1]) * 111320 * Math.cos(a[0] * Math.PI / 180);
    return Math.hypot(dx, dy);
  };
  function pathMid(path) {
    if (!path || !path.length) return null;
    let total = 0; const seg = [];
    for (let i = 1; i < path.length; i++) { const d = metres(path[i - 1], path[i]); seg.push(d); total += d; }
    let walked = 0;
    for (let i = 1; i < path.length; i++) {
      if (walked + seg[i - 1] >= total / 2) {
        const t = seg[i - 1] ? (total / 2 - walked) / seg[i - 1] : 0;
        return [lerp(path[i - 1][0], path[i][0], t), lerp(path[i - 1][1], path[i][1], t)];
      }
      walked += seg[i - 1];
    }
    return path[0];
  }

  SN.geo = {
    fromLonLat: (coords) => (coords || []).map((p) => [p[1], p[0]]),
    featuresToPaths: (fc) => (fc?.features || []).map((f) => SN.geo.fromLonLat(f.geometry?.coordinates)).filter((p) => p.length > 1),
    metres, pathMid,
  };

  const C = {};
  const FLOOD = '#12A8A8';
  SN.refreshColors = function () {
    const cs = getComputedStyle(document.documentElement);
    ['route', 'route-new', 'closed', 'road', 'halo', 'text', 'accent', 'surface', 'warn', 'muted'].forEach((k) => { C[k] = cs.getPropertyValue('--' + k).trim(); });
    C.dark = document.documentElement.dataset.theme === 'dark';
  };
  SN.colors = C;
  SN.util = { clamp, lerp, esc, reduced };

  /* One symbol per kind of incident, shared by the map and the lists.
     TomTom iconCategory: 1 accident, 2 fog, 3 dangerous, 4 rain, 5 ice, 6 jam, 7 lane closed, 8 road closed,
     9 roadworks, 10 wind, 11 flooding, 14 broken-down vehicle. */
  const KINDS = {
    closure: ['closure', '#D6283B', 'Road closed'],
    accident: ['crash', '#E8590C', 'Accident'],
    flood: ['water', '#1971C2', 'Flooding'],
    lane: ['lane', '#D9480F', 'Lane closed'],
    works: ['cone', '#E8A100', 'Roadworks'],
    hazard: ['hazard', '#C92A2A', 'Dangerous conditions'],
    breakdown: ['breakdown', '#7A828C', 'Broken-down vehicle'],
    weather: ['weather', '#5C7CFA', 'Weather'],
    jam: ['jam', '#9C36B5', 'Congestion'],
    other: ['dots', '#6B7280', 'Other issue'],
  };
  const ORDER = [[8, 'closure'], [1, 'accident'], [11, 'flood'], [7, 'lane'], [9, 'works'], [3, 'hazard'], [5, 'hazard'], [14, 'breakdown'], [2, 'weather'], [4, 'weather'], [10, 'weather'], [6, 'jam']];
  const REPORT_KIND = { accident: 'accident', disaster: 'flood', construction: 'works', other_issue: 'other' };
  function incidentKind(categories, hazardType) {
    if (hazardType) return REPORT_KIND[hazardType] || 'other';
    const cats = categories || [];
    return (ORDER.find(([c]) => cats.includes(c)) || [0, 'other'])[1];
  }
  SN.kinds = { KINDS, incidentKind, info: (k) => ({ icon: KINDS[k][0], color: KINDS[k][1], label: KINDS[k][2] }),
    badge: (k, cls = 'kind-ic') => `<span class="${cls}" style="background:${KINDS[k][1]}" title="${KINDS[k][2]}"><svg class="i" aria-hidden="true"><use href="#i-${KINDS[k][0]}"/></svg></span>` };

  /* shared tooltip */
  const tip = document.createElement('div');
  tip.className = 'map-tip';
  tip.setAttribute('role', 'tooltip');
  document.body.appendChild(tip);
  SN.tip = {
    show(e, html) {
      tip.innerHTML = html; tip.classList.add('on');
      const w = tip.offsetWidth, h = tip.offsetHeight;
      let x = e.clientX + 14, y = e.clientY + 16;
      if (x + w > innerWidth - 8) x = e.clientX - w - 14;
      if (y + h > innerHeight - 8) y = e.clientY - h - 12;
      tip.style.transform = `translate(${Math.max(8, x)}px,${Math.max(8, y)}px)`;
    },
    hide() { tip.classList.remove('on'); },
  };

  const ICON = {
    plus: '<svg class="i i-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>',
    minus: '<svg class="i i-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14"/></svg>',
    fit: '<svg class="i i-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg>',
  };

  class RRMap {
    constructor(host, opts = {}) {
      this.host = host;
      this.opts = opts;
      this.onPick = opts.onPick || null;
      this.basemap = opts.basemap || 'streets';
      this.linked = [];
      host.classList.add('map');
      host.tabIndex = 0;
      host.setAttribute('role', 'application');
      host.setAttribute('aria-label', (opts.label || 'Map') + '. Arrow keys pan, plus and minus zoom.');
      host.innerHTML =
        '<div class="map-world"><div class="map-tiles"></div><div class="map-rasters"></div><div class="map-traffic"></div><svg class="map-ov" aria-hidden="true"></svg><div class="map-pops"></div></div>' +
        `<div class="map-zoom"><button type="button" data-z="1" aria-label="Zoom in">${ICON.plus}</button>` +
        `<button type="button" data-z="-1" aria-label="Zoom out">${ICON.minus}</button>` +
        `<button type="button" data-fit aria-label="Fit to content">${ICON.fit}</button></div>` +
        '<div class="map-chip" hidden></div><div class="map-hint" aria-hidden="true"></div>' +
        '<div class="map-legend"></div><div class="map-attr"></div>';
      const q = (s) => host.querySelector(s);
      this.world = q('.map-world'); this.tilesEl = q('.map-tiles'); this.rastersEl = q('.map-rasters'); this.ov = q('.map-ov');
      this.trafficEl = q('.map-traffic'); this.trafficOn = false; this.trafficStamp = 0; this.tLayer = null;
      this.pops = q('.map-pops'); this.chipEl = q('.map-chip'); this.hintEl = q('.map-hint');
      this.legendEl = q('.map-legend'); this.attrEl = q('.map-attr');
      this.M = { z: 15, cx: 0, cy: 0, ox: 0, oy: 0, w: 0, h: 0 };
      this.scene = {};
      this.layer = null; this.old = []; this.fitted = false;
      this._wire();
      if (window.ResizeObserver) new ResizeObserver(() => this._resize()).observe(host);
      else addEventListener('resize', () => this._resize());
    }

    /* ----- linking (before/after panes share one view) ----- */
    link(other) { if (!this.linked.includes(other)) this.linked.push(other); if (!other.linked.includes(this)) other.linked.push(this); }
    _broadcast() {
      if (this._echo) return;
      for (const m of this.linked) {
        if (!m.M.w) continue;
        m._echo = true;
        m._setView(this.M.z, this.M.cx, this.M.cy);
        m._echo = false;
      }
    }

    /* ----- view ----- */
    _resize() {
      const w = this.host.clientWidth, h = this.host.clientHeight;
      if (!w || !h) return;
      const M = this.M, changed = w !== M.w || h !== M.h;
      M.w = w; M.h = h;
      if (!this.fitted) return this.fit();
      if (changed) { this._apply(); this._tiles(); }
    }
    points() {
      const sc = this.scene, P = [];
      const add = (path) => (path || []).forEach((p) => P.push(p));
      if (sc.fitTo) { add(sc.fitTo); return P; }
      add(sc.route?.path); add(sc.ghost?.path);
      (sc.closures || []).forEach((c) => add(c.path));
      [sc.start, sc.end, sc.pin].forEach((p) => { if (p) P.push([p.lat, p.lon]); });
      if (!P.length && sc.roads) sc.roads.forEach((r) => add(r));
      if (!P.length && sc.currentLocation) P.push([sc.currentLocation.lat, sc.currentLocation.lon]);
      if (!P.length && sc.reports?.length && this.opts.fitReports) sc.reports.forEach((r) => P.push([r.lat, r.lon]));
      return P;
    }
    /** Visible area as [south, west, north, east] and the view centre. */
    viewBounds() {
      const M = this.M, a = unproj(M.cx - M.w / 2, M.cy - M.h / 2, M.z), b = unproj(M.cx + M.w / 2, M.cy + M.h / 2, M.z);
      return { bbox: [b[0], a[1], a[0], b[1]], center: unproj(M.cx, M.cy, M.z), zoom: M.z };
    }
    centerOn(lat, lon, z = 16) {
      const c = proj(lat, lon, z);
      this.fitted = true;
      this._setView(z, c[0], c[1]);
      this._broadcast();
    }
    fit(smooth, pts) {
      const M = this.M;
      if (!M.w) return;
      const P = pts || this.points();
      if (!P.length) P.push(this.opts.home || [12.9352, 77.6245]);
      let la0 = 90, la1 = -90, lo0 = 180, lo1 = -180;
      P.forEach((p) => { la0 = Math.min(la0, p[0]); la1 = Math.max(la1, p[0]); lo0 = Math.min(lo0, p[1]); lo1 = Math.max(lo1, p[1]); });
      const pad = clamp(Math.min(M.w, M.h) * 0.12, 32, 90);
      let z = P.length === 1 ? 16 : 17;
      for (; z > ZMIN; z--) {
        const a = proj(la1, lo0, z), b = proj(la0, lo1, z);
        if (b[0] - a[0] <= M.w - 2 * pad && b[1] - a[1] <= M.h - 2 * pad - 40) break;
      }
      const c = proj((la0 + la1) / 2, (lo0 + lo1) / 2, z);
      this.fitted = true;
      if (smooth && z === M.z && !reduced()) this._glide(c[0], c[1]);
      else this._setView(z, c[0], c[1]);
      this._broadcast();
    }
    _setView(z, cx, cy) {
      const M = this.M;
      M.z = z; M.cx = cx; M.cy = cy; M.ox = Math.round(cx); M.oy = Math.round(cy);
      this._apply(); this._placeLayers(); this._tiles(); this.draw();
    }
    _apply() {
      const M = this.M;
      this.world.style.transform = `translate3d(${M.w / 2 + M.ox - M.cx}px,${M.h / 2 + M.oy - M.cy}px,0)`;
    }
    _pan() { this._apply(); this._queueTiles(); this._broadcastPan(); }
    _broadcastPan() {
      if (this._echo) return;
      for (const m of this.linked) {
        if (m.M.z !== this.M.z) { this._broadcast(); return; }
        m.M.cx = this.M.cx; m.M.cy = this.M.cy; m._apply(); m._queueTiles();
      }
    }
    _glide(tx, ty, dur = 360) {
      cancelAnimationFrame(this._anim);
      const M = this.M, fx = M.cx, fy = M.cy, t0 = performance.now();
      const step = (now) => {
        const p = Math.min(1, (now - t0) / dur), e = 1 - (1 - p) ** 3;
        M.cx = lerp(fx, tx, e); M.cy = lerp(fy, ty, e);
        this._pan();
        if (p < 1) this._anim = requestAnimationFrame(step);
      };
      this._anim = requestAnimationFrame(step);
    }
    panBy(dx, dy) { if (reduced()) { this.M.cx += dx; this.M.cy += dy; this._pan(); } else this._glide(this.M.cx + dx, this.M.cy + dy, 220); }
    zoomBy(dz, ax, ay) {
      const M = this.M;
      const nz = clamp(M.z + dz, ZMIN, ZMAX);
      if (nz === M.z || this._zooming || !M.w) return;
      dz = nz - M.z;
      if (ax == null) { ax = M.w / 2; ay = M.h / 2; }
      cancelAnimationFrame(this._anim);
      const s = 2 ** dz, wx = M.cx + ax - M.w / 2, wy = M.cy + ay - M.h / 2;
      const ncx = wx * s - (ax - M.w / 2), ncy = wy * s - (ay - M.h / 2);
      const base = `translate(${M.w / 2 + M.ox - M.cx}px,${M.h / 2 + M.oy - M.cy}px)`;
      const done = () => { this._zooming = false; this._setView(nz, ncx, ncy); this._broadcast(); };
      if (reduced()) return done();
      this._zooming = true; SN.tip.hide();
      const t0 = performance.now(), dur = 240;
      const step = (now) => {
        const p = Math.min(1, (now - t0) / dur), e = 1 - (1 - p) ** 3, k = s ** e;
        this.world.style.transform = `translate(${ax}px,${ay}px) scale(${k}) translate(${-ax}px,${-ay}px) ${base}`;
        if (p < 1) requestAnimationFrame(step); else done();
      };
      requestAnimationFrame(step);
    }

    /* ----- basemap ----- */
    setBasemap(b) {
      const key = typeof b === 'object' ? 'wb' + b.wayback : b;
      if (key === this._bmKey) return;
      this.basemap = b; this._bmKey = key;
      this._tiles();
    }
    _source() {
      const b = this.basemap;
      if (b && typeof b === 'object') return { key: 'wb' + b.wayback, max: 17, url: waybackURL(b.wayback), attr: 'Imagery © Esri World Imagery Wayback, Maxar', cls: 'sat' };
      const s = BASEMAPS[b] || BASEMAPS.streets;
      return { key: b + (C.dark ? 'd' : 'l'), max: s.max, url: (z, x, y) => s.url(z, x, y, C.dark), attr: s.attr, cls: b === 'streets' ? 'streets' : b === 'satellite' ? 'sat' : 'light' };
    }

    /* ----- tiles ----- */
    _layerTransform(L) {
      const M = this.M, s = 2 ** (M.z - L.z);
      L.el.style.transform = `translate(${L.ox * s - M.ox}px,${L.oy * s - M.oy}px) scale(${s})`;
    }
    _placeLayers() { if (this.layer) this._layerTransform(this.layer); this.old.forEach((L) => this._layerTransform(L)); if (this.tLayer) this._layerTransform(this.tLayer); }
    _clearLayers() { if (this.layer) this.layer.el.remove(); this.old.forEach((L) => L.el.remove()); this.layer = null; this.old = []; }
    _retire(L) {
      while (this.old.length > 1) this.old.shift().el.remove();
      this.old.push(L);
      const kill = () => { if (!L.el.isConnected) return; L.el.style.opacity = '0'; setTimeout(() => { L.el.remove(); this.old = this.old.filter((x) => x !== L); }, 420); };
      L.kill = kill; setTimeout(kill, 1400);
    }
    _queueTiles() { if (this._tq) return; this._tq = requestAnimationFrame(() => { this._tq = 0; this._tiles(); }); }
    _tiles() {
      const M = this.M, sc = this.scene;
      if (!M.w) return;
      if (this.opts.onView) this.opts.onView();
      if (SN.settings?.offline || navigator.onLine === false) {
        this._clearLayers(); this._dropTraffic(); this.attrEl.textContent = '';
        this._chip('Offline · map tiles hidden'); return;
      }
      const src = this._source();
      const tz = Math.min(M.z, src.max), f = 2 ** (M.z - tz), key = src.key + tz;
      let L = this.layer;
      if (!L || L.key !== key) {
        const layerEl = document.createElement('div');
        layerEl.className = 'tile-layer ' + src.cls + (sc.dimTiles ? ' dim' : '');
        this.tilesEl.appendChild(layerEl);
        const NL = { key, z: tz, ox: M.ox / f, oy: M.oy / f, el: layerEl, imgs: new Map(), loaded: 0, src };
        if (L) this._retire(L);
        this.layer = L = NL;
        this._layerTransform(L);
      }
      if (this.chipEl.dataset.offline) this._chip('');
      this._trafficTiles();
      this.attrEl.textContent = src.attr + (this.trafficOn ? ' · Traffic © TomTom' : '');
      const max = 2 ** tz, cx = M.cx / f, cy = M.cy / f, hw = M.w / 2 / f, hh = M.h / 2 / f;
      const x0 = Math.floor((cx - hw) / TS) - 1, x1 = Math.floor((cx + hw) / TS) + 1;
      const y0 = Math.floor((cy - hh) / TS) - 1, y1 = Math.floor((cy + hh) / TS) + 1;
      const want = new Set();
      for (let tx = x0; tx <= x1; tx++) {
        for (let ty = y0; ty <= y1; ty++) {
          if (ty < 0 || ty >= max) continue;
          const k = tx + '/' + ty;
          want.add(k);
          if (L.imgs.has(k)) continue;
          const wx = ((tx % max) + max) % max, img = new Image();
          img.alt = ''; img.decoding = 'async'; img.draggable = false;
          img.style.left = tx * TS - L.ox + 'px'; img.style.top = ty * TS - L.oy + 'px';
          img.onload = () => { img.classList.add('ok'); L.loaded++; if (L.loaded >= 6 && this.layer === L) this.old.forEach((o) => o.kill && setTimeout(o.kill, 200)); };
          img.onerror = () => img.remove();
          img.src = L.src.url(tz, wx, ty);
          L.el.appendChild(img); L.imgs.set(k, img);
        }
      }
      if (L.imgs.size > want.size * 2.5) for (const [k, img] of L.imgs) if (!want.has(k)) { img.remove(); L.imgs.delete(k); }
    }
    /* ----- live traffic (TomTom flow tiles through the server, so the key stays there) ----- */
    setTraffic(on) {
      on = !!on;
      if (on === this.trafficOn) return;
      this.trafficOn = on;
      this.trafficStamp = Math.floor(Date.now() / 60000);
      if (!on) this._dropTraffic();
      this._tiles(); this.draw();
    }
    /** Re-fetch the traffic colours (TomTom updates them about once a minute). */
    refreshTraffic() {
      if (!this.trafficOn) return;
      this.trafficStamp = Math.floor(Date.now() / 60000);
      this._trafficTiles();
    }
    _dropTraffic() { if (this.tLayer) this.tLayer.el.remove(); this.tLayer = null; this.trafficEl.textContent = ''; }
    _trafficTiles() {
      const M = this.M;
      if (!this.trafficOn || !M.w) return;
      const tz = M.z, key = tz + ':' + this.trafficStamp;
      let L = this.tLayer;
      if (!L || L.key !== key) {
        const layerEl = document.createElement('div');
        layerEl.className = 'tile-layer traffic';
        this.trafficEl.appendChild(layerEl);
        if (L) {
          // same zoom (a refresh): keep the old colours until the new ones are in; new zoom: drop at once
          const old = L.el;
          if (this._tOld) this._tOld.remove();
          if (L.z === tz) { this._tOld = old; setTimeout(() => old.remove(), 2500); } else { old.remove(); this._tOld = null; }
        }
        this.tLayer = L = { key, z: tz, ox: M.ox, oy: M.oy, el: layerEl, imgs: new Map() };
        this._layerTransform(L);
      }
      const max = 2 ** tz, hw = M.w / 2, hh = M.h / 2;
      const x0 = Math.floor((M.cx - hw) / TS), x1 = Math.floor((M.cx + hw) / TS);
      const y0 = Math.floor((M.cy - hh) / TS), y1 = Math.floor((M.cy + hh) / TS);
      for (let tx = x0; tx <= x1; tx++) {
        for (let ty = y0; ty <= y1; ty++) {
          if (ty < 0 || ty >= max) continue;
          const k = tx + '/' + ty;
          if (L.imgs.has(k)) continue;
          const img = new Image();
          img.alt = ''; img.decoding = 'async'; img.draggable = false;
          img.style.left = tx * TS - L.ox + 'px'; img.style.top = ty * TS - L.oy + 'px';
          img.onload = () => img.classList.add('ok');
          img.onerror = () => img.remove();
          img.src = `/api/traffic/flow/${tz}/${((tx % max) + max) % max}/${ty}.png?t=${this.trafficStamp}`;
          L.el.appendChild(img); L.imgs.set(k, img);
        }
      }
    }
    _chip(text) {
      const c = this.chipEl;
      if (!text) { c.hidden = true; delete c.dataset.offline; return; }
      c.textContent = text; c.hidden = false; c.dataset.offline = '1';
    }
    themeChanged() { this._bmKey = null; this._tiles(); this.draw(); }

    /* ----- input ----- */
    _wire() {
      const host = this.host;
      let down = null, moved = false, samples = [];
      // two-finger pinch on phones: step the zoom each time the fingers spread or close enough
      const touches = new Map();
      let pinch = null;
      const spread = () => { const [a, b] = [...touches.values()]; return { d: Math.hypot(a.x - b.x, a.y - b.y), x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }; };
      host.addEventListener('pointerdown', (e) => {
        if (e.pointerType === 'touch' && !e.target.closest('button, a, input, .map-pop')) {
          touches.set(e.pointerId, { x: e.clientX, y: e.clientY });
          if (touches.size === 2) { down = null; host.classList.remove('is-drag'); pinch = { d: spread().d }; return; }
        }
        if (e.button !== 0 || e.target.closest('button, a, input, .map-pop')) return;
        cancelAnimationFrame(this._anim);
        down = { x: e.clientX, y: e.clientY, cx: this.M.cx, cy: this.M.cy, id: e.pointerId };
        moved = false; samples = [[performance.now(), e.clientX, e.clientY]];
      });
      host.addEventListener('pointermove', (e) => {
        if (touches.has(e.pointerId)) touches.set(e.pointerId, { x: e.clientX, y: e.clientY });
        if (pinch && touches.size === 2) {
          if (this._zooming) return;
          const now = spread(), ratio = now.d / pinch.d, r = host.getBoundingClientRect();
          if (ratio > 1.45 || ratio < 0.69) { this.zoomBy(ratio > 1 ? 1 : -1, now.x - r.left, now.y - r.top); pinch.d = now.d; }
          return;
        }
        if (!down || e.pointerId !== down.id || this._zooming) return;
        const dx = e.clientX - down.x, dy = e.clientY - down.y;
        if (!moved && Math.hypot(dx, dy) > 4) {
          moved = true; host.classList.add('is-drag'); SN.tip.hide();
          try { host.setPointerCapture(e.pointerId); } catch (_) { /* ignore */ }
        }
        if (moved) {
          this.M.cx = down.cx - dx; this.M.cy = down.cy - dy; this._pan();
          samples.push([performance.now(), e.clientX, e.clientY]); if (samples.length > 8) samples.shift();
        }
      });
      const up = (e) => {
        touches.delete(e.pointerId);
        if (touches.size < 2 && pinch) { pinch = null; down = null; return; }
        if (!down || e.pointerId !== down.id) return;
        const wasMoved = moved;
        down = null; host.classList.remove('is-drag');
        if (wasMoved) return this._fling(samples);
        if (this.onPick && e.type === 'pointerup' && !e.target.closest('button, a, input, .map-pop, .hit, .rank-badge')) {
          const r = host.getBoundingClientRect();
          const ll = unproj(this.M.cx + e.clientX - r.left - this.M.w / 2, this.M.cy + e.clientY - r.top - this.M.h / 2, this.M.z);
          this.onPick(ll[0], ll[1]);
        }
      };
      host.addEventListener('pointerup', up);
      host.addEventListener('pointercancel', up);
      host.addEventListener('wheel', (e) => {
        if (e.target.closest('.map-pop')) return;
        e.preventDefault();
        this._wacc = (this._wacc || 0) + e.deltaY * (e.deltaMode ? 30 : 1);
        if (Math.abs(this._wacc) >= 60) {
          const r = host.getBoundingClientRect();
          this.zoomBy(this._wacc < 0 ? 1 : -1, e.clientX - r.left, e.clientY - r.top);
          this._wacc = 0;
        }
      }, { passive: false });
      host.addEventListener('dblclick', (e) => {
        if (e.target.closest('.map-zoom, .map-pop')) return;
        const r = host.getBoundingClientRect();
        this.zoomBy(e.shiftKey ? -1 : 1, e.clientX - r.left, e.clientY - r.top);
      });
      host.addEventListener('keydown', (e) => {
        if (e.target !== host) return;
        const k = e.key, st = 90;
        if (k === '+' || k === '=') this.zoomBy(1);
        else if (k === '-' || k === '_') this.zoomBy(-1);
        else if (k === 'ArrowLeft') this.panBy(-st, 0);
        else if (k === 'ArrowRight') this.panBy(st, 0);
        else if (k === 'ArrowUp') this.panBy(0, -st);
        else if (k === 'ArrowDown') this.panBy(0, st);
        else return;
        e.preventDefault();
      });
      host.querySelectorAll('[data-z]').forEach((b) => b.addEventListener('click', () => this.zoomBy(+b.dataset.z)));
      host.querySelector('[data-fit]').addEventListener('click', () => this.fit(true));
      this.pops.addEventListener('click', (e) => {
        const x = e.target.closest('[data-pop-close]');
        if (x) { this.scene.popup = null; this.draw(); this.opts.onPopupClose && this.opts.onPopupClose(); }
      });
    }
    _fling(s) {
      const b = s[s.length - 1], a = s.find((p) => p[0] >= b[0] - 100) || s[0], dt = b[0] - a[0];
      if (reduced() || dt <= 0 || performance.now() - b[0] > 80) return this._tiles();
      let vx = (b[1] - a[1]) / dt, vy = (b[2] - a[2]) / dt, last = performance.now();
      const step = (now) => {
        const d = Math.min(32, now - last); last = now;
        this.M.cx -= vx * d; this.M.cy -= vy * d;
        const f = Math.pow(0.93, d / 16); vx *= f; vy *= f;
        this._pan();
        if (Math.hypot(vx, vy) > 0.02) this._anim = requestAnimationFrame(step);
      };
      this._anim = requestAnimationFrame(step);
    }

    /* ----- overlay ----- */
    _rel(lat, lon) { const p = proj(lat, lon, this.M.z); return [p[0] - this.M.ox, p[1] - this.M.oy]; }
    _d(path) { return 'M' + path.map((p) => { const q = this._rel(p[0], p[1]); return q[0].toFixed(1) + ',' + q[1].toFixed(1); }).join('L'); }
    _line(g, path, stroke, width, extra = {}) {
      if (!path || path.length < 2) return null;
      return el('path', { d: this._d(path), stroke, 'stroke-width': width, ...extra }, g);
    }
    _cased(g, path, color, width, extra = {}) {
      this._line(g, path, C.halo, width + 4, { 'stroke-opacity': 0.95 });
      return this._line(g, path, color, width, extra);
    }

    draw() {
      const sc = this.scene, ov = this.ov;
      ov.textContent = '';
      this.pops.textContent = '';
      if (!this.M.w) return;
      this._rasters([...(sc.rasters || []), ...(this.extraRasters || [])]);
      const g = el('g', {}, ov);

      // network roads (single combined path for speed)
      if (sc.roads?.length && this.M.z >= 14) {
        const d = sc.roads.map((p) => this._d(p)).join('');
        el('path', { d, stroke: C.road, 'stroke-width': this.M.z >= 16 ? 1.6 : 1, 'stroke-opacity': 0.55 }, g);
      }
      // generic styled lines: usage heat, change status, single points of failure ...
      (sc.lines || []).forEach((ln) => {
        const extra = { 'stroke-opacity': ln.opacity ?? 0.95 };
        if (ln.dash) extra['stroke-dasharray'] = ln.dash;
        const node = ln.cased ? this._cased(g, ln.path, ln.color, ln.width || 4, extra) : this._line(g, ln.path, ln.color, ln.width || 3, extra);
        if (ln.tip || ln.onClick) {
          const hit = this._line(g, ln.path, 'transparent', Math.max(12, (ln.width || 3) + 8), { class: 'hit' });
          if (hit) {
            if (ln.tip) { hit.addEventListener('pointermove', (e) => SN.tip.show(e, ln.tip)); hit.addEventListener('pointerleave', SN.tip.hide); }
            if (ln.onClick) { hit.style.cursor = 'pointer'; hit.addEventListener('click', (e) => { e.stopPropagation(); ln.onClick(ln); }); }
          }
        }
        return node;
      });
      // critical corridors
      (sc.critical || []).forEach((road) => {
        const color = road.rank <= 3 ? C.closed : '#E5892B';
        const w = road.selected ? 9 : 6;
        road.paths.forEach((p) => {
          this._cased(g, p, color, w, { 'stroke-opacity': road.selected ? 1 : 0.9 });
          const hit = this._line(g, p, 'transparent', 1, { class: 'hit' });
          if (hit) {
            hit.addEventListener('click', () => this.opts.onCritical && this.opts.onCritical(road));
            hit.addEventListener('pointermove', (e) => SN.tip.show(e, `<b>#${road.rank} ${esc(road.name)}</b><br>${esc(road.tip || '')}`));
            hit.addEventListener('pointerleave', SN.tip.hide);
          }
        });
      });
      // faint reference of the original route (on the "after" pane)
      if (sc.ghost?.path?.length > 1) this._line(g, sc.ghost.path, C.route, 4, { 'stroke-opacity': 0.35, 'stroke-dasharray': '2 7' });
      // main route
      if (sc.route?.path?.length > 1) {
        const color = sc.route.kind === 'new' ? C['route-new'] : C.route;
        if (!this.trafficOn) this._line(g, sc.route.path, color, 16, { 'stroke-opacity': 0.14 });
        const key = sc.route.path.length + ':' + sc.route.path[0] + ':' + sc.route.path[sc.route.path.length - 1];
        const fresh = key !== this._routeKey && !reduced();
        this._routeKey = key;
        if (this.trafficOn) {
          // hollow route: the traffic colours underneath show through the middle of the line
          const id = this._maskId || (this._maskId = 'tm' + Math.random().toString(36).slice(2, 9));
          const m = el('mask', { id, maskUnits: 'userSpaceOnUse', x: -1e6, y: -1e6, width: 2e6, height: 2e6 }, el('defs', {}, g));
          el('rect', { x: -1e6, y: -1e6, width: 2e6, height: 2e6, fill: '#fff' }, m);
          this._line(m, sc.route.path, '#000', 7);
          this._line(g, sc.route.path, C.halo, 16, { mask: `url(#${id})` });
          this._line(g, sc.route.path, color, 12, { mask: `url(#${id})` });
        } else this._cased(g, sc.route.path, color, 6, fresh ? { pathLength: 1, class: 'draw-in' } : {});
      }
      if (sc.altRoute?.path?.length > 1) this._cased(g, sc.altRoute.path, C.muted, 4, { 'stroke-dasharray': '1 8' });
      if (sc.detourReturn?.length > 1) this._line(g, sc.detourReturn, C.warn, 4, { 'stroke-dasharray': '7 5' });
      // closures / blocked segments
      (sc.closures || []).forEach((c) => {
        if (c.flood) this._water(g, c.path);
        else {
          this._line(g, c.path, C.halo, 11);
          this._line(g, c.path, C.closed, 7, c.dashed ? { 'stroke-dasharray': '10 6' } : {});
        }
        if (c.marker !== false) {
          const mid = pathMid(c.path); if (!mid) return;
          const q = this._rel(mid[0], mid[1]);
          const mk = el('g', { transform: `translate(${q[0]},${q[1]})` }, g);
          el('circle', { r: 11, fill: c.flood ? FLOOD : C.closed, stroke: C.halo, 'stroke-width': 2.5 }, mk);
          el('path', { d: 'M-4,-4L4,4M4,-4L-4,4', stroke: '#fff', 'stroke-width': 2.4 }, mk);
          if (c.label) {
            mk.style.cursor = 'default';
            mk.addEventListener('pointermove', (e) => SN.tip.show(e, esc(c.label)));
            mk.addEventListener('pointerleave', SN.tip.hide);
          }
        }
      });
      // inspected road
      if (sc.highlight?.length > 1) {
        this._line(g, sc.highlight, C.accent, 14, { 'stroke-opacity': 0.25 });
        this._line(g, sc.highlight, C.accent, 5);
      }
      // provider incidents
      (sc.incidents || []).forEach((inc) => {
        const kind = inc.kind || (inc.closure ? 'closure' : incidentKind(inc.categories));
        const [ic, color, what] = KINDS[kind];
        if (inc.path.length > 1) this._line(g, inc.path, color, 4.5, { 'stroke-dasharray': kind === 'closure' ? null : '6 5', 'stroke-opacity': 0.9 });
        const mid = inc.path[Math.floor(inc.path.length / 2)], q = this._rel(mid[0], mid[1]);
        const mk = el('g', { transform: `translate(${q[0]},${q[1]})`, class: 'inc-mk' }, g);
        el('circle', { r: 12, fill: color, stroke: '#fff', 'stroke-width': 2.5 }, mk);
        el('use', { href: `#i-${ic}`, x: -7.5, y: -7.5, width: 15, height: 15, class: 'mk-ic' }, mk);
        mk.addEventListener('pointermove', (e) => SN.tip.show(e, `<b>${esc(inc.label || what)}</b><br>${esc(what)} · TomTom live traffic`));
        mk.addEventListener('pointerleave', SN.tip.hide);
      });
      // community reports
      (sc.reports || []).forEach((h) => {
        const q = this._rel(h.lat, h.lon);
        const mk = el('g', { transform: `translate(${q[0]},${q[1]})`, style: 'cursor:pointer' }, g);
        const inner = el('g', { class: h._drop ? 'drop-in' : null, opacity: h.status === 'resolved' ? 0.45 : 1 }, mk);
        const [ric, col] = KINDS[incidentKind(null, h.hazard_type)];
        el('rect', { x: -11, y: -11, width: 22, height: 22, rx: 6, fill: col, stroke: '#fff', 'stroke-width': 2.5, 'stroke-dasharray': h.status === 'new' ? '4 2.5' : null }, inner);
        el('use', { href: `#i-${ric}`, x: -7, y: -7, width: 14, height: 14, class: 'mk-ic' }, inner);
        mk.addEventListener('pointermove', (e) => SN.tip.show(e, `<b>${esc(h.label)}</b> · ${h.status === 'new' ? 'unverified' : esc(h.status)}${h.address ? '<br>' + esc(h.address) : ''}`));
        mk.addEventListener('pointerleave', SN.tip.hide);
        mk.addEventListener('click', (e) => { e.stopPropagation(); this.opts.onReport && this.opts.onReport(h); });
      });
      // rank badges for critical corridors
      (sc.critical || []).forEach((road) => {
        const mid = road.mid; if (!mid) return;
        const q = this._rel(mid[0], mid[1]);
        const b = el('g', { class: 'rank-badge', transform: `translate(${q[0]},${q[1]})` }, g);
        el('circle', { r: 10, fill: road.rank <= 3 ? C.closed : '#E5892B', stroke: '#fff', 'stroke-width': 2 }, b);
        el('text', { fill: '#fff' }, b).textContent = road.rank;
        b.addEventListener('click', () => this.opts.onCritical && this.opts.onCritical(road));
      });
      if (sc.currentLocation) {
        const q = this._rel(sc.currentLocation.lat, sc.currentLocation.lon);
        el('circle', { cx: q[0], cy: q[1], r: 9, fill: '#2F6FEB', 'fill-opacity': 0.2, class: 'pulse' }, g);
        el('circle', { cx: q[0], cy: q[1], r: 6.5, fill: '#2F6FEB', stroke: '#fff', 'stroke-width': 2.5 }, g);
      }
      // endpoints
      [[sc.start, 'start'], [sc.end, 'end']].forEach(([p, kind]) => {
        if (!p) return;
        const q = this._rel(p.lat, p.lon);
        const mk = el('g', { transform: `translate(${q[0]},${q[1]})` }, g);
        if (kind === 'start') el('circle', { r: 7.5, fill: '#fff', stroke: C.text, 'stroke-width': 3.5 }, mk);
        else {
          el('path', { d: 'M0,0C-2,-6 -9,-11 -9,-18A9,9 0 1 1 9,-18C9,-11 2,-6 0,0Z', fill: C.closed, stroke: '#fff', 'stroke-width': 2 }, mk);
          el('circle', { cy: -18, r: 3.2, fill: '#fff' }, mk);
        }
        // icon only on the map; the place name shows on hover
        if (p.label) { mk.addEventListener('pointermove', (e) => SN.tip.show(e, esc(p.label))); mk.style.cursor = 'default'; mk.addEventListener('pointerleave', SN.tip.hide); }
      });
      if (sc.pin) {
        const q = this._rel(sc.pin.lat, sc.pin.lon);
        const mk = el('g', { transform: `translate(${q[0]},${q[1]})` }, g);
        const inner = el('g', { class: sc.pin._drop ? 'drop-in' : null }, mk);
        el('circle', { r: 14, fill: C.accent, 'fill-opacity': 0.18, class: 'pulse' }, inner);
        el('path', { d: 'M0,0C-2,-6 -9,-11 -9,-18A9,9 0 1 1 9,-18C9,-11 2,-6 0,0Z', fill: C.accent, stroke: '#fff', 'stroke-width': 2 }, inner);
        el('circle', { cy: -18, r: 3.2, fill: '#fff' }, inner);
      }
      if (sc.popup) {
        const q = this._rel(sc.popup.lat, sc.popup.lon);
        const pop = document.createElement('div');
        pop.className = 'map-pop';
        pop.style.left = q[0] + 'px'; pop.style.top = (q[1] - (sc.popup.offset || 0)) + 'px';
        pop.innerHTML = `<button type="button" class="icon-btn pop-x" data-pop-close aria-label="Close"><svg class="i i-sm" viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18"/></svg></button>${sc.popup.html}`;
        this.pops.appendChild(pop);
        if (sc.popup.onMount) sc.popup.onMount(pop);
      }
      this._legend();
    }
    /** Standing water along a road: uneven teal pools over a faint band, so it reads as flooding, not as a line. */
    _water(g, path) {
      if (!path || path.length < 2) return;
      const k = 2 ** (this.M.z - 17), w = clamp(26 * k, 10, 40);
      const pools = el('g', { fill: FLOOD, 'fill-opacity': 0.42, class: 'flood' }, g);
      this._line(pools, path, FLOOD, w * 0.7, { 'stroke-opacity': 0.35 });
      const pts = path.map((p) => this._rel(p[0], p[1])), step = w * 0.55;
      let walked = 0, next = 0, n = 0;
      for (let i = 1; i < pts.length; i++) {
        const [ax, ay] = pts[i - 1], [bx, by] = pts[i], len = Math.hypot(bx - ax, by - ay);
        for (; next <= walked + len; next += step, n++) {
          const t = len ? (next - walked) / len : 0;
          const j = Math.sin(n * 12.9898) * 43758.5453, r = j - Math.floor(j);  // same shape every redraw, not random
          el('ellipse', { cx: (ax + (bx - ax) * t + (r - 0.5) * w * 0.4).toFixed(1), cy: (ay + (by - ay) * t + (0.5 - r) * w * 0.3).toFixed(1),
            rx: (w * (0.45 + r * 0.45)).toFixed(1), ry: (w * (0.32 + (1 - r) * 0.3)).toFixed(1) }, pools);
        }
        walked += len;
      }
    }
    /** Georeferenced images (source imagery, predicted mask). bounds: [west, south, east, north] in WGS84. */
    _rasters(list) {
      const keep = new Set();
      for (const r of list) {
        keep.add(r.id);
        let img = this.rastersEl.querySelector(`[data-raster="${r.id}"]`);
        if (!img) {
          img = document.createElement('img');
          img.dataset.raster = r.id; img.alt = ''; img.draggable = false; img.className = 'raster ' + (r.cls || '');
          this.rastersEl.appendChild(img);
        }
        if (img.getAttribute('src') !== r.url) img.src = r.url;
        const [w, s, e, n] = r.bounds;
        const a = this._rel(n, w), b = this._rel(s, e);
        Object.assign(img.style, { left: a[0] + 'px', top: a[1] + 'px', width: (b[0] - a[0]) + 'px', height: (b[1] - a[1]) + 'px', opacity: r.opacity ?? 1 });
        img.style.imageRendering = r.pixelated && this.M.z >= 17 ? 'pixelated' : 'auto';
      }
      this.rastersEl.querySelectorAll('[data-raster]').forEach((img) => { if (!keep.has(img.dataset.raster)) img.remove(); });
    }
    _legend() {
      const items = this.scene.legend || [];
      const h = items.map(([cls, label]) => `<div class="lg"><i class="${cls}"></i>${esc(label)}</div>`).join('');
      if (h !== this._lg) { this.legendEl.innerHTML = h; this._lg = h; }
    }
  }

  SN.Map = RRMap;
  SN.refreshColors();
})();
