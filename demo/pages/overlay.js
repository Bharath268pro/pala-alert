// Injected into every recorded page (local scene pages and the live app) by demo/record.py.
// 1) caption bar: the scene's narration, sentence by sentence, timed by character count
// 2) privacy: masks anything that looks like an email address
// Parameters arrive as window.__SCENE = {text, dur} (set by an init script before this runs).
(function () {
  const P = window.__SCENE || {};
  const start = () => Number(localStorage.getItem("__sceneStart") || Date.now());
  const sentences = (P.text || "").match(/[^.!?;:]+[.!?;:]*/g) || [];
  const total = sentences.reduce((n, s) => n + s.length, 0) || 1;
  let acc = 0;
  const cues = sentences.map((s) => { const c = { t: (acc / total) * (P.dur || 1), s: s.trim() }; acc += s.length; return c; });

  function mount() {
    if (!document.body || document.getElementById("__cap")) return;
    const st = document.createElement("style");
    st.textContent = "#__cap{position:fixed;left:50%;bottom:1.9vw;transform:translateX(-50%);max-width:78vw;z-index:2147483647;" +
      "background:rgba(7,11,20,.86);color:#fff;font:600 1.56vw/1.35 'Segoe UI',system-ui,sans-serif;padding:.73vw 1.46vw;border-radius:.73vw;" +
      "border-left:6px solid #ff9900;text-align:center;box-shadow:0 8px 30px rgba(0,0,0,.4);pointer-events:none}" +
      "#__cap:empty{display:none}";
    document.head.appendChild(st);
    const cap = document.createElement("div");
    cap.id = "__cap";
    document.body.appendChild(cap);
    setInterval(() => {
      const t = (Date.now() - start()) / 1000;
      let cur = "";
      for (const c of cues) if (t >= c.t) cur = c.s;
      if (cap.textContent !== cur) cap.textContent = cur;
    }, 100);
  }

  const EMAIL = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;
  function mask() {
    if (!document.body) return;
    const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = w.nextNode())) if (EMAIL.test(n.nodeValue)) n.nodeValue = n.nodeValue.replace(EMAIL, (m) => m[0] + "•••@•••");
    document.querySelectorAll("input[type=email]").forEach((i) => { if (i.value) i.value = ""; });
  }

  document.addEventListener("DOMContentLoaded", () => { mount(); mask(); setInterval(mask, 150); });
  if (document.readyState !== "loading") { mount(); mask(); setInterval(mask, 150); }
})();
