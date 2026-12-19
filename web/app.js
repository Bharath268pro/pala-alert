/* Pala Alert web app. No build step. All page text from the API is inserted with textContent.
   config.js (written at deploy) sets window.PALA_CONFIG: API URL, Amazon Location map key, region. */
(function () {
  "use strict";

  const params = new URLSearchParams(location.search);
  const CFG = window.PALA_CONFIG || {};
  const API = (params.get("api") || CFG.api || window.PALA_API || "/api").replace(/\/$/, "");

  const LEVEL_LABEL = {
    HIGH: { en: "High frost risk", hi: "पाले का ख़तरा ज़्यादा", pa: "ਕੋਰੇ ਦਾ ਖ਼ਤਰਾ ਵੱਧ" },
    MODERATE: { en: "Frost possible", hi: "पाले की संभावना", pa: "ਕੋਰੇ ਦੀ ਸੰਭਾਵਨਾ" },
    LOW: { en: "Low risk", hi: "ख़तरा कम", pa: "ਖ਼ਤਰਾ ਘੱਟ" },
    NO_DATA: { en: "No fresh data", hi: "ताज़ा आंकड़े नहीं", pa: "ਤਾਜ਼ਾ ਅੰਕੜੇ ਨਹੀਂ" },
  };
  const LEVEL_COLOR = { HIGH: "#b91c1c", MODERATE: "#d97706", LOW: "#15803d", NO_DATA: "#6b7280" };
  const LEVEL_ORDER = { HIGH: 0, MODERATE: 1, NO_DATA: 2, LOW: 3 };
  const REASONS = {
    near_freezing_air: "Air near freezing (2 °C or below)",
    cold_air: "Cold air (4 °C or below)",
    clear_and_calm_hours: "Clear, calm hours: the ground cools faster than the air",
    dry_air: "Dry air (dew point at or below 0 °C) lets the ground cool faster",
    cloud_cover_protects: "Cloud cover keeps warmth in",
    wind_protects: "Wind mixes the air and limits ground frost",
    stale_forecast: "Forecast is more than 6 hours old, so no advice is given",
    incomplete_forecast: "Forecast is missing hours for tonight",
    sensor_confirms_frost: "Farm sensor measured frost conditions",
    virtual_sensor_confirms_frost: "Virtual sensor (live current conditions) shows frost now",
  };

  const state = { lang: "hi", areas: [], farmers: [], night: null, date: null, selected: null, markers: {}, village: null, villageMarker: null };
  const $ = (id) => document.getElementById(id);

  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    Object.entries(attrs || {}).forEach(([k, v]) => {
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = v;
      else node.setAttribute(k, v);
    });
    (children || []).forEach((c) => c && node.appendChild(c));
    return node;
  }

  async function api(path, options) {
    const res = await fetch(API + path, { headers: { "Content-Type": "application/json" }, ...options });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body.error || body.message || "Request failed (" + res.status + ")");
    return body;
  }

  // A "target" is a demo area ({area}) or any village ({lat, lon, name}).
  const targetParams = (t) => (t.area ? { area: t.area } : { lat: t.lat, lon: t.lon, name: t.name });
  const toQuery = (obj) => Object.entries(obj).filter(([, v]) => v !== null && v !== undefined && v !== "")
    .map(([k, v]) => encodeURIComponent(k) + "=" + encodeURIComponent(v)).join("&");

  // ---------- map (Amazon Location Service tiles via MapLibre) ----------
  let map = null;
  function initMap() {
    if (!window.maplibregl) { $("map").textContent = "Map could not load."; return; }
    const style = CFG.mapKey
      ? `https://maps.geo.${CFG.region || "us-east-1"}.amazonaws.com/v2/styles/Standard/descriptor?key=${encodeURIComponent(CFG.mapKey)}&color-scheme=Light&political-view=IND`
      : { // local development without a key: OpenStreetMap raster tiles
          version: 8,
          sources: { osm: { type: "raster", tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], tileSize: 256, attribution: "© OpenStreetMap contributors" } },
          layers: [{ id: "osm", type: "raster", source: "osm" }],
        };
    map = new maplibregl.Map({ container: "map", style, center: [77.3, 29.4], zoom: 5.2, cooperativeGestures: true });
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }));
  }

  function dot(level, size) {
    const d = el("div", { class: "dot", title: "" });
    d.style.background = LEVEL_COLOR[level];
    d.style.width = d.style.height = size + "px";
    return d;
  }

  function drawMarkers() {
    if (!map) return;
    Object.values(state.markers).forEach((m) => m.remove());
    state.markers = {};
    state.areas.forEach((area) => {
      const a = state.night.areas[area.id].assessment;
      const node = dot(a.level, a.level === "HIGH" ? 26 : a.level === "MODERATE" ? 22 : 16);
      node.title = area.name.en + " · " + LEVEL_LABEL[a.level].en + (a.min_temp_c !== null ? " · " + a.min_temp_c + " °C" : "");
      node.addEventListener("click", () => selectArea(area.id, true));
      state.markers[area.id] = new maplibregl.Marker({ element: node }).setLngLat([area.lon, area.lat]).addTo(map);
    });
  }

  // ---------- cards ----------
  function chart(hours) {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("class", "chart");
    svg.setAttribute("viewBox", "0 0 300 90");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "Hourly air temperature tonight; shaded hours are clear, calm and cold");
    if (!hours || !hours.length) return svg;
    const temps = hours.map((h) => h.temp_c);
    const lo = Math.min(0, ...temps) - 1, hi = Math.max(...temps) + 1;
    const step = 270 / Math.max(1, hours.length - 1);
    const x = (i) => 20 + i * step;
    const y = (t) => 10 + ((hi - t) * 65) / (hi - lo);
    const add = (tag, attrs, text) => {
      const n = document.createElementNS(ns, tag);
      Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, v));
      if (text) n.textContent = text;
      svg.appendChild(n);
    };
    hours.forEach((h, i) => { if (h.frost_prone) add("rect", { class: "frostband", x: x(i) - step / 2, y: 8, width: step, height: 70 }); });
    add("line", { class: "zero", x1: 20, x2: 290, y1: y(0), y2: y(0) });
    add("polyline", { class: "line", points: hours.map((h, i) => x(i) + "," + y(h.temp_c)).join(" ") });
    [0, Math.floor(hours.length / 2), hours.length - 1].forEach((i) => add("text", { x: x(i) - 12, y: 88 }, hours[i].time.slice(11, 16)));
    add("text", { x: 0, y: y(0) + 3 }, "0°");
    return svg;
  }

  function buildCard(target, entry, opts) {
    const a = entry.assessment;
    const facts = el("div", { class: "facts" }, [
      a.min_temp_c !== null ? el("span", {}, [document.createTextNode("Lowest "), el("b", { text: a.min_temp_c + " °C" }), document.createTextNode(" at " + a.min_temp_time)]) : null,
      a.irrigate_by ? el("span", {}, [document.createTextNode("Irrigate by "), el("b", { text: a.irrigate_by })]) : null,
      a.frost_hours && a.frost_hours.length ? el("span", { text: a.frost_hours.length + " frost-prone hours" }) : null,
    ]);
    const reasons = el("ul", { class: "reasons" }, (a.reasons || []).map((r) => el("li", { text: REASONS[r] || r })));
    const audio = el("audio", { controls: "", preload: "none", hidden: "" });
    const listen = el("button", { text: "▶ Listen" });
    listen.addEventListener("click", () => playAlert(target, audio, listen));
    const ask = el("button", { text: "Ask about this place" });
    ask.addEventListener("click", () => { $("ask-area").value = target.key; $("ask-text").focus(); });
    const voiceNote = state.lang === "pa" ? el("span", { class: "sub", text: "Audio in Hindi (no Punjabi voice in Polly)" }) : null;
    const recordUrl = "record.html?" + toQuery({ ...targetParams(target), title: target.title, date: state.date });
    const record = el("a", { class: "record-link", href: recordUrl, target: "_blank", rel: "noopener", text: "📄 Frost record" });
    const help = window.PalaHelp ? window.PalaHelp.panel(a.level, state.lang, recordUrl) : null;
    const card = el("article", { class: "card " + a.level, id: "card-" + target.key }, [
      el("div", { class: "card-head" }, [
        el("div", {}, [el("h3", { text: opts.title }), el("div", { class: "sub", text: opts.sub })]),
        el("span", { class: "risk " + a.level, text: LEVEL_LABEL[a.level][state.lang] }),
      ]),
      facts,
      el("p", { class: "message", text: entry.messages[state.lang] }),
      reasons,
      a.hours && a.hours.length ? chart(a.hours) : null,
      el("div", { class: "card-actions" }, [listen, ask, record, voiceNote, audio]),
      help,
    ]);
    return card;
  }

  function renderCards() {
    const cards = $("cards");
    cards.replaceChildren();
    const sorted = [...state.areas].sort((p, q) => {
      const a = state.night.areas[p.id].assessment, b = state.night.areas[q.id].assessment;
      return LEVEL_ORDER[a.level] - LEVEL_ORDER[b.level] || (a.min_temp_c ?? 99) - (b.min_temp_c ?? 99);
    });
    sorted.forEach((area) => {
      const farmer = state.farmers.find((f) => f.place && f.place.area_id === area.id);
      const card = buildCard({ key: area.id, area: area.id }, state.night.areas[area.id], {
        title: area.name[state.lang] + (state.lang !== "en" ? " · " + area.name.en : ""),
        sub: area.state + " · " + area.crop + " · district centre" + (farmer ? " · farmer: " + farmer.name + (farmer.simulated ? " (SIMULATED)" : "") : ""),
      });
      card.addEventListener("click", (ev) => { if (!["BUTTON", "AUDIO"].includes(ev.target.tagName)) selectArea(area.id, false); });
      cards.appendChild(card);
    });
    const calm = state.night.mode === "LIVE" && Object.values(state.night.areas).every((e) => e.assessment.level === "LOW");
    $("calm-note").hidden = !calm;
    if (state.selected) markSelected(state.selected);
    if (state.village && state.village.entry) renderVillageCard();
  }

  function markSelected(key) {
    document.querySelectorAll(".card.selected").forEach((c) => c.classList.remove("selected"));
    const card = $("card-" + key);
    if (card) card.classList.add("selected");
  }

  function selectArea(areaId, scroll) {
    state.selected = areaId;
    markSelected(areaId);
    $("ask-area").value = areaId;
    if (scroll) $("card-" + areaId)?.scrollIntoView({ behavior: "smooth", block: "center" });
    const area = state.areas.find((a) => a.id === areaId);
    if (map && area) map.easeTo({ center: [area.lon, area.lat], zoom: Math.max(map.getZoom(), 6) });
  }

  async function playAlert(target, audio, button) {
    button.disabled = true;
    button.textContent = "Loading…";
    try {
      const res = await api("/speak", { method: "POST", body: JSON.stringify({ ...targetParams(target), lang: state.lang, date: state.date }) });
      if (!res.audio_url) throw new Error("No voice for this language");
      audio.src = res.audio_url;
      audio.hidden = false;
      await audio.play().catch(() => {});
      button.textContent = "▶ Listen";
    } catch (e) {
      button.textContent = "Audio unavailable";
      console.error(e);
    } finally {
      button.disabled = false;
    }
  }

  // ---------- check my village (Amazon Location search + per-point forecast) ----------
  async function searchVillage() {
    const q = $("vc-text").value.trim();
    const box = $("vc-results");
    if (q.length < 2) return;
    box.replaceChildren(el("p", { class: "hint", text: "Searching…" }));
    try {
      const { results } = await api("/places?" + toQuery({ q }));
      box.replaceChildren(...(results.length ? results.map((r) => {
        const b = el("button", { class: "vc-result", text: r.title });
        b.addEventListener("click", () => chooseVillage(r));
        return b;
      }) : [el("p", { class: "hint", text: "No match in India. Try the village and district name." })]));
    } catch (e) {
      box.replaceChildren(el("p", { class: "hint", text: "Search failed: " + e.message }));
    }
  }

  async function chooseVillage(place) {
    $("vc-results").replaceChildren();
    state.village = { key: "village", lat: place.lat, lon: place.lon, name: place.name, title: place.title, entry: null };
    // title travels to the frost record page only (not used by the API's risk routes)
    $("vc-card").replaceChildren(el("p", { class: "hint", text: "Checking tonight's frost risk for " + place.name + "…" }));
    await loadVillage();
    fillAskAreas();
    $("ask-area").value = "village";
  }

  async function loadVillage() {
    const v = state.village;
    if (!v) return;
    try {
      v.entry = await api("/point?" + toQuery({ lat: v.lat, lon: v.lon, name: v.name, date: state.date }));
      renderVillageCard();
      if (map) {
        if (state.villageMarker) state.villageMarker.remove();
        const pin = dot(v.entry.assessment.level, 20);
        pin.classList.add("pin");
        pin.title = v.title;
        state.villageMarker = new maplibregl.Marker({ element: pin }).setLngLat([v.lon, v.lat]).addTo(map);
        map.easeTo({ center: [v.lon, v.lat], zoom: 7 });
      }
    } catch (e) {
      $("vc-card").replaceChildren(el("p", { class: "hint", text: "Could not check: " + e.message }));
    }
  }

  function renderVillageCard() {
    const v = state.village;
    $("vc-card").replaceChildren(buildCard(v, v.entry, {
      title: "📍 " + v.name,
      sub: v.title + " · " + v.entry.mode + " · night of " + v.entry.night,
    }));
  }

  // ---------- data loading ----------
  async function loadNight(date) {
    state.date = date || null;
    $("mode-badge").textContent = "…";
    $("data-source").textContent = "Loading frost risk…";
    try {
      state.night = await api("/night" + (date ? "?date=" + encodeURIComponent(date) : ""));
      const badge = $("mode-badge");
      badge.textContent = state.night.mode;
      badge.classList.toggle("replay", state.night.mode === "REPLAY");
      $("data-source").textContent = "Night of " + state.night.night + " · " + state.night.source + " · fetched " + state.night.fetched_at.replace("T", " ") + " IST";
      renderCards();
      drawMarkers();
      if (state.village) loadVillage();
    } catch (e) {
      $("data-source").textContent = "Could not load: " + e.message;
      $("cards").replaceChildren();
    }
  }

  async function loadFrostNights() {
    try {
      const data = await fetch("frost-nights.json").then((r) => r.json());
      const select = $("night-select");
      select.replaceChildren(el("option", { value: "", text: "Choose a night…" }));
      data.nights.forEach((n) => {
        const label = n.night + " · " + (n.high ? n.high + " high, " : "") + n.moderate + " moderate · " + n.areas.map((a) => a.area + " " + a.min_temp_c + "°").join(", ");
        select.appendChild(el("option", { value: n.night, text: label }));
      });
    } catch (e) {
      console.error("frost nights list unavailable", e);
    }
  }

  // ---------- ask (text and voice) ----------
  function askTarget() {
    const value = $("ask-area").value;
    if (value === "village" && state.village) return targetParams(state.village);
    return { area: value };
  }

  function showAnswer(res) {
    $("answer").hidden = false;
    $("answer-q").textContent = "Q: " + (res.question || "");
    $("answer-a").textContent = res.answer || "No answer.";
    const audio = $("answer-audio");
    if (res.audio_url) { audio.src = res.audio_url; audio.hidden = false; audio.play().catch(() => {}); } else audio.hidden = true;
    const by = res.answered_by === "bedrock_nova_micro" ? "Bedrock Nova Micro (checked against the facts)" : "fixed rules message";
    $("answer-meta").textContent = "Answered by " + by + (res.reason && res.reason !== "ok" ? " · " + res.reason : "") + " · " + res.mode + " " + res.night;
  }

  async function askText() {
    const question = $("ask-text").value.trim();
    if (!question) return;
    $("ask-btn").disabled = true;
    try {
      showAnswer(await api("/ask", { method: "POST", body: JSON.stringify({ ...askTarget(), lang: state.lang, question, date: state.date }) }));
    } catch (e) {
      $("answer").hidden = false;
      $("answer-a").textContent = "Could not answer: " + e.message;
    } finally {
      $("ask-btn").disabled = false;
    }
  }

  let recorder = null;
  async function toggleMic() {
    const btn = $("mic-btn");
    if (recorder && recorder.state === "recording") { recorder.stop(); return; }
    if (!navigator.mediaDevices || !window.MediaRecorder) { alert("Voice recording is not supported in this browser."); return; }
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch (e) { alert("Microphone permission is needed to ask by voice."); return; }
    const mime = MediaRecorder.isTypeSupported("audio/webm") ? "audio/webm" : "";
    recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    const chunks = [];
    recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    recorder.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop());
      btn.classList.remove("recording");
      btn.textContent = "Transcribing…";
      btn.disabled = true;
      try { await sendVoice(new Blob(chunks, { type: "audio/webm" })); }
      catch (e) { $("answer").hidden = false; $("answer-a").textContent = "Voice question failed: " + e.message; }
      finally { btn.textContent = "🎤 Speak"; btn.disabled = false; }
    };
    recorder.start();
    btn.classList.add("recording");
    btn.textContent = "■ Stop";
    setTimeout(() => recorder && recorder.state === "recording" && recorder.stop(), 15000);
  }

  async function sendVoice(blob) {
    const lang = state.lang;
    const { id, upload_url } = await api("/voice", { method: "POST", body: JSON.stringify({ lang }) });
    const put = await fetch(upload_url, { method: "PUT", headers: { "Content-Type": "audio/webm" }, body: blob });
    if (!put.ok) throw new Error("upload failed");
    await api("/voice/" + id + "/start", { method: "POST", body: JSON.stringify({ lang }) });
    const qs = "?" + toQuery({ ...askTarget(), lang, date: state.date });
    for (let i = 0; i < 30; i++) {
      await new Promise((r) => setTimeout(r, 2000));
      const res = await api("/voice/" + id + qs);
      if (res.status === "COMPLETED") {
        if (!res.question) throw new Error("no speech was recognised");
        $("ask-text").value = res.question;
        showAnswer(res);
        return;
      }
      if (res.status === "FAILED") throw new Error(res.reason || "transcription failed");
    }
    throw new Error("transcription took too long");
  }

  // ---------- farmer alert page ----------
  async function showAlert(id) {
    $("dash-view").hidden = true;
    $("alert-view").hidden = false;
    $("alert-title").textContent = "Loading alert…";
    try {
      const alert = await api("/alerts/" + encodeURIComponent(id));
      $("alert-mode").textContent = alert.mode + (alert.farmer.simulated ? " · SIMULATED farmer" : "");
      $("alert-title").textContent = alert.farmer.name + " · " + alert.area.name[alert.farmer.lang] + " · " + alert.night;
      $("alert-text").textContent = alert.text;
      $("alert-voice-note").textContent = alert.farmer.lang === "pa" ? "ਆਵਾਜ਼ ਹਿੰਦੀ ਵਿੱਚ ਹੈ · Audio is in Hindi (Polly has no Punjabi voice)." : "";
      if (alert.audio_url) $("alert-audio").src = alert.audio_url;
      const recordUrl = "record.html?alert=" + encodeURIComponent(id);
      const extras = $("alert-extras");
      extras.replaceChildren(
        alert.pump_requested ? el("p", { class: "status", text: "💧 Your farm pump was asked to switch on until " + (alert.pump_until || "").replace("T", " ") + "." }) : null,
        window.PalaHelp ? window.PalaHelp.panel(alert.level, alert.farmer.lang, recordUrl) : null,
        el("p", {}, [el("a", { href: recordUrl, target: "_blank", rel: "noopener", text: "📄 Frost record for this alert" })]),
      );
      setAckState(alert.status, alert.confirmed_via);
      $("ack-btn").onclick = async () => {
        $("ack-btn").disabled = true;
        try { setAckState((await api("/alerts/" + encodeURIComponent(id) + "/ack", { method: "POST", body: "{}" })).status); }
        catch (e) { $("ack-status").textContent = e.message; $("ack-btn").disabled = false; }
      };
    } catch (e) {
      $("alert-title").textContent = "Alert not found";
      $("alert-text").textContent = e.message;
      $("ack-btn").hidden = true;
    }
  }

  function setAckState(status, via) {
    const btn = $("ack-btn"), out = $("ack-status");
    btn.hidden = false;
    if (status === "ACKED") { btn.disabled = true; out.textContent = (via === "phone" ? "✔ Confirmed by phone call. " : "✔ Confirmed. ") + "धन्यवाद · ਧੰਨਵਾਦ"; }
    else if (status === "ESCALATED") { btn.disabled = true; out.textContent = "No reply in time: the village volunteer has been told."; }
    else { btn.disabled = false; out.textContent = ""; }
  }

  // ---------- wiring ----------
  function setLang(lang) {
    state.lang = lang;
    document.querySelectorAll(".lang button").forEach((b) => b.classList.toggle("active", b.dataset.lang === lang));
    document.documentElement.lang = lang;
    fillAskAreas();
    if (state.night) renderCards();
  }

  function fillAskAreas() {
    const select = $("ask-area"), current = select.value;
    const options = state.areas.map((a) => el("option", { value: a.id, text: a.name[state.lang] + (state.lang !== "en" ? " · " + a.name.en : "") }));
    if (state.village) options.unshift(el("option", { value: "village", text: "📍 " + state.village.name }));
    select.replaceChildren(...options);
    if (current && [...select.options].some((o) => o.value === current)) select.value = current;
  }

  function setMode(replay) {
    $("tab-live").classList.toggle("active", !replay);
    $("tab-replay").classList.toggle("active", replay);
    $("replay-controls").hidden = !replay;
    if (!replay) loadNight(null);
    else if ($("night-select").value) loadNight($("night-select").value);
  }

  async function start() {
    document.querySelectorAll(".lang button").forEach((b) => b.addEventListener("click", () => setLang(b.dataset.lang)));
    $("tab-live").addEventListener("click", () => setMode(false));
    $("tab-replay").addEventListener("click", () => setMode(true));
    $("night-select").addEventListener("change", (e) => e.target.value && loadNight(e.target.value));
    $("night-date").addEventListener("change", (e) => e.target.value && loadNight(e.target.value));
    $("ask-btn").addEventListener("click", askText);
    $("ask-text").addEventListener("keydown", (e) => e.key === "Enter" && askText());
    $("mic-btn").addEventListener("click", toggleMic);
    $("vc-btn").addEventListener("click", searchVillage);
    $("vc-text").addEventListener("keydown", (e) => e.key === "Enter" && searchVillage());
    $("night-date").max = new Date(Date.now() - 6 * 86400000).toISOString().slice(0, 10);

    const route = location.hash.match(/^#\/alert\/([0-9a-f]{32})$/);
    if (route) return showAlert(route[1]);

    initMap();
    loadFrostNights();
    try {
      const meta = await api("/areas");
      state.areas = meta.areas;
      state.farmers = meta.farmers;
      fillAskAreas();
    } catch (e) {
      $("data-source").textContent = "API unavailable: " + e.message;
      return;
    }
    loadNight(null);
  }

  window.addEventListener("hashchange", () => location.reload());
  start();
})();
