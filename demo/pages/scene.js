// Timing helpers for the scene pages: run things when a word is spoken in the narration.
window.SCENE = (function () {
  const P = window.__SCENE || { text: "", dur: 10 };
  const t0 = performance.now();
  const at = (sec, fn) => setTimeout(fn, Math.max(0, sec * 1000 - (performance.now() - t0)));
  const timeOf = (word) => {
    const i = P.text.toLowerCase().indexOf(word.toLowerCase());
    return i < 0 ? null : (i / Math.max(1, P.text.length)) * P.dur;
  };
  const when = (word, fn, lead = 0.25) => { const t = timeOf(word); if (t !== null) at(Math.max(0, t - lead), fn); };
  return { P, at, when, timeOf };
})();
