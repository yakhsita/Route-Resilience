(function () {
  'use strict';

  const $ = (selector) => document.querySelector(selector);
  const state = {
    mode: 'start',
    start: null,
    destination: null,
    network: null,
    result: null,
    plannedRoute: null,
    selectedRoad: null,
    closureGroups: [],
  };
  let routeRequestId = 0;
  const map = new SN.Map($('#simulation-map'), {
    mode: 'simulation',
    label: 'Directed road closure simulator',
    onPick: pickMapLocation,
  });
  map.scene = { roads: null, closedEdges: [] };

  async function request(url, payload) {
    const response = await fetch(url, payload === undefined ? {} : {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const body = await response.json();
    if (!response.ok) throw new Error(body.error || 'Request failed. Please retry.');
    return body;
  }

  function showError(message) {
    const error = $('#sim-error');
    error.textContent = message;
    error.hidden = false;
  }

  function clearError() {
    const error = $('#sim-error');
    error.textContent = '';
    error.hidden = true;
  }

  function formatPoint(point) {
    return point ? point.lat.toFixed(5) + ', ' + point.lon.toFixed(5) : 'Tap the map';
  }

  function formatDistance(meters) {
    return meters == null ? '—' : (meters / 1000).toFixed(2) + ' km';
  }

  function allClosedEdges(groups) {
    return groups.reduce((edges, group) => edges.concat(group.edges), []);
  }

  function syncMap() {
    map.scene.start = state.start;
    map.scene.end = state.destination;
    map.scene.roads = state.network?.roads || null;
    map.scene.simulationResult = state.result;
    map.scene.plannedRoute = state.plannedRoute;
    map.scene.closedEdges = allClosedEdges(state.closureGroups);
    map.scene.selectedRoad = state.selectedRoad;
    map.draw();
  }

  function render() {
    $('#sim-start-value').textContent = formatPoint(state.start);
    $('#sim-destination-value').textContent = formatPoint(state.destination);
    const selected = state.selectedRoad;
    $('#sim-selection').hidden = !selected;
    if (selected) {
      $('#sim-road-name').textContent = selected.road_name || 'Unnamed road';
      $('#sim-road-id').textContent = selected.segment_id;
      $('#sim-road-direction').textContent =
        selected.direction + ' · ' + Number(selected.length_m || 0).toFixed(1) + ' m';
      $('#sim-direction-field').hidden = !selected.reverse_edges.length;
      $('#sim-direction').value = 'one';
    }

    const result = state.result;
    $('#sim-result').hidden = !result;
    if (result) {
      $('#sim-original-distance').textContent = formatDistance(result.original_distance_m);
      $('#sim-alternative-distance').textContent =
        result.reachable ? formatDistance(result.alternative_distance_m) : 'Unreachable';
      const detour = result.detour_percent;
      $('#sim-detour').textContent =
        detour == null ? '—' : (detour > 0 ? '+' : '') + detour.toFixed(1) + '%';
      $('#sim-unreachable').hidden = result.reachable;
      const list = $('#sim-closures');
      list.replaceChildren();
      state.closureGroups.forEach((group, index) => {
        const item = document.createElement('li');
        const label = document.createElement('span');
        label.textContent = group.label;
        const undo = document.createElement('button');
        undo.type = 'button';
        undo.className = 'btn ghost';
        undo.textContent = 'Undo';
        undo.setAttribute('aria-label', 'Undo closure on ' + group.label);
        undo.addEventListener('click', () => undoClosure(index));
        item.append(label, undo);
        list.append(item);
      });
    }
    syncMap();
  }

  async function calculateRoute() {
    clearError();
    if (!state.start || !state.destination) {
      showError('Set both the start and destination by clicking the map.');
      return;
    }
    const button = $('#sim-calculate');
    const requestId = ++routeRequestId;
    const start = state.start;
    const destination = state.destination;
    const closedEdges = allClosedEdges(state.closureGroups);
    button.disabled = true;
    try {
      const result = await request('/api/simulation/route', {
        start,
        destination,
        closed_edges: closedEdges,
      });
      if (requestId !== routeRequestId) return false;
      state.result = result;
      render();
      return true;
    } catch (error) {
      if (requestId !== routeRequestId) return false;
      showError(error.message);
      return false;
    } finally {
      if (requestId === routeRequestId) button.disabled = false;
    }
  }

  async function pickMapLocation(latitude, longitude) {
    clearError();
    const point = { lat: latitude, lon: longitude };
    if (state.mode === 'start') {
      state.start = point;
      state.plannedRoute = null;
      state.result = null;
      state.closureGroups = [];
      $('#sim-map-hint').textContent = 'Start set. Choose a destination or select another map action.';
      setMode('destination');
      render();
      return;
    }
    if (state.mode === 'destination') {
      state.destination = point;
      state.plannedRoute = null;
      state.result = null;
      state.closureGroups = [];
      $('#sim-map-hint').textContent = 'Destination set. Calculate a route, then select a road to simulate its closure.';
      setMode('road');
      render();
      return;
    }
    try {
      const road = await request('/api/simulation/nearest-road', point);
      state.selectedRoad = road;
      $('#sim-map-hint').textContent = 'Review the highlighted road segment and confirm the hypothetical closure.';
      render();
    } catch (error) {
      showError(error.message);
    }
  }

  function setMode(mode) {
    state.mode = mode;
    document.querySelectorAll('[data-sim-mode]').forEach((button) => {
      const active = button.dataset.simMode === mode;
      button.classList.toggle('is-active', active);
      button.setAttribute('aria-pressed', String(active));
    });
    const hints = {
      start: 'Tap the map to set your starting point.',
      destination: 'Tap the map to set your destination.',
      road: 'Tap a road segment to review a hypothetical closure.',
    };
    $('#sim-map-hint').textContent = hints[mode];
  }

  async function confirmClosure() {
    clearError();
    if (!state.start || !state.destination) {
      showError('Set a start and destination before confirming a road closure.');
      return;
    }
    if (!state.selectedRoad) return;
    const road = state.selectedRoad;
    const edges = [{
      u: road.u,
      v: road.v,
      key: road.key,
    }];
    if ($('#sim-direction').value === 'both') {
      road.reverse_edges.forEach((edge) => edges.push(edge));
    }
    const label = road.road_name + ' · ' + road.direction +
      (edges.length > 1 ? ' (both directions)' : '');
    state.closureGroups.push({ label, edges });
    if (await calculateRoute()) state.selectedRoad = null;
    else state.closureGroups.pop();
    render();
  }

  async function undoClosure(index) {
    const [group] = state.closureGroups.splice(index, 1);
    if (!(await calculateRoute())) state.closureGroups.splice(index, 0, group);
    render();
  }

  function reset() {
    ++routeRequestId;
    state.start = null;
    state.destination = null;
    state.result = null;
    state.plannedRoute = null;
    state.selectedRoad = null;
    state.closureGroups = [];
    clearError();
    setMode('start');
    render();
  }

  function setPlannedRoute(start, destination, route) {
    const samePoint = (left, right) => left && right &&
      left.lat === right.lat && left.lon === right.lon;
    const changed = !samePoint(state.start, start) ||
      !samePoint(state.destination, destination) ||
      JSON.stringify(state.plannedRoute?.path || null) !== JSON.stringify(route?.path || null);
    if (!changed) return;
    ++routeRequestId;
    state.start = start ? { lat: start.lat, lon: start.lon } : null;
    state.destination = destination ? { lat: destination.lat, lon: destination.lon } : null;
    state.plannedRoute = route ? { path: route.path, distance_m: route.d } : null;
    state.result = null;
    state.selectedRoad = null;
    state.closureGroups = [];
    clearError();
    render();
    map.fit();
    if (state.start && state.destination && state.plannedRoute) calculateRoute();
  }

  document.querySelectorAll('[data-sim-mode]').forEach((button) => {
    button.addEventListener('click', () => setMode(button.dataset.simMode));
  });
  $('#sim-calculate').addEventListener('click', calculateRoute);
  $('#sim-confirm-close').addEventListener('click', confirmClosure);
  $('#sim-reset').addEventListener('click', reset);

  request('/api/simulation/network').then((network) => {
    state.network = network;
    $('#sim-network-summary').textContent =
      Number(network.summary.nodes).toLocaleString() + ' intersections · ' +
      Number(network.summary.directed_edges).toLocaleString() + ' directed edges';
    $('#sim-network-type').textContent = network.summary.graph_type + ' · ' + network.summary.study_area;
    render();
    map.fit();
  }).catch((error) => {
    $('#sim-network-summary').textContent = 'Network unavailable';
    showError(error.message);
  });

  request('/api/simulation/critical-roads').then((result) => {
    const list = $('#sim-critical-roads');
    list.replaceChildren();
    result.roads.forEach((road) => {
      const item = document.createElement('li');
      const details = document.createElement('span');
      const name = document.createElement('strong');
      const id = document.createElement('small');
      const impact = document.createElement('span');
      const label = Array.isArray(road.road_name) ? road.road_name.join(', ') : road.road_name;
      name.textContent = road.rank + '. ' + (label || 'Unnamed road');
      id.textContent = road.segment_id;
      impact.textContent = road.impact.lost_journeys + ' of ' +
        road.impact.journeys_evaluated + ' sampled journeys disconnected in closure test · ' +
        Number(road.impact.total_extra_metres).toLocaleString() + ' m extra distance';
      details.append(name, id);
      item.append(details, impact);
      list.append(item);
    });
    $('#sim-criticality-status').textContent =
      result.method + ' Ranked ' + result.roads.length + ' roads across ' +
      result.sampled_journeys + ' sampled journeys.';
  }).catch((error) => {
    $('#sim-criticality-status').textContent = 'Critical-road analysis unavailable: ' + error.message;
  });

  setMode(state.mode);
  SN.simulation = {
    setPlannedRoute,
    fit: () => map.fit(),
  };
})();
