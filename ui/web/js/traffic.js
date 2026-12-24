/* TomTom live-traffic key (Settings). Live traffic itself is shown in the route planner
   (incidents, and the "Live traffic" map layer), and only when a key is connected. The key stays on the server; the browser only sees its last 4 characters. */
(function () {
  'use strict';
  const { data, ui } = SN;
  const { $, toast, showError } = ui;

  function keyStatus(s) {
    SN.tomtomConnected = !!s.configured;
    $('#tt-status').textContent = s.configured ? `Connected (key ${s.hint || 'set'})${s.saved ? ', saved on this computer' : ', this session only'}` : 'Not connected: the planner shows community reports only';
    $('#tt-clear').hidden = !s.configured;
    $('#src-tomtom').textContent = s.configured ? 'TomTom Traffic Incidents API (connected)' : 'TomTom, when an API key is set';
    SN.syncTraffic && SN.syncTraffic();
  }
  $('#tt-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    showError($('#tt-error'), '');
    const btn = $('#tt-save');
    btn.classList.add('is-busy'); btn.disabled = true;
    try {
      keyStatus(await data.request('/api/settings/tomtom', { key: $('#tt-key').value, remember: $('#tt-remember').checked }));
      $('#tt-key').value = '';
      toast('TomTom connected. Live traffic is on in the route planner.');
      SN.onKeyChanged && SN.onKeyChanged();
    } catch (error) {
      showError($('#tt-error'), error.message);
    } finally { btn.classList.remove('is-busy'); btn.disabled = false; }
  });
  $('#tt-clear').addEventListener('click', async () => {
    keyStatus(await data.request('/api/settings/tomtom', { clear: true }));
    toast('TomTom key removed. Live traffic is off.');
    SN.onKeyChanged && SN.onKeyChanged();
  });
  data.request('/api/settings/tomtom').then(keyStatus).catch(() => {});
})();
