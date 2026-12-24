/* City roads analyser: pick any area, then the server downloads its OpenStreetMap roads, runs a
   network-resilience analysis, fetches the oldest and newest sharp Wayback imagery, extracts roads
   from both dates with the trained U-Net and compares them. Everything shown comes from that job's
   result; when a step could not run, the panel says which and why. */
(function () {
  'use strict';
  const { data, ui } = SN;
  const { $, $$, icon, fmtDist, toast, showError, Endpoint, freshLocation } = ui;
  const esc = SN.util.esc;

  const st = {
    point: null, radius: ui.store.get('raRadius', 1000), result: null, job: null, running: false,
    tab: 'overview', layer: 'network', mode: 'swipe', selected: null, showMask: true, model: null, recent: null,
  };
  const HEAT = [[0.45, '#D9483B', 6], [0.2, '#E8893A', 4.5], [0.06, '#F2B84B', 3.2]];
  const CHANGE = {
    newly_visible: ['#16A34A', 'Newly visible', 'seen in the newer image, not in the older one'],
    no_longer_visible: ['#E11D48', 'No longer visible', 'seen in the older image, not in the newer one'],
    visible_both: ['#0E9FB0', 'Visible in both', ''],
    partial: ['#9AA3AE', 'Partly visible', ''],
    not_detected: ['#9AA3AE', 'Not detected', 'under trees or too narrow at this resolution'],
  };
  const SPOF = '#7C3AED';
  const PICKS = [
    ['Koramangala', 12.9352, 77.6245], ['MG Road', 12.9756, 77.6067], ['Jayanagar 4th Block', 12.9299, 77.5838],
    ['Whitefield', 12.9698, 77.7500], ['Attiguppe', 12.9619, 77.5336], ['Hebbal', 13.0358, 77.5970],
  ];

  const map = new SN.Map($('#ra-map'), { label: 'City roads analyser map', onPick: (lat, lon) => { if (!st.running) setPoint({ lat, lon }); } });
  const after = new SN.Map($('#ra-after-map'), { label: 'After map', onPick: (lat, lon) => { if (!st.running) setPoint({ lat, lon }); } });
  map.link(after);
  SN.maps.push(map, after);
  SN.bindBasemap('roads', [map, after]);
  const compare = ui.makeCompare($('#ra-compare'), [map, after]);
  const place = new Endpoint($('#ra-place'), {
    onChange: (ep) => { if (ep.point) setPoint(ep.point, true); },
    onError: (m) => showError($('#ra-error'), m),
    bias: () => st.point || { lat: 12.9716, lon: 77.5946 },
  });

  /* ---------- helpers ---------- */
  const num = (v, d = 0) => v == null ? '—' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: d, minimumFractionDigits: d });
  const pct = (v, d = 0) => v == null ? '—' : num(v * 100, d) + '%';
  const file = (name) => st.result ? data.areas.file(st.result.id, name) + '?v=' + encodeURIComponent(st.result.created) : '';
  function circle(lat, lon, r) {
    const out = [], k = Math.cos(lat * Math.PI / 180);
    for (let i = 0; i <= 72; i++) { const a = i / 72 * 2 * Math.PI; out.push([lat + r * Math.sin(a) / 110574, lon + r * Math.cos(a) / (111320 * k)]); }
    return out;
  }
  function box(b) { return [[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]], [b[0], b[1]]]; }
  function dateText(iso) { return iso ? new Date(iso + 'T00:00:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : '—'; }
  const hasImagery = () => !!st.result?.imagery;
  const hasMasks = () => !!st.result?.segmentation?.available;

  function setPoint(p, fromSearch) {
    st.point = { lat: p.lat, lon: p.lon };
    if (!fromSearch) place.set(p);
    showError($('#ra-error'), '');
    if (st.result && !inside(st.point, st.result.bbox)) { st.result = null; st.selected = null; }
    render(); draw(true);
  }
  const inside = (p, b) => p.lat >= b[0] && p.lat <= b[2] && p.lon >= b[1] && p.lon <= b[3];

  /* ---------- run ---------- */
  $('#ra-form').addEventListener('submit', (e) => { e.preventDefault(); run(); });
  ui.segCtl($('#ra-radius'), String(st.radius), (v) => { st.radius = +v; ui.store.set('raRadius', st.radius); draw(); });
  $('#ra-locate').addEventListener('click', async () => {
    const b = $('#ra-locate'); b.disabled = true;
    try { const p = await freshLocation(); setPoint(p); map.centerOn(p.lat, p.lon, 15); }
    catch (error) { showError($('#ra-error'), error.message); }
    finally { b.disabled = false; }
  });

  async function run(params) {
    const p = params || (st.point && { lat: st.point.lat, lon: st.point.lon, radius_m: st.radius, name: place.point?.label || null });
    if (!p) { showError($('#ra-error'), 'Choose an area first: search a place, use your location, or click the map.'); return; }
    showError($('#ra-error'), '');
    st.running = true; st.selected = null; st.job = { state: 'queued', steps: [] };
    $('#ra-run').classList.add('is-busy'); $('#ra-run').disabled = true; $('#ra-run-label').textContent = 'Analysing…';
    render();
    try {
      st.result = await data.areas.run(p, (job) => { st.job = job; if (st.running) renderProgress(); });
      st.point = { lat: st.result.center[0], lon: st.result.center[1] };
      st.layer = 'network';
      toast(st.job?.cached ? 'Loaded the saved analysis for this area.' : 'Analysis finished.');
      loadRecent();
    } catch (error) {
      showError($('#ra-error'), error.message);
    } finally {
      st.running = false;
      $('#ra-run').classList.remove('is-busy'); $('#ra-run').disabled = false; $('#ra-run-label').textContent = 'Analyse this area';
      render(); draw(true);
    }
  }
  SN.analyser = { run: (p) => { SN.showView('roads'); return run(p); }, open: openArea };

  async function openArea(id) {
    try {
      st.result = await data.areas.get(id);
      st.point = { lat: st.result.center[0], lon: st.result.center[1] };
      st.selected = null; st.layer = 'network';
      place.set({ lat: st.point.lat, lon: st.point.lon }, st.result.name || null);
      render(); draw(true);
    } catch (error) { toast(error.message, 'bad'); }
  }
  async function loadRecent() {
    try { st.recent = await data.areas.list(); } catch { st.recent = []; }
    if (!st.result && !st.running) render();
  }

  /* ---------- panel ---------- */
  $('#ra-tabs').addEventListener('click', (e) => {
    const t = e.target.closest('[data-tab]'); if (!t) return;
    st.tab = t.dataset.tab;
    if (st.tab === 'change' && hasImagery() && st.layer === 'network') { st.layer = hasMasks() ? 'change' : 'imagery'; draw(true); }
    if (st.tab === 'critical' && st.layer !== 'network') { st.layer = 'network'; draw(true); }
    render();
  });

  function stepRow(s) {
    const ic = { done: 'check', failed: 'x', skipped: 'info' }[s.state];
    const bar = s.state === 'running' && s.progress != null ? `<div class="bar"><i style="width:${Math.round(s.progress * 100)}%"></i></div>` : '';
    return `<li class="job-step is-${s.state}"><span class="job-dot">${ic ? icon(ic, 'i i-sm') : s.state === 'running' ? '<span class="spinner"></span>' : ''}</span>
      <div><b>${esc(s.label)}</b>${s.detail ? `<small>${esc(s.detail)}</small>` : ''}${bar}</div></li>`;
  }
  function renderProgress() {
    const steps = st.job?.steps?.length ? st.job.steps : [];
    $('#ra-panel').innerHTML = `<div class="panel-section"><div class="sec-head"><h3>Analysing ${esc(place.input.value || 'this area')}</h3><span class="meta">${st.job?.elapsed_s ? Math.round(st.job.elapsed_s) + ' s' : ''}</span></div>
      <ol class="job-steps">${steps.map(stepRow).join('') || '<li class="job-step is-running"><span class="job-dot"><span class="spinner"></span></span><div><b>Starting</b></div></li>'}</ol>
      <p class="hint">Downloads are cached, so a second run of the same area is quick.</p></div>`;
  }

  function render() {
    $$('#ra-tabs .ptab').forEach((t) => t.setAttribute('aria-selected', String(t.dataset.tab === st.tab)));
    $('#ra-tabs').hidden = !st.result || st.running;
    if (st.running) return renderProgress();
    const el = $('#ra-panel');
    if (!st.result) { el.innerHTML = intro(); return; }
    el.innerHTML = header() + ({ overview, critical, change, model }[st.tab])();
    if (st.tab === 'model' && !st.model) loadModel();
  }

  function intro() {
    const recent = (st.recent || []).slice(0, 6);
    return `<div class="panel-section"><p style="color:var(--text-2)">Pick a place anywhere and the analyser builds its road network from OpenStreetMap, finds the roads that trips depend on, and compares the newest satellite image with the oldest sharp one using the U-Net road model.</p>
      ${st.point ? `<p class="hint" style="margin-top:8px">Selected ${num(st.point.lat, 5)}, ${num(st.point.lon, 5)} · radius ${fmtDist(st.radius)}. Press <b>Analyse this area</b>.</p>` : ''}</div>
      <div class="panel-section"><div class="sec-head"><h3>Try a neighbourhood</h3></div><div class="chips">${PICKS.map(([n, la, lo]) => `<button type="button" class="chip" data-pick="${la},${lo}" data-name="${esc(n)}">${esc(n)}</button>`).join('')}</div></div>
      ${recent.length ? `<div class="panel-section"><div class="sec-head"><h3>Saved analyses</h3><span class="meta">${recent.length}</span></div><ul class="rows" style="margin:0 -16px">${recent.map((r) =>
        `<li class="row clickable" data-open="${esc(r.id)}"><span class="type-ic">${icon('network')}</span><div><div class="row-title">${esc(r.name || num(r.center[0], 4) + ', ' + num(r.center[1], 4))}</div><div class="row-sub">radius ${fmtDist(r.radius_m)} · ${(r.steps_done || []).includes('change') ? 'network + imagery + U-Net' : (r.steps_done || []).includes('imagery') ? 'network + imagery' : 'network'}</div><div class="row-meta">${ui.timeAgo(r.created)}</div></div><span></span></li>`).join('')}</ul></div>` : ''}
      <div class="panel-section"><div class="sec-head"><h3>What runs</h3></div><ol class="job-steps static">
        ${[['Roads', 'OpenStreetMap streets inside the circle'], ['Resilience', '160 sampled trips; the busiest links closed one at a time'], ['Imagery', 'Esri Wayback: newest and oldest sharp capture, real dates'], ['U-Net', 'road mask for both dates'], ['Change', 'co-registered before/after comparison, road by road']].map(([a, b]) => `<li class="job-step is-pending"><span class="job-dot"></span><div><b>${a}</b><small>${b}</small></div></li>`).join('')}</ol></div>`;
  }

  function header() {
    const r = st.result, im = r.imagery;
    return `<div class="panel-section ra-head"><div><b>${esc(r.name || 'Area ' + num(r.center[0], 4) + ', ' + num(r.center[1], 4))}</b>
      <small>radius ${fmtDist(r.radius_m)} · analysed ${ui.timeAgo(r.created)}${im ? ` · imagery ${im.before.captured.slice(0, 4)} → ${im.after.captured.slice(0, 4)}` : ''}</small></div>
      <button class="btn sm ghost" type="button" data-rerun title="Run the analysis again">${icon('detour')}Re-run</button></div>` +
      (r.offline ? `<div class="panel-section"><div class="notice warn">${icon('info')}<span><b>Offline analysis.</b> OpenStreetMap couldn't be downloaded, so this uses ${esc(r.offline.source)}. Re-run when the connection is back for the full street network.</span></div></div>` : '');
  }

  function overview() {
    const s = st.result.network.stats;
    const kpi = (label, value, unit, note, color) => `<div class="kpi" style="--kc:${color || 'var(--line-2)'}"><small>${label}</small><b>${value}${unit ? `<em>${unit}</em>` : ''}</b>${note ? `<span>${note}</span>` : ''}</div>`;
    const robust = s.robustness_pct;
    const verdict = robust >= 99 && s.single_points_of_failure <= 2 ? ['ok', 'Well connected'] : robust >= 95 ? ['warn', 'Some weak links'] : ['bad', 'Fragile'];
    return `<div class="panel-section"><div class="sec-head"><h3>Network resilience</h3><span class="pill ${verdict[0]}">${verdict[1]}</span></div>
      <div class="kpis two">
        ${kpi('Trips still possible', num(robust, robust % 1 ? 1 : 0), '%', `worst single closure: ${esc(s.worst_closure || '—')}`, 'var(--ok)')}
        ${kpi('Detour when it closes', s.worst_mean_detour_pct == null ? '—' : '+' + num(s.worst_mean_detour_pct, 0), s.worst_mean_detour_pct == null ? '' : '%', 'mean for trips that used it', 'var(--warn)')}
        ${kpi('Single points of failure', num(s.single_points_of_failure), '', 'links that cut off ≥ 250 m of road', SPOF)}
        ${kpi('Road network', num(s.road_km, 1), 'km', `${num(s.intersections)} junctions · ${num(s.dead_ends)} dead ends`, 'var(--route)')}
        ${kpi('Junction density', num(s.intersection_density), '/km²', 'higher = more alternative routes')}
        ${kpi('Circuity', num(s.circuity, 2), '×', 'route length ÷ straight line')}
      </div></div>
      <div class="panel-section"><div class="sec-head"><h3>What this means</h3></div><p style="color:var(--text-2)">${esc(readout(s))}</p></div>
      <div class="panel-section"><details class="acc"><summary>How it was computed${icon('chev', 'i i-sm chev')}</summary><div class="acc-body"><p class="hint">${s.trips} trips between random junctions at least 400 m apart, routed by shortest length on the undirected OpenStreetMap street graph (largest connected part). Each of the ${st.result.network.method.closures_tested} most-used links was closed in turn and those trips re-routed. A single point of failure is a link whose loss disconnects at least 250 m of road. Service roads and footpaths are left out.</p><p class="hint" style="margin-top:6px">Roads © OpenStreetMap contributors (ODbL).</p></div></details></div>`;
  }
  function readout(s) {
    const parts = [];
    parts.push(`${s.road_km} km of street with ${s.intersections} junctions (${s.intersection_density} per km²).`);
    if (s.single_points_of_failure) parts.push(`${s.single_points_of_failure} link${s.single_points_of_failure > 1 ? 's are' : ' is'} the only way in or out of part of the network; those are the first places to plan a second access road or keep clear during works.`);
    else parts.push('No link cuts off a sizeable part of the network on its own.');
    if (s.worst_closure) parts.push(`Closing ${s.worst_closure} hurts most: ${s.robustness_pct < 100 ? `${num(100 - s.robustness_pct, 1)}% of sampled trips become impossible and ` : ''}trips that used it get ${num(s.worst_mean_detour_pct, 0)}% longer on average.`);
    return parts.join(' ');
  }

  function critical() {
    const n = st.result.network;
    const rows = n.critical.map((c, i) => `<li class="row clickable${st.selected === c.id ? ' is-selected' : ''}" data-crit="${esc(c.id)}">
      <span class="rank ${i < 3 ? 'hi' : 'mid'}">${i + 1}</span>
      <div><div class="row-title">${esc(c.name)}</div>
      <div class="row-sub">${c.trips_using} of ${n.stats.trips} trips use it${c.segments?.length > 1 ? ` · ${c.segments.length} links` : ''}</div>
      <div class="row-meta">${c.trips_cut_off ? `<b style="color:var(--bad)">${c.trips_cut_off} trips cut off</b> · ` : ''}${c.mean_detour_pct != null ? `detour +${num(c.mean_detour_pct, 0)}% mean, +${num(c.worst_detour_pct, 0)}% worst` : 'no alternative path'}</div></div><span></span></li>`).join('');
    const spof = n.single_points_of_failure.map((s) => `<li class="row clickable" data-spof="${esc(s.id)}"><span class="type-ic" style="color:${SPOF}">${icon('alert')}</span><div><div class="row-title">${esc(s.name)}</div><div class="row-sub">cuts off ${fmtDist(s.cut_off_road_m)} of road, ${s.cut_off_junctions} junctions</div></div><span></span></li>`).join('');
    return `<div class="panel-section"><div class="sec-head"><h3>Busiest links, closure tested</h3><button class="btn sm ghost" type="button" data-csv>${icon('download')}CSV</button></div>
      <p class="hint">Select a road to see the worst-affected trip before and after it closes.</p></div>
      <ul class="rows">${rows || '<li class="row"><div class="hint">No links tested.</div></li>'}</ul>
      <div class="panel-section"><div class="sec-head"><h3>Single points of failure</h3><span class="meta">${n.single_points_of_failure.length}</span></div>${spof ? '' : '<p class="hint">None found: every part of the network has a second way in.</p>'}</div>
      ${spof ? `<ul class="rows">${spof}</ul>` : ''}`;
  }

  function change() {
    const r = st.result;
    if (!r.imagery) return `<div class="panel-section"><div class="notice">${icon('info')}<span>${r.imagery_error
      ? `<b>Satellite imagery couldn't be downloaded</b> (slow or no connection). The network analysis is complete; press <b>Re-run</b> when the connection is better. Areas you pre-download work offline.`
      : 'Imagery was not part of this run.'}</span></div></div>`;
    const im = r.imagery, seg = r.segmentation || {};
    let html = `<div class="panel-section"><div class="sec-head"><h3>Imagery</h3><span class="meta">${esc(im.provider)}</span></div>
      <div class="dates"><div><small>Before</small><b>${dateText(im.before.captured)}</b><span>${esc(im.before.provider || '')} ${esc(im.before.sensor || '')} · ${im.before.resolution_m ?? '—'} m</span></div>
      <div class="arrow">→</div><div><small>After</small><b>${dateText(im.after.captured)}</b><span>${esc(im.after.provider || '')} ${esc(im.after.sensor || '')} · ${im.after.resolution_m ?? '—'} m</span></div></div>
      <p class="hint" style="margin-top:8px">Capture dates come from Esri's imagery metadata at this spot. Exported at zoom ${im.zoom} (${im.pixel_m} m per pixel), ${im.width}×${im.height} px, ${esc(im.crs)}.</p></div>`;
    if (!seg.available) {
      return html + `<div class="panel-section"><div class="notice warn">${icon('info')}<span><b>U-Net step did not run.</b> ${esc(seg.reason || 'No road masks for this area.')}</span></div>
        <p class="hint" style="margin-top:8px">Train the model once (about 15 minutes on a laptop CPU), then re-run this area:</p><code class="code">python -m ml.train</code></div>`;
    }
    const c = r.change, total = Object.values(c.segments).reduce((a, b) => a + b, 0) || 1;
    const agree = seg.agreement_with_osm_after;
    html += `<div class="panel-section"><div class="sec-head"><h3>Road extraction</h3><span class="meta">threshold ${seg.threshold}</span></div>
      <dl class="kv"><dt>Road pixels</dt><dd>${pct(seg.road_fraction.before, 1)} before · ${pct(seg.road_fraction.after, 1)} after</dd>
      <dt>Agreement with OSM</dt><dd>relaxed F1 <b>${num(agree.relaxed.f1, 2)}</b> (precision ${num(agree.relaxed.precision, 2)}, recall ${num(agree.relaxed.recall, 2)}, ±${agree.relaxed.tolerance_m} m) on the newer image</dd>
      <dt>Alignment</dt><dd>before image shifted ${c.registration.shift_m} m (${c.registration.dx_px}, ${c.registration.dy_px} px) to match</dd></dl></div>
      <div class="panel-section"><div class="sec-head"><h3>Road by road</h3><span class="meta">${total} OSM links</span></div>
      ${['visible_both', 'newly_visible', 'no_longer_visible', 'partial', 'not_detected'].map((k) => `<div class="dist-row"><span><i class="sw" style="background:${CHANGE[k][0]}"></i>${CHANGE[k][1]}</span><div class="bar"><i style="width:${(c.segments[k] || 0) / total * 100}%;background:${CHANGE[k][0]}"></i></div><b>${c.segments[k] || 0}</b></div>`).join('')}
      <p class="hint" style="margin-top:8px">${num(c.appeared_m2)} m² of road surface appeared and ${num(c.disappeared_m2)} m² disappeared (blobs over 150 m²).</p></div>`;
    const flagged = c.flagged || [];
    html += `<div class="panel-section"><div class="sec-head"><h3>Changed links to check</h3><span class="meta">${flagged.length}</span></div>${flagged.length ? '' : '<p class="hint">No link over 40 m changed visibility.</p>'}</div>`;
    if (flagged.length) html += `<ul class="rows">${flagged.slice(0, 20).map((f) => `<li class="row clickable" data-flag="${esc(f.id)}"><span class="type-ic" style="color:${CHANGE[f.status][0]}">${icon(f.status === 'newly_visible' ? 'check' : 'alert')}</span><div><div class="row-title">${esc(f.name || 'Unnamed road')}</div><div class="row-sub">${CHANGE[f.status][1]} · ${fmtDist(f.length_m)}</div><div class="row-meta">seen on ${pct(f.before_visible)} of it before, ${pct(f.after_visible)} after</div></div><span></span></li>`).join('')}</ul>`;
    html += `<div class="panel-section"><p class="caveat">${esc(r.caution)} A link can change visibility because of construction, a flyover deck, tree growth, shadows or parked vehicles, so each flag is a lead to check on the ground.</p></div>`;
    return html;
  }

  async function loadModel() {
    try { st.model = await data.modelCard(); } catch (error) { st.model = { error: error.message }; }
    if (st.tab === 'model') render();
  }
  function curve(points) {
    if (!points?.length) return '';
    const W = 280, H = 70, xs = (i) => 6 + i * (W - 12) / Math.max(1, points.length - 1);
    const f1 = points.map((p) => p.val_relaxed_f1), lo = 0, hi = Math.max(0.8, ...f1);
    const y = (v) => H - 6 - (v - lo) / (hi - lo) * (H - 14);
    const d = f1.map((v, i) => (i ? 'L' : 'M') + xs(i).toFixed(1) + ',' + y(v).toFixed(1)).join('');
    const best = f1.indexOf(Math.max(...f1));
    return `<svg class="spark" viewBox="0 0 ${W} ${H}" role="img" aria-label="Validation relaxed F1 by epoch"><path d="${d}" fill="none" stroke="var(--accent)" stroke-width="2"/>
      <circle cx="${xs(best)}" cy="${y(f1[best])}" r="4" fill="var(--accent)"/><text x="${Math.min(W - 60, xs(best) + 6)}" y="${y(f1[best]) - 6}" font-size="11" fill="var(--text-2)">best ${f1[best].toFixed(2)}</text></svg>
      <div class="spark-axis"><span>epoch 1</span><span>validation relaxed F1</span><span>epoch ${points.length}</span></div>`;
  }
  function model() {
    const m = st.model;
    if (!m) return '<div class="panel-section"><div class="skel"><i></i><i></i><i></i></div></div>';
    if (m.error) return `<div class="panel-section"><div class="notice bad">${icon('alert')}<span>${esc(m.error)}</span></div></div>`;
    const rec = m.record, ev = rec?.evaluation, tr = rec?.training;
    let html = `<div class="panel-section"><div class="sec-head"><h3>U-Net road model</h3><span class="pill ${m.checkpoint_exists ? 'ok' : 'warn'}">${m.checkpoint_exists ? 'Trained' : 'Not trained'}</span></div>
      <dl class="kv"><dt>Checkpoint</dt><dd><code>${esc(m.checkpoint)}</code></dd><dt>PyTorch</dt><dd>${m.torch_installed ? 'installed (CPU)' : 'not installed'}</dd>
      ${tr ? `<dt>Architecture</dt><dd>U-Net, 4 levels, 16 base channels (1.8 M parameters), 256 px tiles</dd><dt>Imagery dates</dt><dd>${esc(tr.dates || 'newest only')}</dd><dt>Trained</dt><dd>${tr.epochs} epochs on CPU in ${Math.round(tr.seconds / 60)} min; best epoch ${tr.best_epoch}</dd>` : ''}</dl></div>`;
    if (!m.checkpoint_exists) {
      return html + `<div class="panel-section"><p class="hint">No checkpoint yet. Train it on Bengaluru imagery with OpenStreetMap labels:</p><code class="code">pip install -r requirements-ml.txt
python -m ml.train</code>${rec?.status === 'training' ? `<p class="hint" style="margin-top:8px">Training in progress: epoch ${rec.curve.length} of ${rec.epochs_planned}.</p>${curve(rec.curve)}` : ''}</div>`;
    }
    if (ev) {
      const k = (label, v) => `<div class="kpi"><small>${label}</small><b>${num(v, 2)}</b></div>`;
      const rows = ev.by_date ? Object.entries(ev.by_date) : [['all', ev.mean]];
      html += `<div class="panel-section"><div class="sec-head"><h3>Measured on unseen areas</h3><span class="meta">${esc(ev.measured_on.join(', ').replace(/_/g, ' '))}</span></div>
        <div class="kpis four">${k('Relaxed F1', ev.mean.relaxed_f1)}${k('Precision', ev.mean.relaxed_precision)}${k('Recall', ev.mean.relaxed_recall)}${k('Pixel IoU', ev.mean.pixel_iou)}</div>
        ${rows.length > 1 ? `<table class="mini"><thead><tr><th>Imagery</th><th>Relaxed F1</th><th>Precision</th><th>Recall</th><th>IoU</th></tr></thead><tbody>${rows.map(([d, m]) =>
          `<tr><td>${d === 'newest' ? 'Newest (2026)' : 'Older (2013–16)'}</td><td>${num(m.relaxed_f1, 2)}</td><td>${num(m.relaxed_precision, 2)}</td><td>${num(m.relaxed_recall, 2)}</td><td>${num(m.pixel_iou, 2)}</td></tr>`).join('')}</tbody></table>` : ''}
        <p class="hint" style="margin-top:8px">Relaxed metrics count a pixel as correct within ±${ev.tolerance_m} m (${ev.tolerance_px} px). Labels are OpenStreetMap roads drawn at typical widths, so these numbers measure agreement with OSM, not ground truth. Threshold ${ev.threshold} was chosen on the validation strips, never on the test areas.</p></div>`;
    }
    if (rec?.curve?.length) html += `<div class="panel-section"><div class="sec-head"><h3>Training curve</h3></div>${curve(rec.curve)}</div>`;
    if (tr) html += `<div class="panel-section"><details class="acc"><summary>Training data${icon('chev', 'i i-sm chev')}</summary><div class="acc-body"><dl class="kv">
      <dt>Train areas</dt><dd>${esc(tr.train_areas.join(', ').replace(/_/g, ' '))}</dd><dt>Test areas</dt><dd>${esc(tr.test_areas.join(', ').replace(/_/g, ' '))}</dd>
      <dt>Split</dt><dd>${esc(tr.split)}</dd><dt>Labels</dt><dd>${esc(tr.label_source)}</dd><dt>Imagery</dt><dd>Esri Wayback, zoom 17, ${tr.pixel_m} m/px</dd></dl></div></details></div>`;
    const agree = st.result?.segmentation?.agreement_with_osm_after;
    if (agree) html += `<div class="panel-section"><div class="sec-head"><h3>In this area</h3></div><p class="hint">Agreement with OpenStreetMap on the newer image: relaxed F1 ${num(agree.relaxed.f1, 2)}, pixel IoU ${num(agree.pixel.iou, 2)}.</p></div>`;
    return html;
  }

  $('#ra-panel').addEventListener('click', (e) => {
    const pick = e.target.closest('[data-pick]');
    if (pick) { const [la, lo] = pick.dataset.pick.split(',').map(Number); place.set({ lat: la, lon: lo }, pick.dataset.name + ', Bengaluru'); setPoint({ lat: la, lon: lo }, true); map.centerOn(la, lo, 15); return; }
    const open = e.target.closest('[data-open]');
    if (open) return openArea(open.dataset.open);
    if (e.target.closest('[data-rerun]')) { const r = st.result; return run({ lat: r.center[0], lon: r.center[1], radius_m: r.radius_m, name: r.name, releases: r.releases || undefined }); }
    if (e.target.closest('[data-csv]')) return exportCsv();
    const crit = e.target.closest('[data-crit]');
    if (crit) { st.selected = st.selected === crit.dataset.crit ? null : crit.dataset.crit; st.layer = 'network'; render(); draw(true); return; }
    const spof = e.target.closest('[data-spof]');
    if (spof) { const s = st.result.network.single_points_of_failure.find((x) => x.id === spof.dataset.spof); if (s) { st.selected = null; st.layer = 'network'; draw(); map.fit(true, s.coords); } return; }
    const flag = e.target.closest('[data-flag]');
    if (flag) { const f = st.result.change.flagged.find((x) => x.id === flag.dataset.flag); if (f) { st.layer = 'change'; draw(); map.fit(true, f.coords); } }
  });

  function exportCsv() {
    const n = st.result.network, rows = [['rank', 'road', 'trips_using', 'trips_cut_off', 'mean_detour_pct', 'worst_detour_pct', 'links']];
    n.critical.forEach((c, i) => rows.push([i + 1, c.name, c.trips_using, c.trips_cut_off, c.mean_detour_pct ?? '', c.worst_detour_pct ?? '', c.segments?.length || 1]));
    const csv = rows.map((r) => r.map((v) => /[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : v).join(',')).join('\n');
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
    a.download = `critical-roads-${st.result.id}.csv`; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  /* ---------- map ---------- */
  const layerCtl = ui.segCtl($('#ra-layer'), st.layer, (v) => {
    if (v !== 'network' && !hasImagery()) { toast(st.result ? 'This run has no imagery. Re-run the area.' : 'Analyse an area first.', 'bad'); layerCtl.set(st.layer); return; }
    if (v === 'change' && !hasMasks()) { toast('Change needs the U-Net masks. Train the model, then re-run this area.', 'bad'); layerCtl.set(st.layer); return; }
    st.layer = v; if (v !== 'network') st.selected = null; draw(true);
  });
  ui.segCtl($('#ra-viewmode'), st.mode, (v) => { st.mode = v; draw(); });
  $('#ra-mask').addEventListener('click', () => { st.showMask = !st.showMask; $('#ra-mask').setAttribute('aria-pressed', String(st.showMask)); draw(); });

  function syncControls() {
    $$('#ra-layer button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.v === st.layer)));
    $$('#ra-viewmode button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.v === st.mode)));
    $('#ra-viewmode').hidden = st.layer !== 'imagery';
    $('#ra-mask').hidden = !(hasMasks() && st.layer === 'imagery');
    $('#ra-layer').hidden = !st.result;
  }

  function key(items) {
    const k = $('#ra-key');
    k.hidden = !items.length;
    k.innerHTML = items.map(([color, label, dash]) => `<span class="lg"><i style="background:${dash ? 'none' : color};border-top:${dash ? `3px dashed ${color}` : '0'};height:${dash ? 0 : 4}px"></i>${esc(label)}</span>`).join('');
  }
  function tag(which, title, sub) { const t = $(which); t.querySelector('b').textContent = title; t.querySelector('span').textContent = sub || ''; }

  function draw(refit) {
    syncControls();
    const r = st.result, preview = st.point && !st.running ? { path: circle(st.point.lat, st.point.lon, r && inside(st.point, r.bbox) ? r.radius_m : st.radius), color: SN.colors.accent, width: 2, dash: '6 6', opacity: 0.9 } : null;
    const pin = st.point ? { lat: st.point.lat, lon: st.point.lon } : null;
    map.extraRasters = []; after.extraRasters = [];
    let mode = 'single';
    if (!r) {
      map.scene = { lines: preview ? [preview] : [], pin, legend: [] };
      key([]);
      if (refit && st.point) map.fit(true, preview.path);
    } else if (st.layer === 'network') {
      const n = r.network, sel = n.critical.find((c) => c.id === st.selected);
      const lines = [];
      n.roads.forEach((road) => {
        const h = HEAT.find(([t]) => road.usage >= t);
        if (h) lines.push({ path: road.coords, color: h[1], width: h[2], opacity: 0.9, tip: `<b>${esc(road.name || 'Unnamed road')}</b><br>used by ${Math.round(road.usage * 100)}% of the busiest link's trips` });
      });
      n.single_points_of_failure.forEach((s) => lines.push({ path: s.coords, color: SPOF, width: 5, dash: '8 5', cased: true, tip: `<b>Single point of failure</b><br>${esc(s.name)}: cuts off ${fmtDist(s.cut_off_road_m)} of road` }));
      const crit = n.critical.map((c, i) => ({ rank: i + 1, name: c.name, paths: c.segments || [c.coords], mid: SN.geo.pathMid(c.coords), selected: c.id === st.selected,
        tip: `${c.trips_using} trips · detour +${num(c.mean_detour_pct, 0)}%`, id: c.id }));
      const roads = n.roads.filter((x) => x.usage < 0.06).map((x) => x.coords);
      if (sel?.example?.after) {
        mode = 'split';
        const closures = (sel.segments || [sel.coords]).map((p) => ({ path: p, label: sel.name + ' closed' }));
        map.scene = { roads, route: { path: sel.example.before }, closures: closures.map((c) => ({ ...c, dashed: true, marker: false })), start: pt(sel.example.before[0]), end: pt(sel.example.before.at(-1)), legend: [['route', 'Shortest trip'], ['closed', 'Link to close']] };
        after.scene = { roads, route: { path: sel.example.after, kind: 'new' }, ghost: { path: sel.example.before }, closures, start: pt(sel.example.before[0]), end: pt(sel.example.before.at(-1)), legend: [['new', 'Detour'], ['closed', 'Closed']] };
        tag('#ra-tag-before', 'Before', `${fmtDist(sel.example.before_m)} trip`);
        tag('#ra-tag-after', sel.name + ' closed', `${fmtDist(sel.example.after_m)} · +${num((sel.example.after_m / sel.example.before_m - 1) * 100, 0)}%`);
        if (refit) requestAnimationFrame(() => { map._resize(); after._resize(); map.fit(true, [...sel.example.before, ...sel.example.after]); });
      } else {
        map.scene = { roads, lines, critical: crit, legend: [] };
        if (refit) map.fit(true, box(r.bbox));
      }
      key(sel?.example?.after ? [] : [[HEAT[0][1], 'Busiest links'], [HEAT[2][1], 'Busy'], [SPOF, 'Single point of failure', true]]);
    } else if (st.layer === 'imagery') {
      mode = st.mode;
      const b = r.imagery.bounds_wgs84;
      map.extraRasters = [{ id: 'ra-before', url: file('before.jpg'), bounds: b, opacity: 1 }, ...(hasMasks() && st.showMask ? [{ id: 'ra-mask-b', url: file('mask_before.png'), bounds: b, opacity: 0.8, pixelated: true, cls: 'mask' }] : [])];
      after.extraRasters = [{ id: 'ra-after', url: file('after.jpg'), bounds: b, opacity: 1 }, ...(hasMasks() && st.showMask ? [{ id: 'ra-mask-a', url: file('mask_after.png'), bounds: b, opacity: 0.8, pixelated: true, cls: 'mask' }] : [])];
      map.scene = { legend: [] }; after.scene = { legend: [] };
      tag('#ra-tag-before', 'Before', dateText(r.imagery.before.captured));
      tag('#ra-tag-after', 'After', dateText(r.imagery.after.captured));
      key(hasMasks() && st.showMask ? [['rgb(190,190,190)', 'Predicted road (U-Net)']] : []);
      if (refit) requestAnimationFrame(() => { map._resize(); after._resize(); map.fit(false, box(r.bbox)); });
    } else {
      const b = r.imagery.bounds_wgs84;
      map.extraRasters = [{ id: 'ra-after-dim', url: file('after.jpg'), bounds: b, opacity: 0.6 }, { id: 'ra-change', url: file('change.png'), bounds: b, opacity: 0.55, pixelated: true }];
      const lines = r.network.roads.filter((x) => x.change && x.change !== 'partial').map((x) => {
        const [color, label] = CHANGE[x.change];
        const quiet = x.change === 'visible_both' || x.change === 'not_detected';
        return { path: x.coords, color, width: quiet ? 2 : 5, opacity: quiet ? 0.55 : 1, dash: x.change === 'not_detected' ? '3 5' : null, cased: !quiet,
          tip: `<b>${esc(x.name || 'Unnamed road')}</b><br>${label}: seen on ${pct(x.before_visible)} before, ${pct(x.after_visible)} after` };
      });
      map.scene = { lines, legend: [] };
      key([[CHANGE.newly_visible[0], 'Road newly visible'], [CHANGE.no_longer_visible[0], 'No longer visible'], [CHANGE.visible_both[0], 'Visible in both'], [CHANGE.not_detected[0], 'Not detected', true]]);
      if (refit) map.fit(true, box(r.bbox));
    }
    compare.mode(mode === 'single' ? null : mode);
    $('#ra-compare').classList.toggle('is-single', mode === 'single');
    map.draw(); after.draw();
  }
  const pt = (p) => p && { lat: p[0], lon: p[1] };
  map.opts.onCritical = (road) => { st.selected = road.id; st.tab = 'critical'; render(); draw(true); };

  SN.onShow.roads = () => requestAnimationFrame(() => {
    map._resize(); after._resize();
    if (!st.recent) loadRecent();
    if (!st.point && !st.result) map.centerOn(12.9716, 77.5946, 13);
    render(); draw();
  });
})();
