import { get } from "./http.js";
import { escapeHtml as esc, timeMarkup } from "./common.js";

/** US-03 / US-05 (M3): schedule phase, occupancy timers, light runtime and decisions. */
const minutes = (seconds) => `${(Number(seconds) / 60).toFixed(1)} min`;

function rooms(state) {
  return Object.entries(state.rooms || {})
    .map(([room, r]) => {
      const timer = r.occupancy_timer;
      const timerText = !timer
        ? "Occupied (timer clear)"
        : timer.fired
          ? `Empty ${minutes(timer.elapsed_seconds)} — light switched off`
          : `Empty ${Math.round(timer.elapsed_seconds)} s — off in ${Math.round(timer.remaining_seconds)} s`;
          
      return `<article><p class="eyebrow">${esc(r.label)} / ${esc(room)}</p><strong class="status ${r.schedule === 'open' ? 'state-on' : 'state-off'}">${esc(r.schedule ?? 'no schedule')}</strong><p>${esc(timerText)}</p></article>`;
    })
    .join("");
}

function runtime(state) {
  const rows = Object.entries(state.runtime_seconds || {}).filter(([id]) =>
    /^l\d$/.test(id),
  );
  return rows.length
    ? rows
        .map(
          ([id, s]) =>
            `<li>${esc(id)}: ${esc(minutes(s))} on since automation start</li>`,
        )
        .join("")
    : "<li>No light runtime observed yet.</li>";
}

function decisions(items) {
  if (!items.length)
    return '<tr><td colspan="6">No automation decisions recorded yet.</td></tr>';
  return items
    .map(
      (d) =>
        `<tr><td>${timeMarkup(d.decided_at)}</td><td>${esc(d.rule_id)}</td><td>${esc(d.device_id)}</td><td>${d.value ? "ON" : "OFF"}</td><td>${esc(d.outcome)}</td><td>${esc(d.reason)}</td></tr>`,
    )
    .join("");
}

async function refresh() {
  const status = document.querySelector("#automation-status");
  try {
    const [{ state }, log] = await Promise.all([
      get("/automation/state"),
      get("/automation/decisions", { limit: 15 }),
    ]);
    document.querySelector("#automation-decisions").innerHTML = decisions(
      log.items,
    );
    if (!state) {
      status.textContent = "Automation service has not reported yet.";
      return;
    }
    document.querySelector("#automation-clock").textContent =
      `Simulated clock: ${state.clock.local} (${state.clock.timezone})`;
    document.querySelector("#automation-rooms").innerHTML = rooms(state);
    document.querySelector("#automation-runtime").innerHTML = runtime(state);
    status.textContent = `Rules active: ${(state.rules || []).join(", ")}`;
  } catch (error) {
    status.textContent = `Unable to load automation state: ${error.message}`;
  }
}
refresh();
setInterval(refresh, 3000);
