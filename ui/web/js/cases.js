/* Case studies: real road disruptions (Bengaluru works, the 2024 Kathmandu Valley flood) seen on
   dated satellite imagery, with the reroute computed live on that area's road graph. Imagery capture
   dates come from the Esri World Imagery metadata service for each release at these locations. */
(function () {
  'use strict';
  const { data, ui } = SN;
  const { $, fmtDist, icon, toast } = ui;
  const esc = SN.util.esc;

  /* default imagery pair (Bengaluru cases); a case may carry its own `imagery` */
  const IMAGERY = {
    before: { release: 20365, date: '5 Feb 2016', source: 'DigitalGlobe, 0.46 m' },
    after: { release: 43291, date: '8 Jan 2026', source: 'Vantor, 0.5 m' },
  };

  const CASES = [
    {
      id: 'mvr',
      title: 'Ejipura flyover works on Mahayogi Vemana Road',
      kind: ['Construction', 'warn'],
      place: 'Mahayogi Vemana Road, Koramangala 3rd Block, Bengaluru 560034',
      summary: 'The elevated corridor from Sony World Junction to Kendriya Sadan runs above this road. Piers and barricades have narrowed the carriageway since work began in 2017.',
      road: 'Mahayogi Vemana Road', bbox: [12.927, 77.619, 12.936, 77.6265],
      from: { lat: 12.93705, lon: 77.62695, label: 'Sony World Junction' },
      to: { lat: 12.92530, lon: 77.61850, label: 'Kendriya Sadan' },
      timeline: [['2016', 'Road at grade, no structure (imagery 5 Feb 2016)'], ['2017', 'Flyover work begins, target 2019'], ['2019–2025', 'Repeated delays: land acquisition, contractor disputes'], ['Jan 2026', 'Deck visible along the road (imagery 8 Jan 2026)']],
      model: 'Modelled as fully unusable between Sony World Junction and St John’s, both directions. In practice some lanes stay open, so this is the worst case.',
      sources: [['Citizen Matters: elevated road from Sony World to Kendriya Sadan', 'https://citizenmatters.in/articles/elevated-road-from-sony-world-to-kendriya-sadan-to-be-built-soon'],
        ['The News Minute: delays and disputes on the Ejipura flyover', 'https://www.thenewsminute.com/karnataka/delays-debt-disputes-inside-the-saga-of-bengalurus-ejipura-flyover']],
    },
    {
      id: 'irr',
      title: 'Inner Ring Road deck at Sony World Junction',
      kind: ['Construction', 'warn'],
      place: 'Inner Ring Road, Ejipura, Bengaluru 560047',
      summary: 'East of Sony World Junction the same corridor lifts over Inner Ring Road toward Ejipura. Compare the open junction in 2016 with the deck crossing it in 2026.',
      road: 'Inner Ring Road', bbox: [12.9374, 77.6272, 12.9395, 77.6325],
      from: { lat: 12.93520, lon: 77.62450, label: 'Koramangala 4th Block' },
      to: { lat: 12.93980, lon: 77.63350, label: 'Ejipura' },
      timeline: [['2016', 'Open signalised junction (imagery 5 Feb 2016)'], ['2017 onward', 'Pier work in the median'], ['Jan 2026', 'Deck spans the junction (imagery 8 Jan 2026)']],
      model: 'Modelled as the at-grade Inner Ring Road being unusable during deck work, both directions, from the junction to Ejipura.',
      sources: [['Deccan Herald: half-built Ejipura flyover', 'https://www.deccanherald.com/india/karnataka/bengaluru/half-built-much-delayed-ejipura-flyover-to-open-only-in-2022-969706.html'],
        ['The News Minute: Koramangala residents protest delays', 'https://www.thenewsminute.com/amp/story/karnataka/residents-bengaluru-s-koramangala-protest-demanding-completion-ejipura-flyover-172606']],
    },
    {
      id: 'nakkhu',
      title: 'Nakkhu river flood, Kathmandu Valley, Sept 2024',
      kind: ['Flood · recorded', 'bad'],
      place: 'Nakkhu Khola Corridor Marg, Nakkhudol, Lalitpur-14, Nepal',
      summary: 'On 27–28 September 2024 record rain over the Kathmandu Valley pushed the Nakkhu river over its banks. The corridor road along the river went under water and mud, and houses beside it became uninhabitable.',
      road: 'Nakkhu Khola Corridor Marg', bbox: [27.641, 85.305, 27.664, 85.315], region: 'nakkhu', flood: true, floodWhen: 'Flooded 28 Sep 2024',
      from: { lat: 27.66000, lon: 85.30850, label: 'Naya Nagar, Dibya Nagar Marg (Lalitpur-13)' },
      to: { lat: 27.64500, lon: 85.31120, label: 'Kantipur Colony (Lalitpur-14)' },
      imagery: {
        before: { release: 20337, date: '13 Jan 2024', source: 'Maxar WorldView-2, 0.5 m' },
        after: { release: 25285, date: '5 Feb 2025', source: 'Maxar Legion, 0.34 m' },
      },
      timeline: [['Jan 2024', 'Corridor road and riverbanks before the flood (imagery 13 Jan 2024)'], ['27–28 Sep 2024', 'Record rain; the Nakkhu, Bagmati, Karmanasha and Godavari rivers flood Nakkhu, Balkumari and Gwarko in Lalitpur'], ['Oct 2024', 'Streets in Nakkhu and Bagdol still clogged with mud; residents clear debris by hand'], ['Feb 2025', 'First post-flood satellite image (5 Feb 2025)']],
      model: 'Modelled as the whole Nakkhu Khola Corridor Marg impassable in both directions, as on the days of the flood. The teal patches mark the flooded road. The 2025 image was taken four months later, so it shows the aftermath (scoured banks, cleared debris), not standing water. The U-Net was trained on Bengaluru imagery; here it agrees less with OpenStreetMap (relaxed F1 about 0.39), so treat its visibility figures as weak evidence.',
      sources: [['Ratopati: Nakkhu Corridor area left in ruins after floods', 'https://english.ratopati.com/story/35145'],
        ['Kathmandu Post: life a struggle for Nakkhu flood victims as mud clogs streets', 'https://kathmandupost.com/national/2024/10/04/life-a-struggle-for-nakkhu-flood-victims-as-mud-clogs-streets'],
        ['Kathmandu Post: swollen rivers inundate settlements in Kathmandu Valley', 'https://kathmandupost.com/visual-stories/2024/09/28/swollen-rivers-inundate-settlements-in-kathmandu-valley'],
        ['Onlinekhabar: Nakkhu flood devastates settlements ahead of festive season', 'https://english.onlinekhabar.com/nakkhu-flood-devastates-settlements-ahead-of-festive-season.html']],
    },
  ];

  const imgOf = (c) => c?.imagery || IMAGERY;

  let selected = null, basemap = 'imagery', reqId = 0, lastRoute = null;
  /* U-Net road extraction per case, on the same two Wayback releases the maps show */
  const ml = {};
  const caseArea = (c) => ({ lat: +((c.bbox[0] + c.bbox[2]) / 2).toFixed(5), lon: +((c.bbox[1] + c.bbox[3]) / 2).toFixed(5),
    radius_m: 600, name: c.title, releases: [imgOf(c).before.release, imgOf(c).after.release] });
  function roadVisibility(result, name) {
    let b = 0, a = 0, len = 0;
    (result.network?.roads || []).forEach((r) => {
      if (r.name !== name || r.before_visible == null) return;
      b += r.before_visible * r.length_m; a += r.after_visible * r.length_m; len += r.length_m;
    });
    return len ? { before: b / len, after: a / len, length_m: len } : null;
  }
  function applyMasks() {
    const m = selected && ml[selected.id], r = m?.result;
    const on = !!(r?.segmentation?.available && m.show && basemap === 'imagery');
    const b = r?.imagery?.bounds_wgs84;
    beforeMap.extraRasters = on ? [{ id: 'case-mask-b', url: data.areas.file(r.id, 'mask_before_raw.png'), bounds: b, opacity: 0.8, pixelated: true, cls: 'mask' }] : [];
    afterMap.extraRasters = on ? [{ id: 'case-mask-a', url: data.areas.file(r.id, 'mask_after.png'), bounds: b, opacity: 0.8, pixelated: true, cls: 'mask' }] : [];
    beforeMap.draw(); afterMap.draw();
  }
  function mlSection(c) {
    const m = ml[c.id];
    let html = `<div class="panel-section"><div class="sec-head"><h3>Road extraction (U-Net)</h3><span class="meta">${imgOf(c).before.date.slice(-4)} vs ${imgOf(c).after.date.slice(-4)} imagery</span></div>`;
    if (!m) return html + `<p class="hint">Run the trained U-Net on both images of this site to see where it finds road surface, and whether ${esc(c.road)} is still visible from above.</p><div class="ep-actions"><button class="btn sm" type="button" data-extract>${icon('ai')}Extract roads here</button></div></div>`;
    if (m.job) {
      const step = m.job.steps?.find((s) => s.state === 'running');
      return html + `<p class="hint"><span class="spinner" style="display:inline-block;vertical-align:-2px;margin-right:6px"></span>${esc(step ? step.label + (step.detail ? ': ' + step.detail : '') : 'Starting…')}</p></div>`;
    }
    if (m.error) return html + `<div class="notice bad">${icon('alert')}<span>${esc(m.error)}</span></div><div class="ep-actions"><button class="btn sm" type="button" data-extract>Try again</button></div></div>`;
    const r = m.result, seg = r.segmentation;
    if (!seg?.available) return html + `<div class="notice warn">${icon('info')}<span>${esc(seg?.reason || 'The U-Net step did not run.')}</span></div></div>`;
    const v = roadVisibility(r, c.road);
    const p = (x) => Math.round(x * 100) + '%';
    html += `<label class="layer-row"><span style="display:flex;gap:10px;align-items:center"><input type="checkbox" data-mask ${m.show ? 'checked' : ''}> Show predicted road mask</span><span class="lg"><i class="ml-mask-lg"></i></span></label>`;
    const yr = (d) => d.slice(-4);
    if (v) html += `<div class="vis-meter"><span>${esc(c.road)} seen in ${imgOf(c).before.date.slice(-4)}</span><b>${p(v.before)}</b><div class="bar" style="grid-column:1/-1"><i style="width:${v.before * 100}%;opacity:.55"></i></div>
      <span>seen in ${imgOf(c).after.date.slice(-4)}</span><b>${p(v.after)}</b><div class="bar" style="grid-column:1/-1"><i style="width:${v.after * 100}%"></i></div></div>
      <p class="hint">Share of ${esc(c.road)} (${fmtDist(v.length_m)} of OSM centreline in this area) where the model finds road pixels.${v.before - v.after > 0.15 ? ` The road is much less visible in ${yr(imgOf(c).after.date)}, consistent with ${c.flood ? 'flood damage or debris' : 'a structure or works'} covering it, but this is an observation of pixels, not a closure.` : ''}</p>`;
    else html += `<p class="hint">${esc(c.road)} is not inside the analysed circle.</p>`;
    const ch = r.change.segments;
    html += `<p class="hint">Across the site: ${ch.no_longer_visible} links no longer visible, ${ch.newly_visible} newly visible. Agreement with OSM (${yr(imgOf(c).after.date)}, relaxed F1): ${seg.agreement_with_osm_after.relaxed.f1.toFixed(2)}.</p>
      <div class="ep-actions"><button class="btn sm ghost" type="button" data-open-analyser>${icon('network')}Open in City roads analyser</button></div></div>`;
    return html;
  }
  async function extract(c) {
    ml[c.id] = { job: { steps: [] }, show: true };
    rerender(c);
    try {
      const result = await data.areas.run(caseArea(c), (job) => { ml[c.id].job = job; if (selected?.id === c.id) rerender(c); });
      ml[c.id] = { result, show: true };
    } catch (error) { ml[c.id] = { error: error.message }; }
    if (selected?.id === c.id) { rerender(c); applyMasks(); }
  }
  const rerender = (c) => { if (selected?.id === c.id) renderDetail(c, lastRoute); };
  const beforeMap = new SN.Map($('#case-map'), { label: 'Before: original route on earlier imagery' });
  const afterMap = new SN.Map($('#case-after-map'), { label: 'After: reroute on recent imagery' });
  beforeMap.fixedBasemap = afterMap.fixedBasemap = true;
  beforeMap.link(afterMap);
  SN.maps.push(beforeMap, afterMap);

  function applyBasemap() {
    if (basemap === 'imagery') {
      const img = imgOf(selected);
      beforeMap.setBasemap({ wayback: img.before.release });
      afterMap.setBasemap({ wayback: img.after.release });
      $('#case-before-date').textContent = 'imagery ' + img.before.date;
      $('#case-after-date').textContent = 'imagery ' + img.after.date;
    } else {
      beforeMap.setBasemap('streets'); afterMap.setBasemap('streets');
      $('#case-before-date').textContent = 'original route';
      $('#case-after-date').textContent = 'rerouted';
    }
  }
  ui.segCtl($('#case-layer'), basemap, (v) => { basemap = v; applyBasemap(); applyMasks(); });
  /* same id rule as core.area_analysis.area_id, so a saved extraction loads without re-running */
  const areaKey = (c) => { const a = caseArea(c); const f = (v) => v.toFixed(4).replace('-', 'm'); return `${f(a.lat)}_${f(a.lon)}_${a.radius_m}_r${a.releases[0]}-${a.releases[1]}`; };
  const compare = ui.makeCompare($('#case-compare'), [beforeMap, afterMap]);
  ui.segCtl($('#case-viewmode'), 'split', (v) => compare.mode(v));
  SN.cases = { CASES, IMAGERY, select: (id) => select(id) };

  function renderList() {
    $('#case-list').innerHTML = CASES.map((c) => `<div class="case-card" role="option" tabindex="0" aria-selected="${selected?.id === c.id}" data-case="${c.id}">
      <div class="case-tags"><span class="pill ${c.kind[1]}">${c.kind[0]}</span></div>
      <h3>${esc(c.title)}</h3><p>${esc(c.place)}</p></div>`).join('');
  }
  $('#case-list').addEventListener('click', (e) => { const c = e.target.closest('[data-case]'); if (c) select(c.dataset.case); });
  $('#case-list').addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { const c = e.target.closest('[data-case]'); if (c) { e.preventDefault(); select(c.dataset.case); } } });

  function renderDetail(c, r, err) {
    let html = `<div class="panel-section"><p style="color:var(--text-2)">${esc(c.summary)}</p></div>`;
    html += '<div class="panel-section"><div class="sec-head"><h3>Impact on the trip</h3><span class="meta">' + esc(c.from.label) + ' → ' + esc(c.to.label) + '</span></div>';
    if (err) html += `<div class="notice bad">${icon('alert')}<span>${esc(err)}</span></div>`;
    else if (!r) html += '<div class="skel"><i></i><i></i></div>';
    else {
      const d = r.detour_percent;
      html += `<div class="stats"><div><small>Before</small><b>${fmtDist(r.original_distance_m)}</b></div><div><small>After</small><b class="up">${r.reachable ? fmtDist(r.alternative_distance_m) : 'No path'}</b></div><div><small>Detour</small><b class="up">${r.reachable && d != null ? '+' + d.toFixed(0) + '%' : '—'}</b></div></div>`;
      const via = [...new Set((r.alternative_geometry.features || []).map((f) => f.properties.road_name).filter((n) => n && n !== 'Unnamed road' && n !== c.road))].slice(0, 3);
      if (via.length) html += `<p class="hint">Rerouted via ${esc(via.join(', '))}.</p>`;
    }
    html += '</div>';
    html += mlSection(c);
    html += `<div class="panel-section"><div class="sec-head"><h3>Timeline</h3></div><ul class="timeline">${c.timeline.map(([w, t]) => `<li><b>${esc(w)}</b><span>${esc(t)}</span></li>`).join('')}</ul></div>`;
    html += `<div class="panel-section"><div class="sec-head"><h3>How it is modelled</h3></div><p class="caveat">${esc(c.model)} Routes are shortest paths on the OpenStreetMap road graph; they are not recorded traffic diversions. Imagery: Esri World Imagery Wayback, ${imgOf(c).before.date} (${imgOf(c).before.source}) and ${imgOf(c).after.date} (${imgOf(c).after.source}). The two scenes are not perfectly co-registered, so buildings can look slightly shifted.</p></div>`;
    if (c.sources.length) html += `<div class="panel-section"><div class="sec-head"><h3>Sources</h3></div><div class="sources">${c.sources.map(([t, u]) => `<a href="${esc(u)}" target="_blank" rel="noreferrer">${esc(t)} ↗</a>`).join('')}</div></div>`;
    $('#case-detail').innerHTML = html;
  }
  $('#case-detail').addEventListener('click', (e) => {
    if (!selected) return;
    if (e.target.closest('[data-extract]')) extract(selected);
    if (e.target.closest('[data-open-analyser]') && ml[selected.id]?.result) SN.analyser.open(ml[selected.id].result.id).then(() => SN.showView('roads'));
  });
  $('#case-detail').addEventListener('change', (e) => {
    if (e.target.matches('[data-mask]') && selected && ml[selected.id]) { ml[selected.id].show = e.target.checked; applyMasks(); }
  });

  async function select(id) {
    const c = CASES.find((x) => x.id === id);
    if (!c) return;
    selected = c; renderList(); lastRoute = null;
    applyBasemap();
    renderDetail(c, null);
    applyMasks();
    if (!ml[c.id]) data.areas.list().then((list) => list.some((a) => a.id === areaKey(c)) ? data.areas.get(areaKey(c)) : null)
      .then((result) => { if (result?.segmentation && !ml[c.id]) { ml[c.id] = { result, show: true }; rerender(c); applyMasks(); } }).catch(() => {});
    const id0 = ++reqId;
    const ends = { start: c.from, end: c.to };
    beforeMap.scene = { ...ends, legend: [] }; afterMap.scene = { ...ends, legend: [] };
    requestAnimationFrame(() => { beforeMap._resize(); afterMap._resize(); beforeMap.fit(false, [[c.from.lat, c.from.lon], [c.to.lat, c.to.lon]]); });
    try {
      const road = await data.network.roadEdges(c.road, c.bbox, c.region);
      const edges = road.edges.map((e) => ({ u: e.u, v: e.v, key: e.key }));
      const r = await data.network.route(c.from, c.to, edges, c.region);
      if (id0 !== reqId) return;
      const join = (fc) => SN.geo.featuresToPaths(fc).reduce((acc, p) => acc.concat(acc.length ? p.slice(1) : p), []);
      const orig = join(r.original_geometry), alt = join(r.alternative_geometry);
      // one closure line per distinct carriageway stretch; mark only the midpoint of the longest
      const closurePaths = road.edges.map((e) => SN.geo.fromLonLat(e.geometry));
      const longest = closurePaths.reduce((a, p) => (p.length > a.length ? p : a), []);
      const flood = !!c.flood;  // flooding: draw standing water, not a red closure line
      const closures = closurePaths.map((p) => ({ path: p, flood, marker: p === longest, label: c.road + (flood ? ' flooded' : ' unusable') }));
      beforeMap.scene = { ...ends, route: { path: orig }, closures: closurePaths.map((p) => ({ path: p, flood, marker: false, dashed: true })),
        legend: [['route', 'Original route'], flood ? ['flood', c.floodWhen || 'Will flood'] : ['closed', 'Under works']] };
      afterMap.scene = { ...ends, route: r.reachable ? { path: alt, kind: 'new' } : null, ghost: { path: orig }, closures,
        legend: [['new', 'Reroute'], flood ? ['flood', 'Flooded'] : ['closed', 'Unusable']] };
      beforeMap.draw(); afterMap.draw();
      beforeMap.fit(true, [...orig, ...alt]);
      lastRoute = r;
      renderDetail(c, r);
      applyMasks();
    } catch (e) {
      if (id0 !== reqId) return;
      renderDetail(c, null, e.message);
    }
  }

  SN.onShow.cases = () => requestAnimationFrame(() => {
    beforeMap._resize(); afterMap._resize();
    applyBasemap();
    if (!selected) select(CASES[0].id); else { beforeMap.draw(); afterMap.draw(); }
  });
  renderList();
})();
