/* Frost across India: tonight per state (live or replay) + four winters of archive statistics. */
(function () {
  "use strict";
  const CFG = window.PALA_CONFIG || {};
  const API = (new URLSearchParams(location.search).get("api") || CFG.api || "/api").replace(/\/$/, "");
  const COLOR = { HIGH: "#b91c1c", MODERATE: "#d97706", LOW: "#15803d", NO_DATA: "#6b7280" };
  const RANK = { NO_DATA: -1, LOW: 0, MODERATE: 1, HIGH: 2 };
  const $ = (id) => document.getElementById(id);
  const charts = {};
  let history = null, map = null, markers = [];

  function el(tag, attrs, children) {
    const n = document.createElement(tag);
    Object.entries(attrs || {}).forEach(([k, v]) => (k === "class" ? (n.className = v) : k === "text" ? (n.textContent = v) : n.setAttribute(k, v)));
    (children || []).forEach((c) => c && n.appendChild(typeof c === "string" ? document.createTextNode(c) : c));
    return n;
  }
  async function api(path) {
    const res = await fetch(API + path);
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body.error || body.message || "Request failed (" + res.status + ")");
    return body;
  }

  // ---------- tonight ----------
  function initMap() {
    if (!window.maplibregl) return;
    const style = CFG.mapKey
      ? `https://maps.geo.${CFG.region || "us-east-1"}.amazonaws.com/v2/styles/Standard/descriptor?key=${encodeURIComponent(CFG.mapKey)}&color-scheme=Light&political-view=IND`
      : { version: 8, sources: { osm: { type: "raster", tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], tileSize: 256, attribution: "© OpenStreetMap contributors" } }, layers: [{ id: "osm", type: "raster", source: "osm" }] };
    map = new maplibregl.Map({ container: "map", style, center: [80.5, 23], zoom: 3.6, cooperativeGestures: true });
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }));
  }

  async function loadTonight(date) {
    $("t-source").textContent = "Loading tonight's forecast for every state…";
    try {
      const t = await api("/states/tonight" + (date ? "?date=" + encodeURIComponent(date) : ""));
      const names = Object.fromEntries(t.state_list.map((s) => [s.id, s.name]));
      $("t-badge").textContent = t.mode;
      $("t-badge").classList.toggle("replay", t.mode === "REPLAY");
      $("t-source").textContent = "Night of " + t.night + " · " + t.source + " · fetched " + t.fetched_at.replace("T", " ") + " IST";
      const rows = Object.entries(t.states).sort((a, b) => RANK[b[1].level] - RANK[a[1].level] || coldest(a[1]).min_temp_c - coldest(b[1]).min_temp_c);
      const counts = { HIGH: 0, MODERATE: 0, LOW: 0, NO_DATA: 0 };
      rows.forEach(([, s]) => counts[s.level]++);
      $("t-counts").replaceChildren(
        el("span", {}, [el("b", { text: String(counts.HIGH) }), "states/UTs at HIGH risk"]),
        el("span", {}, [el("b", { text: String(counts.MODERATE) }), "at MODERATE"]),
        el("span", {}, [el("b", { text: String(counts.LOW) }), "low"]),
      );
      $("t-table").querySelector("tbody").replaceChildren(...rows.map(([sid, s]) => {
        const c = coldest(s);
        return el("tr", {}, [
          el("td", {}, [names[sid].en, el("span", { class: "sub", text: " " + names[sid].hi })]),
          el("td", {}, [el("span", { class: "risk " + s.level, text: s.level })]),
          el("td", { text: c.place + ": " + (c.min_temp_c ?? "–") + " °C" + (c.irrigate_by ? " · irrigate by " + c.irrigate_by : "") }),
        ]);
      }));
      if (map) {
        markers.forEach((m) => m.remove());
        markers = [];
        rows.forEach(([sid, s]) => s.points.forEach((p) => {
          const d = el("div", { class: "dot", title: names[sid].en + " · " + p.place + " · " + p.level + " · " + (p.min_temp_c ?? "–") + " °C" });
          d.style.background = COLOR[p.level];
          d.style.width = d.style.height = (p.level === "HIGH" ? 18 : p.level === "MODERATE" ? 15 : 11) + "px";
          markers.push(new maplibregl.Marker({ element: d }).setLngLat([p.lon, p.lat]).addTo(map));
        }));
      }
    } catch (e) {
      $("t-source").textContent = "Could not load tonight's risk: " + e.message;
    }
  }
  const coldest = (s) => s.points.reduce((a, b) => ((b.min_temp_c ?? 99) < (a.min_temp_c ?? 99) ? b : a), s.points[0]);

  // ---------- history ----------
  function chart(id, config) {
    if (!window.Chart) return;
    if (charts[id]) charts[id].destroy();
    charts[id] = new Chart($(id), config);
  }

  function stateName(sid) {
    const s = history.states.find((x) => x.id === sid);
    return s ? s.name.en : sid;
  }

  function drawWinter() {
    const w = history.winters.find((x) => x.winter === $("h-winter").value) || history.winters[history.winters.length - 1];
    $("h-source").textContent = w.winter + " (" + w.first_night + " to " + w.last_night + (w.complete ? "" : ", winter in progress") + ") · " + history.source + " · rebuilt " + history.generated_at.replace("T", " ") + " IST";
    const rows = Object.entries(w.states).sort((a, b) => b[1].risky - a[1].risky || a[0].localeCompare(b[0]));
    chart("c-states", {
      type: "bar",
      data: {
        labels: rows.map(([sid]) => stateName(sid)),
        datasets: [
          { label: "HIGH nights", data: rows.map(([, s]) => s.high), backgroundColor: COLOR.HIGH },
          { label: "MODERATE nights", data: rows.map(([, s]) => s.moderate), backgroundColor: COLOR.MODERATE },
        ],
      },
      options: { indexAxis: "y", responsive: true, maintainAspectRatio: false, scales: { x: { stacked: true, title: { display: true, text: "nights" } }, y: { stacked: true, ticks: { autoSkip: false, font: { size: 11 } } } } },
    });
    const totals = { Dec: 0, Jan: 0, Feb: 0 };
    Object.values(w.states).forEach((s) => Object.entries(s.by_month).forEach(([m, n]) => (totals[m] += n)));
    chart("c-months", {
      type: "bar",
      data: { labels: ["December", "January", "February"], datasets: [{ label: "state-nights with frost risk, " + w.winter, data: [totals.Dec, totals.Jan, totals.Feb], backgroundColor: "#2563eb" }] },
      options: { responsive: true, maintainAspectRatio: false },
    });
    $("h-coldest").querySelector("tbody").replaceChildren(...rows.map(([sid, s]) => el("tr", {}, [
      el("td", { text: stateName(sid) }),
      el("td", { text: s.coldest ? s.coldest.night : "–" }),
      el("td", { text: s.coldest ? s.coldest.place : "–" }),
      el("td", { text: s.coldest ? s.coldest.min_temp_c + " °C" : "–" }),
      el("td", { text: String(s.high) }),
      el("td", { text: String(s.moderate) }),
    ])));
  }

  function drawTrend() {
    const sid = $("h-state").value;
    chart("c-trend", {
      type: "line",
      data: {
        labels: history.winters.map((w) => w.winter + (w.complete ? "" : " (so far)")),
        datasets: [
          { label: "HIGH nights", data: history.winters.map((w) => (w.states[sid] || {}).high || 0), borderColor: COLOR.HIGH, backgroundColor: COLOR.HIGH, tension: 0.2 },
          { label: "MODERATE nights", data: history.winters.map((w) => (w.states[sid] || {}).moderate || 0), borderColor: COLOR.MODERATE, backgroundColor: COLOR.MODERATE, tension: 0.2 },
        ],
      },
      options: { responsive: true, maintainAspectRatio: false, scales: { y: { beginAtZero: true, title: { display: true, text: "nights" } } } },
    });
  }

  async function loadHistory() {
    try {
      history = await api("/states/history");
    } catch (e) {
      $("h-source").textContent = "Statistics unavailable: " + e.message;
      return;
    }
    $("h-winter").replaceChildren(...history.winters.slice().reverse().map((w) => el("option", { value: w.winter, text: w.winter + (w.complete ? "" : " (so far)") })));
    const complete = history.winters.filter((w) => w.complete);
    if (complete.length) $("h-winter").value = complete[complete.length - 1].winter;
    $("h-state").replaceChildren(...history.states.map((s) => el("option", { value: s.id, text: s.name.en + " · " + s.name.hi })));
    $("h-state").value = "PB";
    drawWinter();
    drawTrend();
  }

  $("h-winter").addEventListener("change", drawWinter);
  $("h-state").addEventListener("change", drawTrend);
  $("t-date").addEventListener("change", (e) => loadTonight(e.target.value || null));
  $("t-date").max = new Date(Date.now() - 6 * 86400000).toISOString().slice(0, 10);
  initMap();
  loadTonight(null);
  loadHistory();
})();
