/* Volunteer dashboard. Sign-in: Cognito hosted UI, authorization code flow with PKCE (no client secret).
   The ID token is kept in sessionStorage only and sent as the Authorization header to /admin/*. */
(function () {
  "use strict";

  const CFG = window.PALA_CONFIG || {};
  const API = (CFG.api || "/api").replace(/\/$/, "");
  const REDIRECT = location.origin + location.pathname;
  const LANG_NAME = { pa: "Punjabi", hi: "Hindi", en: "English" };
  const $ = (id) => document.getElementById(id);
  let chosenPlace = null;
  let refreshTimer = null;

  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    Object.entries(attrs || {}).forEach(([k, v]) => {
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = v;
      else node.setAttribute(k, v);
    });
    (children || []).forEach((c) => c && node.appendChild(typeof c === "string" ? document.createTextNode(c) : c));
    return node;
  }

  // ---------- PKCE sign-in ----------
  const b64url = (bytes) => btoa(String.fromCharCode(...new Uint8Array(bytes))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  const randomString = (n) => b64url(crypto.getRandomValues(new Uint8Array(n)));

  async function signIn() {
    if (!CFG.cognitoDomain || !CFG.clientId) { $("signin-error").textContent = "Sign-in is not configured for this deployment."; return; }
    const verifier = randomString(48), stateValue = randomString(16);
    sessionStorage.setItem("pkce_verifier", verifier);
    sessionStorage.setItem("pkce_state", stateValue);
    const challenge = b64url(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier)));
    location.assign(CFG.cognitoDomain + "/oauth2/authorize?" + new URLSearchParams({
      response_type: "code", client_id: CFG.clientId, redirect_uri: REDIRECT,
      scope: "openid email profile", code_challenge_method: "S256", code_challenge: challenge, state: stateValue,
    }));
  }

  async function finishSignIn(code, returnedState) {
    const verifier = sessionStorage.getItem("pkce_verifier");
    if (!verifier || returnedState !== sessionStorage.getItem("pkce_state")) throw new Error("Sign-in state did not match. Please try again.");
    const res = await fetch(CFG.cognitoDomain + "/oauth2/token", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({ grant_type: "authorization_code", client_id: CFG.clientId, code, redirect_uri: REDIRECT, code_verifier: verifier }),
    });
    const body = await res.json();
    if (!res.ok) throw new Error(body.error_description || body.error || "token exchange failed");
    sessionStorage.setItem("id_token", body.id_token);
    sessionStorage.removeItem("pkce_verifier");
    sessionStorage.removeItem("pkce_state");
  }

  function claims() {
    const token = sessionStorage.getItem("id_token");
    if (!token) return null;
    try {
      const payload = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
      if (payload.exp * 1000 < Date.now() + 30000) { sessionStorage.removeItem("id_token"); return null; }
      return payload;
    } catch (e) { return null; }
  }

  function signOut() {
    sessionStorage.removeItem("id_token");
    location.assign(CFG.cognitoDomain + "/logout?" + new URLSearchParams({ client_id: CFG.clientId, logout_uri: REDIRECT }));
  }

  async function adminApi(path, options) {
    const res = await fetch(API + "/admin" + path, {
      ...options,
      headers: { "Content-Type": "application/json", Authorization: sessionStorage.getItem("id_token") || "" },
    });
    const body = await res.json().catch(() => ({}));
    if (res.status === 401) { sessionStorage.removeItem("id_token"); showSignIn("Your session ended. Please sign in again."); throw new Error("signed out"); }
    if (!res.ok) throw new Error(body.error || body.message || "Request failed (" + res.status + ")");
    return body;
  }

  // ---------- alerts ----------
  function leadText(a) {
    if (a.lead_hours_sent !== undefined && a.lead_hours_sent !== null) {
      return a.lead_hours_sent + " h" + (a.lead_hours_confirmed !== undefined && a.lead_hours_confirmed !== null ? " · confirmed " + a.lead_hours_confirmed + " h" : "");
    }
    return a.planned_lead_hours !== undefined && a.planned_lead_hours !== null ? a.planned_lead_hours + " h (planned)" : "";
  }

  function istToday() {
    const now = new Date(Date.now() + 5.5 * 3600000);
    if (now.getUTCHours() < 8) now.setUTCDate(now.getUTCDate() - 1); // before 08:00 IST it's still last night
    return now.toISOString().slice(0, 10);
  }

  async function loadAlerts() {
    const night = $("alerts-night").value || istToday();
    try {
      const { alerts } = await adminApi("/alerts?night=" + encodeURIComponent(night));
      const counts = { SENT: 0, ACKED: 0, ESCALATED: 0, PREPARED: 0 };
      alerts.forEach((a) => { counts[a.status] = (counts[a.status] || 0) + 1; });
      $("alert-counts").replaceChildren(
        el("span", {}, [el("b", { text: String(alerts.length) }), "alerts"]),
        el("span", {}, [el("b", { text: String(counts.SENT) }), "waiting for farmer"]),
        el("span", {}, [el("b", { text: String(counts.ACKED) }), "confirmed"]),
        el("span", {}, [el("b", { text: String(counts.ESCALATED) }), "escalated to volunteer"]),
      );
      $("alerts-body").replaceChildren(...(alerts.length ? alerts.map((a) => el("tr", {}, [
        el("td", { text: (a.created_at || "").slice(11, 16) }),
        el("td", {}, [a.farmer.name, a.farmer.simulated ? el("span", { class: "sim", text: "SIMULATED" }) : null]),
        el("td", { text: (a.place && a.place.name) || a.area.name.en }),
        el("td", {}, [el("span", { class: "risk " + a.level, text: a.level })]),
        el("td", {}, [el("span", { class: "status-badge " + a.status, text: a.status })]),
        el("td", { text: a.min_temp_c !== null ? a.min_temp_c + " °C" : "" }),
        el("td", { text: a.irrigate_by || "" }),
        el("td", { text: leadText(a) }),
        CALLS_ON ? el("td", { text: callText(a), title: (a.call && a.call.reason) || "" }) : null,
        el("td", {}, [
          el("a", { href: "index.html#/alert/" + a.id, target: "_blank", rel: "noopener", text: "Alert" }), " · ",
          el("a", { href: "record.html?alert=" + a.id, target: "_blank", rel: "noopener", text: "Record" }),
          a.pump_requested ? el("span", { class: "sim", text: "💧 pump" }) : null,
        ]),
      ])) : [el("tr", {}, [el("td", { colspan: "10", class: "hint", text: "No alerts for the night of " + night + "." })])]));
    } catch (e) {
      if (e.message !== "signed out") $("alert-counts").textContent = "Could not load alerts: " + e.message;
    }
  }

  async function run(replayNight) {
    const status = $("run-status");
    status.textContent = "Starting the check…";
    try {
      await adminApi("/run", { method: "POST", body: JSON.stringify(replayNight ? { replay_night: replayNight } : {}) });
      status.textContent = (replayNight ? "Replay of " + replayNight : "Tonight's check") +
        " started. Alerts appear below within about 30 seconds; unconfirmed alerts escalate after the timeout.";
      $("alerts-night").value = replayNight || istToday();
      setTimeout(loadAlerts, 8000);
    } catch (e) {
      status.textContent = "Could not start: " + e.message;
    }
  }

  const CALL_TEXT = {
    STARTED: "📞 Called", CONFIRMED: "✔ Confirmed by phone", NO_ANSWER: "No answer",
    BLOCKED: "⛔ Blocked: India not yet allow-listed", FAILED: "Call failed", DISABLED: "Calls off",
  };
  function callText(a) {
    if (a.confirmed_via === "phone") return CALL_TEXT.CONFIRMED;
    return a.call ? CALL_TEXT[a.call.status] || a.call.status : "—";
  }

  // Phone calls (Amazon Connect) only exist when the stack was deployed with them (not on AISPL accounts).
  const CALLS_ON = !!(window.PALA_CONFIG && window.PALA_CONFIG.calls);

  // ---------- farmers ----------
  async function loadFarmers() {
    try {
      const { farmers } = await adminApi("/farmers");
      $("farmers-body").replaceChildren(...farmers.map((f) => {
        const del = el("button", { class: "btn danger", text: "Remove" });
        del.addEventListener("click", async () => {
          if (!confirm("Remove " + f.name + "? They will stop getting alerts.")) return;
          del.disabled = true;
          try { await adminApi("/farmers/" + encodeURIComponent(f.id), { method: "DELETE" }); loadFarmers(); }
          catch (e) { alert(e.message); del.disabled = false; }
        });
        const email = !f.email ? "—" : (f.subscription_arn && f.subscription_arn.startsWith("arn:") ? "✔ " : "⏳ ") + f.email;
        return el("tr", {}, [
          el("td", {}, [f.name, f.simulated ? el("span", { class: "sim", text: "SIMULATED" }) : null, el("div", { class: "sub", text: f.id })]),
          el("td", { text: f.place.title || f.place.name, title: f.place.lat + ", " + f.place.lon }),
          el("td", { text: LANG_NAME[f.lang] || f.lang }),
          el("td", { text: email, title: "⏳ means the farmer has not yet clicked the AWS confirmation email" }),
          CALLS_ON ? el("td", { text: f.phone ? "📞 " + f.phone.slice(0, 3) + " ••••• " + f.phone.slice(-4) : "—" }) : null,
          el("td", {}, [deviceCell(f)]),
          el("td", { text: (f.created_at || "").slice(0, 10) }),
          el("td", {}, [del]),
        ]);
      }));
    } catch (e) {
      if (e.message !== "signed out") $("farmers-body").replaceChildren(el("tr", {}, [el("td", { colspan: "8", text: "Could not load farmers: " + e.message })]));
    }
  }

  function deviceCell(f) {
    const box = el("div", {});
    const setDevice = async (auto, button) => {
      button.disabled = true;
      try { await adminApi("/farmers/" + encodeURIComponent(f.id) + "/device", { method: "POST", body: JSON.stringify({ auto_irrigation: auto }) }); loadFarmers(); }
      catch (e) { alert(e.message); button.disabled = false; }
    };
    if (!f.device) {
      const add = el("button", { class: "btn", text: "Add sensor" });
      add.addEventListener("click", () => setDevice(false, add));
      box.appendChild(add);
      return box;
    }
    const s = f.sensor;
    if (s) {
      const ageMin = Math.round((Date.now() / 1000 - s.ts) / 60);
      box.appendChild(el("div", { text: (s.source || "SENSOR") + " " + s.air_c + " °C air" + (s.leaf_c !== undefined ? (s.source === "VIRTUAL" ? ", ground " : ", leaf ") + s.leaf_c + " °C" : "") + (s.rh_pct !== undefined ? ", RH " + s.rh_pct + " %" : "") }));
      box.appendChild(el("div", { class: "sub", text: ageMin <= 60 ? ageMin + " min ago (used for alerts)" : "last reading " + Math.round(ageMin / 60) + " h ago (too old to use)" }));
    } else {
      box.appendChild(el("div", { class: "sub", text: "No readings yet · " + f.device.thing }));
    }
    const pump = f.shadow && (f.shadow.reported.pump || f.shadow.desired.pump);
    if (pump) box.appendChild(el("div", { text: "💧 pump " + (f.shadow.reported.pump ? f.shadow.reported.pump + (f.shadow.reported.virtual ? " (virtual pump)" : "") : "requested " + f.shadow.desired.pump) }));
    const toggle = el("button", { class: "btn", text: f.device.auto_irrigation ? "Auto-irrigation ON · turn off" : "Auto-irrigation OFF · turn on" });
    toggle.addEventListener("click", () => setDevice(!f.device.auto_irrigation, toggle));
    box.appendChild(toggle);
    return box;
  }

  // ---------- state bulletins ----------
  let stateNames = {};
  async function loadBulletins() {
    try {
      const { subscriptions, states } = await adminApi("/bulletins");
      if (!Object.keys(stateNames).length) {
        stateNames = Object.fromEntries(states.map((s) => [s.id, s.name.en]));
        $("b-state").replaceChildren(...states.map((s) => el("option", { value: s.id, text: s.name.en + " · " + s.name.hi })));
        $("b-state").value = "PB";
      }
      $("b-form").querySelector("button").disabled = false;
      $("b-body").replaceChildren(...(subscriptions.length ? subscriptions.map((s) => el("tr", {}, [
        el("td", { text: s.email }),
        el("td", { text: s.state ? stateNames[s.state] || s.state : "(confirm the email to see the state)" }),
        el("td", { text: s.confirmed ? "✔ confirmed" : "⏳ waiting for confirmation click" }),
      ])) : [el("tr", {}, [el("td", { colspan: "3", class: "hint", text: "No subscriptions yet." })])]));
    } catch (e) {
      if (e.message !== "signed out") $("b-status").textContent = "Could not load the state list (" + e.message + "). Reload the page to try again.";
    }
  }

  async function subscribeBulletin(ev) {
    ev.preventDefault();
    if (!$("b-state").value) {
      $("b-status").textContent = "The state list hasn't loaded yet. Reload the page, then pick a state.";
      return;
    }
    try {
      const res = await adminApi("/bulletins", { method: "POST", body: JSON.stringify({ state: $("b-state").value, email: $("b-email").value }) });
      $("b-status").textContent = "AWS has emailed " + res.email + " a confirmation link for " + (stateNames[res.state] || res.state) + " bulletins.";
      $("b-form").reset();
      $("b-state").value = res.state;
      loadBulletins();
    } catch (e) {
      $("b-status").textContent = "Could not subscribe: " + e.message;
    }
  }

  async function searchVillage() {
    const q = $("f-village").value.trim();
    if (q.length < 2) return;
    const box = $("f-results");
    box.replaceChildren(el("p", { class: "hint", text: "Searching…" }));
    try {
      const res = await fetch(API + "/places?" + new URLSearchParams({ q }));
      const { results, error } = await res.json();
      if (!res.ok) throw new Error(error || "search failed");
      box.replaceChildren(...(results.length ? results.map((r) => {
        const b = el("button", { type: "button", class: "btn vc-result", text: r.title });
        b.addEventListener("click", () => {
          chosenPlace = r;
          box.replaceChildren();
          $("f-chosen").textContent = "Village: " + r.title + " (" + r.lat + ", " + r.lon + ")";
          $("f-add").disabled = false;
        });
        return b;
      }) : [el("p", { class: "hint", text: "No match in India." })]));
    } catch (e) {
      box.replaceChildren(el("p", { class: "hint", text: "Search failed: " + e.message }));
    }
  }

  async function addFarmer(ev) {
    ev.preventDefault();
    if (!chosenPlace) { $("f-chosen").textContent = "Choose a village first."; return; }
    $("f-add").disabled = true;
    try {
      const farmer = await adminApi("/farmers", {
        method: "POST",
        body: JSON.stringify({ name: $("f-name").value, lang: $("f-lang").value, place: chosenPlace, email: $("f-email").value || null, phone: CALLS_ON ? $("f-phone").value || null : null }),
      });
      $("f-chosen").textContent = "Added " + farmer.name + (farmer.email ? ". AWS has emailed " + farmer.email + " a confirmation link; alerts start once it's clicked." : ".");
      $("farmer-form").reset();
      chosenPlace = null;
      loadFarmers();
    } catch (e) {
      $("f-chosen").textContent = "Could not add: " + e.message;
      $("f-add").disabled = false;
    }
  }

  async function loadReplayNights() {
    try {
      const data = await fetch("frost-nights.json").then((r) => r.json());
      $("replay-night").replaceChildren(...data.nights.map((n) =>
        el("option", { value: n.night, text: n.night + " · " + (n.high ? n.high + " high, " : "") + n.moderate + " moderate" })));
    } catch (e) { /* optional */ }
  }

  // ---------- views ----------
  function showSignIn(message) {
    $("app-view").hidden = true;
    $("signin-view").hidden = false;
    $("signout").hidden = true;
    $("who").textContent = "";
    $("signin-error").textContent = message || "";
    if (refreshTimer) clearInterval(refreshTimer);
  }

  function showApp(user) {
    const groups = user["cognito:groups"] || [];
    if (!groups.includes("volunteers")) { showSignIn("Your account is not in the volunteers group yet."); return; }
    $("signin-view").hidden = true;
    $("app-view").hidden = false;
    $("signout").hidden = false;
    $("who").textContent = user.email || "";
    $("alerts-night").value = istToday();
    loadReplayNights();
    loadAlerts();
    loadFarmers();
    loadBulletins();
    refreshTimer = setInterval(loadAlerts, 15000);
  }

  async function start() {
    if (!CALLS_ON) document.querySelectorAll(".calls-only").forEach((n) => n.remove());
    $("signin").addEventListener("click", signIn);
    $("signout").addEventListener("click", signOut);
    $("run-tonight").addEventListener("click", () => run(null));
    $("run-replay").addEventListener("click", () => run($("replay-night").value));
    $("alerts-refresh").addEventListener("click", loadAlerts);
    $("alerts-night").addEventListener("change", loadAlerts);
    $("f-search").addEventListener("click", searchVillage);
    $("f-village").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); searchVillage(); } });
    $("farmer-form").addEventListener("submit", addFarmer);
    $("b-form").addEventListener("submit", subscribeBulletin);

    const q = new URLSearchParams(location.search);
    if (q.get("code")) {
      try { await finishSignIn(q.get("code"), q.get("state")); }
      catch (e) { showSignIn(e.message); return; }
      finally { history.replaceState(null, "", REDIRECT); }
    } else if (q.get("error")) {
      showSignIn(q.get("error_description") || q.get("error"));
      history.replaceState(null, "", REDIRECT);
      return;
    }
    const user = claims();
    if (user) showApp(user); else showSignIn();
  }

  start();
})();
