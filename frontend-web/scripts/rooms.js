import { get } from './http.js';
import { escapeHtml as esc, timeMarkup } from './common.js';

/** S01 room overview (M5): Room A / Room B readings with units and actuator states. */
const ROOMS = [
    {
        label: 'Room A', room: 'bedroom_1', sensors: { temperature: 't1', humidity: 'h1', occupancy: 'o1', power: 'p1' },
        actuators: { ac1: 'Cooling (AC)', l1: 'Light' }
    },
    {
        label: 'Room B', room: 'bedroom_2', sensors: { temperature: 't2', humidity: 'h2', occupancy: 'o2', power: 'p2' },
        actuators: { ac2: 'Cooling (AC)', f3: 'Ventilation fan', l2: 'Light', e2: 'Essential load (250 W)', d2: 'Discretionary load (200 W)' }
    },
];
const UNITS = { temperature: '°C', humidity: '%', power: 'W' };

function reading(latest, device, metric) {
    const r = latest.find(v => v.device_id === device && v.metric === metric);
    if (!r) return '<span class="status unknown">no reading</span>';
    const value = metric === 'occupancy' ? (r.boolean_value ? 'occupied' : 'empty') : `${Number(r.numeric_value)} ${UNITS[metric]}`;
    return `<strong>${esc(value)}</strong> <small>${timeMarkup(r.observed_at)}</small>`;
}

function actuator(states, id, name) {
    const s = states.find(a => a.device_id === id);
    if (!s) return `<li>${esc(name)}: <span class="status unknown">not registered</span></li>`;
    const o = s.observed;
    const text = o.state === 'unknown' ? 'unknown' : `${o.value ? 'ON' : 'OFF'}${o.state === 'stale' ? ' (stale — unconfirmed)' : ''}`;
    return `<li>${esc(name)} <code>${esc(id)}</code>: <strong class="status ${o.state === 'fresh' ? (o.value ? 'state-on' : 'state-off') : 'unknown'}">${esc(text)}</strong></li>`;
}

async function refresh() {
    const box = document.querySelector('#rooms-overview');
    const error = document.querySelector('#rooms-error');
    try {
        const [latest, actuators] = await Promise.all([get('/telemetry/latest'), get('/actuators')]);
        box.innerHTML = ROOMS.map(room => `<article><h3>${esc(room.label)} <small>(${esc(room.room)})</small></h3>
      <dl class="readings">${Object.entries(room.sensors).map(([metric, id]) => `<div><dt>${esc(metric)}</dt><dd>${reading(latest.items, id, metric)}</dd></div>`).join('')}</dl>
      <ul class="actuators">${Object.entries(room.actuators).map(([id, name]) => actuator(actuators.actuators, id, name)).join('')}</ul></article>`).join('');
        error.textContent = '';
    } catch (failure) {
        error.textContent = `Room overview unavailable: ${failure.message} Values may be out of date.`;
    }
}
refresh();
setInterval(refresh, 3000);