import {get} from './http.js';
import {escapeHtml as esc, timeMarkup} from './common.js';

/** US-07 (M4): active device alerts and recent raise/recover history. */
const labels = {device_stale: 'Device disconnected or silent', no_status: 'No status reported',
                command_unconfirmed: 'Command outcome unconfirmed'};

async function refresh() {
  const box = document.querySelector('#alerts-active');
  const status = document.querySelector('#alerts-status');
  try {
    const data = await get('/alerts', {limit: 10});
    box.innerHTML = data.active.length ? data.active.map(a => `<article class="alert" role="alert"><p class="eyebrow">${esc(a.device_id)}</p><strong>${esc(labels[a.kind] ?? a.kind)}</strong><p>${esc(a.detail)}. Do not act on the displayed state until it is confirmed.</p></article>`).join('') : '<p class="ok">All registered actuators are reporting.</p>';
    document.querySelector('#alerts-events').innerHTML = data.events.map(e => `<li>${timeMarkup(e.occurred_at)} — ${esc(e.device_id)} ${esc(labels[e.kind] ?? e.kind)}: <strong>${esc(e.event)}</strong></li>`).join('') || '<li>No alert history yet.</li>';
    status.textContent = '';
  } catch (error) {
    status.textContent = `Unable to load alerts: ${error.message}`;
  }
}
refresh();
setInterval(refresh, 2000);
