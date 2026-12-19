// Bootstrap + frame collector + panic supervisor (shared by all prototypes). ~40 lines, no framework.
const P = new URLSearchParams(location.search);
const DUR = +(P.get('dur') || 20), WARM = +(P.get('warm') || 2);
const B = window.__bench = { variant: P.get('v') || '?', frames: 0, deltas: [], panics: 0, done: false, recovery_ms: null };
if (P.get('t0')) B.recovery_ms = Date.now() - +P.get('t0');
// supervisor: a Rust panic (wasm trap) cannot revive itself, this loop does: reload the app, backoff 0.3 s
setInterval(() => {
  if (window.__mgd_panic) {
    B.panics++;
    const u = new URL(location.href); u.searchParams.set('t0', Date.now()); u.searchParams.delete('crash');
    window.__mgd_panic = null; location.replace(u);
  }
}, 100);
window.addEventListener('error', e => { window.__mgd_err = String(e.message || e); });
let last = 0, t_start = 0;
function frame(ts) {
  if (!t_start) t_start = ts;
  if (last && ts - t_start > WARM * 1000) { B.deltas.push(ts - last); B.frames++; }
  last = ts;
  if ((ts - t_start) / 1000 < DUR + WARM) requestAnimationFrame(frame); else finish();
}
function finish() {
  const d = B.deltas.slice().sort((a, b) => a - b), q = p => d[Math.min(d.length - 1, Math.floor(p * d.length))] || 0;
  const total = B.deltas.reduce((a, b) => a + b, 0);
  B.summary = { frames: d.length, fps_avg: +(d.length / (total / 1000)).toFixed(1), p50: +q(.5).toFixed(2), p95: +q(.95).toFixed(2), p99: +q(.99).toFixed(2), max: +d[d.length - 1].toFixed(1), over33: d.filter(x => x > 33.4).length, over50: d.filter(x => x > 50).length, over100: d.filter(x => x > 100).length, heap_mb: performance.memory ? +(performance.memory.usedJSHeapSize / 1048576).toFixed(1) : null, panics: B.panics, recovery_ms: B.recovery_ms };
  B.deltas = []; B.done = true; document.title = 'BENCH-DONE';
}
const v = P.get('v');
if (v === 'js') { import('/app/js/app.js'); requestAnimationFrame(frame); }
else if (v === 'leptos') { import('/app/leptos/proto-leptos.js').then(m => m.default('/app/leptos/proto-leptos_bg.wasm')).then(() => requestAnimationFrame(frame)); }
else if (v === 'egui') { import('/app/egui/proto-egui.js').then(m => m.default('/app/egui/proto-egui_bg.wasm')).then(() => requestAnimationFrame(frame)); }
