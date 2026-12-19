/* Printable frost record for one place + night, or one alert. Text is inserted with textContent only. */
(function () {
  "use strict";
  const CFG = window.PALA_CONFIG || {};
  const API = (CFG.api || "/api").replace(/\/$/, "");
  const q = new URLSearchParams(location.search);
  const $ = (id) => document.getElementById(id);
  const REASONS = {
    near_freezing_air: "Air near freezing (2 °C or below)",
    cold_air: "Cold air (4 °C or below)",
    clear_and_calm_hours: "Clear, calm hours: the ground cools faster than the air",
    dry_air: "Dry air (dew point at or below 0 °C)",
    cloud_cover_protects: "Cloud cover kept warmth in",
    wind_protects: "Wind mixed the air",
    sensor_confirms_frost: "Farm sensor measured frost conditions",
    virtual_sensor_confirms_frost: "Virtual sensor (live current conditions) showed frost",
    stale_forecast: "Forecast too old: no advice given",
    incomplete_forecast: "Forecast missing hours",
  };

  function row(table, label, value) {
    if (value === null || value === undefined || value === "") return;
    const tr = document.createElement("tr");
    const th = document.createElement("th");
    th.textContent = label;
    const td = document.createElement("td");
    td.textContent = String(value);
    tr.append(th, td);
    table.appendChild(tr);
  }
  const fmt = (t) => (t ? String(t).replace("T", " ") : "");
  const hrs = (h, planned) => (h === null || h === undefined ? "" : h + " h before the first frost-prone hour" + (planned ? " (planned, scheduled 17:00 send)" : "") + (h < 0 ? " (late)" : ""));

  async function load() {
    let path;
    if (q.get("alert")) {
      if (!/^[0-9a-f]{32}$/.test(q.get("alert"))) throw new Error("invalid alert id");
      path = "/alerts/" + q.get("alert") + "/record";
    } else {
      const keep = ["area", "lat", "lon", "name", "title", "date"].filter((k) => q.get(k));
      path = "/record?" + keep.map((k) => k + "=" + encodeURIComponent(q.get(k))).join("&");
    }
    const res = await fetch(API + path);
    const r = await res.json();
    if (!res.ok) throw new Error(r.error || "could not load record");
    return r;
  }

  function render(r) {
    const a = r.assessment;
    $("notice").textContent = "⚠ " + r.notice;
    $("title").textContent = (r.farmer ? r.farmer.name + (r.farmer.simulated ? " (SIMULATED farmer) · " : " · ") : "") +
      (r.place.title || r.place.name) + " · night of " + r.night;
    row($("summary"), "Frost risk", a.level);
    row($("summary"), "Lowest 2 m air temperature", a.min_temp_c !== null ? a.min_temp_c + " °C at " + a.min_temp_time : "");
    row($("summary"), "Lowest dew point", a.min_dew_point_c !== null ? a.min_dew_point_c + " °C" : "");
    row($("summary"), "Frost-prone hours", (a.frost_hours || []).length ? a.frost_hours.join(", ") : "none");
    row($("summary"), "First frost-prone (or coldest) hour", fmt(r.first_risk_time));
    row($("summary"), "Advice: irrigate before", a.irrigate_by || "no action needed");
    row($("summary"), "Location", (r.place.lat !== undefined ? r.place.lat + ", " + r.place.lon : "") + " (forecast cell about 5 km)");
    row($("summary"), "Data", r.mode + " · " + r.source + " · fetched " + fmt(r.fetched_at) + " IST");
    $("reasons").replaceChildren(...(a.reasons || []).map((x) => { const li = document.createElement("li"); li.textContent = REASONS[x] || x; return li; }));

    if (r.alert) {
      $("alert-h").hidden = false;
      const t = $("timeline");
      t.hidden = false;
      row(t, "Alert status", r.alert.status);
      row(t, "Prepared", fmt(r.alert.created_at));
      row(t, "Sent to farmer", fmt(r.alert.sent_at));
      row(t, "Confirmed by farmer", fmt(r.alert.acked_at));
      row(t, "Escalated to volunteer", fmt(r.alert.escalated_at));
      row(t, "Warning lead time (sent)", hrs(r.alert.lead_hours_sent, false));
      row(t, "Warning lead time (confirmed)", hrs(r.alert.lead_hours_confirmed, false));
      if (r.alert.lead_hours_sent === null || r.alert.lead_hours_sent === undefined) row(t, "Warning lead time", hrs(r.alert.planned_lead_hours, true));
      row(t, "Auto-irrigation", r.alert.pump_requested ? "pump requested until " + fmt(r.alert.pump_until) : "");
      if (r.alert.sensor) row(t, "Farm sensor (SENSOR)", "air " + r.alert.sensor.air_c + " °C, leaf " + r.alert.sensor.leaf_c + " °C, RH " + r.alert.sensor.rh_pct + " %");
    }
    Object.entries({ "Frost-prone hour": r.thresholds.frost_prone_hour, HIGH: r.thresholds.high, MODERATE: r.thresholds.moderate, "Night window": r.thresholds.night_window })
      .forEach(([k, v]) => row($("rules"), k, v));
    $("hours").querySelector("tbody").replaceChildren(...(a.hours || []).map((h) => {
      const tr = document.createElement("tr");
      [fmt(h.time).slice(5), h.temp_c, h.dew_point_c, h.wind_kmh, h.cloud_pct, h.frost_prone ? "yes" : ""].forEach((v) => {
        const td = document.createElement("td");
        td.textContent = v === null || v === undefined ? "" : String(v);
        tr.appendChild(td);
      });
      if (h.frost_prone) tr.className = "frost-row";
      return tr;
    }));
    $("footer").textContent = "Generated " + fmt(r.generated_at) + " IST by Pala Alert. Weather data: Open-Meteo. Thresholds are a heuristic, not validated against field observations.";
    $("status").hidden = true;
    $("record").hidden = false;
    document.title = "Frost record · " + (r.place.name || "") + " · " + r.night;
  }

  $("print").addEventListener("click", () => window.print());
  load().then(render).catch((e) => { $("status").textContent = "Could not load the record: " + e.message; });
})();
