/* Frontend adapter for the local Python API: routes, reports, geocoding, network analysis and accounts. */
(function () {
  'use strict';
  const SN = (window.SN = window.SN || {});

  const HAZARD_TYPES = ['accident', 'disaster', 'construction', 'other_issue'];
  const HAZARD_LABELS = {
    accident: 'Accident',
    disaster: 'Disaster',
    construction: 'Construction',
    other_issue: 'Other issue',
  };
  const HAZARD_TITLES = {
    accident: 'Accident',
    disaster: 'Flooding or disaster',
    construction: 'Construction work',
    other_issue: 'Road issue',
  };
  const WALK_KMH = 5; // shown to the user; used for the walking-time estimate

  const START = null, END = null;
  const BASE_HAZARDS = [];
  const clone = (o) => JSON.parse(JSON.stringify(o));
  let hazards = [];
  async function request(url, payload) {
    const response = await fetch(url, payload === undefined ? {} : {
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || 'Request failed. Please retry.');
    return result;
  }
  async function getRouteResult(state, source, dest, beta=0, preview=null, options={}) {
    if (!source || !dest) return null;
    return request('/api/routes',{start:source,destination:dest,beta,preview_hazard:preview,...options});
  }
  async function getNearestRoad(lat,lon){return request('/api/simulation/nearest-road',{lat,lon});}

  /* Reverse geocoding: cached per ~11 m cell, requests queued so Photon sees one at a time. */
  const addressCache = new Map();
  let addressQueue = Promise.resolve();
  function reverse(lat, lon) {
    const key = lat.toFixed(4) + ',' + lon.toFixed(4);
    if (addressCache.has(key)) return addressCache.get(key);
    const job = addressQueue.then(() => request('/api/reverse', {lat, lon}).then(r => r.address));
    addressQueue = job.catch(() => null);
    const cached = job.catch(() => { addressCache.delete(key); return null; });
    addressCache.set(key, cached);
    return cached;
  }
  /** "Road, Locality, Bengaluru 560034" — postal style, without repeating parts. */
  function formatAddress(a, roadHint) {
    if (!a) return roadHint || null;
    const road = roadHint && roadHint !== 'Unnamed road' ? roadHint : a.road;
    const parts = [];
    [road, a.locality].forEach(v => { if (v && !parts.includes(v)) parts.push(v); });
    const city = [a.city, a.postcode].filter(Boolean).join(' ');
    if (city) parts.push(city);
    return parts.join(', ') || a.label || null;
  }

  const network = {
    // region: which stored road graph to use ('koramangala' by default; 'nakkhu' for the Nepal flood case)
    route: (start, destination, closed_edges, region) => request('/api/simulation/route', {start, destination, closed_edges, ...(region ? {region} : {})}),
    roadEdges: (road_name, bbox, region) => request('/api/simulation/road-edges', {road_name, south:bbox[0], west:bbox[1], north:bbox[2], east:bbox[3], ...(region ? {region} : {})}),
  };
  async function searchAddress(query,bias=null){return (await request('/api/geocode',{query,bias})).places;}
  function getHazards() { return hazards; }
  async function refreshHazards() {
    hazards = (await request('/api/hazards')).hazards;
    return hazards;
  }
  async function submitHazard(lat,lon,hazardType,description='') {
    try {
      const result=await request('/api/hazards',{lat,lon,hazard_type:hazardType,description});
      await refreshHazards();
      return result;
    } catch(error) { return {ok:false,message:error.message}; }
  }
  async function setHazardStatus(id,status) {
    const result=await request('/api/hazards/status',{id,status});
    hazards=result.hazards;
    return result;
  }

  /* Accounts are persisted by the API; session cookies are HttpOnly. */
  const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
  const GENDERS = ['Female', 'Male', 'Non-binary', 'Prefer not to say'];
  const PHONE_RE = /^\+?[\d\s()-]{7,}$/;
  let currentProfile = null, authRevision = 0, profileWrites = Promise.resolve();
  try { localStorage.removeItem('sn.profile'); } catch (_) { /* old preview only */ }
  async function accountRequest(url, payload) {
    try { return await request(url, payload); }
    catch (error) { return {ok:false, message:error.message}; }
  }

  /** Field rules shared by sign-up and profile edits. Returns an error message or ''. */
  function checkField(k, v) {
    v = (v || '').trim();
    if (k === 'name') return v ? (v.length > 60 ? 'Name is too long (60 characters max).' : '') : 'Enter your name.';
    if (k === 'email') return EMAIL_RE.test(v) ? '' : 'Enter a valid email address.';
    if (k === 'phone') return PHONE_RE.test(v) && v.replace(/\D/g, '').length >= 7 ? '' : 'Enter a valid phone number, e.g. +91 98765 43210.';
    if (k === 'gender') return !v || GENDERS.includes(v) ? '' : 'Pick an option from the list.';
    if (k === 'dob') {
      if (!v) return '';
      const d = new Date(v + 'T00:00:00');
      if (isNaN(d)) return 'Enter a valid date.';
      if (d > new Date()) return 'Date of birth can’t be in the future.';
      if (d.getFullYear() < 1900) return 'Enter a year after 1900.';
      return '';
    }
    return '';
  }

  const auth = {
    GENDERS, checkField,
    current() { return currentProfile; },
    async restore() {
      const revision = authRevision;
      const r = await accountRequest('/api/auth/me');
      if (revision === authRevision && r.ok) currentProfile = r.profile;
      return currentProfile;
    },
    async signIn(email, password) {
      ++authRevision;
      const r = await accountRequest('/api/auth/login', {email, password});
      if (r.ok) currentProfile = r.profile;
      return r;
    },
    async signUp(name, email, password, extra = {}) {
      ++authRevision;
      const r = await accountRequest('/api/auth/register', {name, email, password, ...extra});
      if (r.ok) currentProfile = r.profile;
      return r;
    },
    update(fields) {
      const revision = authRevision;
      profileWrites = profileWrites.then(async () => {
        if (revision !== authRevision) return {ok:false,message:'Your session changed. Please try again.'};
        const r = await accountRequest('/api/profile', fields);
        if (r.ok && revision === authRevision) currentProfile = r.profile;
        return r;
      });
      return profileWrites;
    },
    async signOut() {
      await profileWrites;
      const r = await accountRequest('/api/auth/logout', {});
      if (r.ok) { ++authRevision; currentProfile = null; }
      return r;
    },
  };

  /* City roads analyser: background area jobs (OSM network + imagery + U-Net + change detection). */
  const areas = {
    start: (params) => request('/api/areas/analyse', params),
    job: (id) => request('/api/areas/jobs/' + encodeURIComponent(id)),
    get: (id) => request('/api/areas/' + encodeURIComponent(id)),
    list: () => request('/api/areas').then((r) => r.areas),
    file: (id, name) => '/api/areas/' + encodeURIComponent(id) + '/' + name,
    /** Start (or reuse) an analysis and resolve with its result; onUpdate(job) gets progress. */
    async run(params, onUpdate) {
      let job = await areas.start(params);
      onUpdate && onUpdate(job);
      while (job.state === 'queued' || job.state === 'running') {
        await new Promise((r) => setTimeout(r, 1200));
        job = await areas.job(job.job);
        onUpdate && onUpdate(job);
      }
      if (job.state === 'failed') throw new Error(job.error || 'The analysis failed.');
      return areas.get(job.area);
    },
  };
  const routeAnalysis = (path) => request('/api/route/analysis', { path });
  const liveIncidents = (bbox) => request('/api/live/incidents', { bbox });
  const modelCard = () => request('/api/ml/model');

  SN.data = {
    areas, routeAnalysis, liveIncidents, modelCard,
    HAZARD_TITLES, WALK_KMH,
    getRouteResult, getNearestRoad, reverse, formatAddress, network, request, searchAddress, getHazards, refreshHazards, submitHazard, setHazardStatus, auth,
  };
})();
