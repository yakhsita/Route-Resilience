/* Live location sharing with guardians / loved ones.
   Settings turns it on; contacts come from the signed-in profile. When navigation starts, the server
   creates a private live link (/share/<token>) and the app posts the position as you move. The app
   cannot send messages by itself, so each guardian gets a one-tap WhatsApp or SMS message with the
   link and a Google Maps pin of the current spot. */
(function () {
  'use strict';
  const { data, ui } = SN;
  const { $, icon, toast } = ui;
  const esc = SN.util.esc;
  const UPDATE_MS = 15000;
  const st = { enabled: ui.store.get('shareOnJourney', false), token: null, path: null, last: null, lastSent: 0, starting: false };

  const profile = () => (SN.getProfile ? SN.getProfile() : null);
  const guardians = () => (profile()?.contacts || []).filter((c) => c.phone && c.share !== false);
  const shareUrl = () => st.path ? location.origin + st.path : null;

  /* ---------- Settings ---------- */
  function renderSettings() {
    const el = $('#share-body'); if (!el) return;
    const p = profile(), list = guardians();
    let html = '<p class="hint">Send a live link of where you are, where you are going and when you expect to arrive to the people you choose, while you navigate.</p>';
    if (!p) {
      html += `<div class="notice">${icon('info')}<span><b>Sign in first.</b> Guardians and loved ones are saved in your profile.</span></div>
        <button class="btn primary sm" type="button" data-go-profile>${icon('user')}Sign in and add guardians</button>`;
    } else if (!list.length) {
      html += `<div class="notice">${icon('info')}<span>No guardians with a phone number yet, or none marked <b>Share</b>.</span></div>
        <button class="btn sm" type="button" data-go-profile>${icon('user')}Add guardians in Profile</button>`;
    } else {
      html += `<label class="switch"><span><b>Share my live location when I start navigation</b><small>You still choose who to send it to, one tap each</small></span><input type="checkbox" id="share-toggle" ${st.enabled ? 'checked' : ''}></label>
        <div class="share-list">${list.map((c) => `<div class="share-to"><span><b>${esc(c.name)}</b><small>${esc(c.phone)}</small></span><span class="pill info">Share</span><span></span></div>`).join('')}</div>
        <button class="btn sm ghost" type="button" data-go-profile>Manage guardians</button>
        <p class="hint">The live link opens on phones that can reach this app's server (start it with <code>--host 0.0.0.0</code> on the same Wi-Fi, or deploy it). The Google Maps pin in the message works anywhere. Links end when you stop navigating, or after 3 hours without updates.</p>`;
    }
    el.innerHTML = html;
  }
  $('#share-body').addEventListener('click', (e) => { if (e.target.closest('[data-go-profile]')) SN.showView('profile'); });
  $('#share-body').addEventListener('change', (e) => {
    if (e.target.id !== 'share-toggle') return;
    st.enabled = e.target.checked; ui.store.set('shareOnJourney', st.enabled);
    toast(st.enabled ? 'Live location sharing is on for your next navigation.' : 'Live location sharing is off.');
  });

  /* ---------- during navigation ---------- */
  function here() {
    return new Promise((resolve) => {
      if (!navigator.geolocation) return resolve(null);
      navigator.geolocation.getCurrentPosition((pos) => resolve({ lat: pos.coords.latitude, lon: pos.coords.longitude }), () => resolve(null), { enableHighAccuracy: true, timeout: 8000, maximumAge: 15000 });
    });
  }
  async function start() {
    if (st.token || st.starting || !profile() || !guardians().length) return;
    st.starting = true; renderPrompt();
    const p = st.last || await here();
    if (!p) { st.starting = false; toast('Could not get your location to share.', 'bad'); renderPrompt(); return; }
    try {
      const info = SN.journeyInfo || {};
      const r = await data.request('/api/share/start', { lat: p.lat, lon: p.lon, dest: info.dest, eta: info.eta, mode: info.mode });
      Object.assign(st, { token: r.token, path: r.path, last: p, lastSent: Date.now() });
    } catch (error) { toast(error.message, 'bad'); }
    st.starting = false; renderPrompt();
  }
  async function stop() {
    if (!st.token) return;
    const token = st.token;
    Object.assign(st, { token: null, path: null });
    renderPrompt();
    try { await data.request('/api/share/stop', { token }); } catch { /* the link expires on its own */ }
  }
  async function moved(p) {
    st.last = p;
    if (!st.token || Date.now() - st.lastSent < UPDATE_MS) return;
    st.lastSent = Date.now();
    const info = SN.journeyInfo || {};
    try { await data.request('/api/share/update', { token: st.token, lat: p.lat, lon: p.lon, eta: info.eta, dest: info.dest, mode: info.mode }); }
    catch (error) { if (/ended/.test(error.message)) { Object.assign(st, { token: null, path: null }); renderPrompt(); } }
  }

  function message() {
    const info = SN.journeyInfo || {}, p = st.last;
    return [`${profile()?.name || 'I'}: I'm on my way${info.dest ? ' to ' + info.dest : ''}${info.mode ? ' (' + info.mode.toLowerCase() + ')' : ''}${info.eta ? ', expected around ' + info.eta : ''}.`,
      shareUrl() ? 'Live location: ' + shareUrl() : '', p ? `Current spot: https://maps.google.com/?q=${p.lat.toFixed(6)},${p.lon.toFixed(6)}` : ''].filter(Boolean).join('\n');
  }
  function waNumber(phone) {
    const d = phone.replace(/\D/g, '');
    return d.length === 10 ? '91' + d : d.replace(/^0+/, '');  // Indian numbers without country code
  }
  function renderPrompt() {
    const el = $('#share-prompt'); if (!el) return;
    const list = guardians();
    if (!profile() || !list.length) { el.innerHTML = ''; return; }
    if (!st.token) {
      el.innerHTML = st.starting ? `<div class="share-box"><p class="hint"><span class="spinner" style="display:inline-block;vertical-align:-2px;margin-right:6px"></span>Starting live location…</p></div>`
        : `<button class="btn sm" type="button" data-share-start style="margin-bottom:10px">${icon('locate')}Share live location with guardians</button>`;
      return;
    }
    const text = encodeURIComponent(message());
    el.innerHTML = `<div class="share-box"><div class="sec-head"><h3><span class="live-dot"></span>Sharing live location</h3><button class="btn sm ghost" type="button" data-share-stop>Stop</button></div>
      <div class="share-list">${list.map((c) => `<div class="share-to"><span><b>${esc(c.name)}</b><small>${esc(c.phone)}</small></span>
        <a class="btn sm" href="https://wa.me/${waNumber(c.phone)}?text=${text}" target="_blank" rel="noreferrer">WhatsApp</a>
        <a class="btn sm ghost" href="sms:${esc(c.phone.replace(/[^\d+]/g, ''))}?body=${text}">SMS</a></div>`).join('')}</div>
      <span class="share-link">${esc(shareUrl())}</span></div>`;
  }
  document.addEventListener('click', (e) => {
    if (e.target.closest('[data-share-start]')) start();
    if (e.target.closest('[data-share-stop]')) stop();
  });

  SN.sharing = {
    profileChanged: () => { renderSettings(); renderPrompt(); },
    journeyStarted: () => { if (st.enabled) start(); },
    journeyStopped: stop,
    moved,
    renderPrompt,
  };
  renderSettings();
})();
