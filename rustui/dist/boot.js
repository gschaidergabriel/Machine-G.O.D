// Bootstrap + supervisor for the Rust/WASM client (the only JavaScript we ship besides the wasm-bindgen glue).
// A Rust panic is a wasm trap and cannot restart itself; this file does: panic flag -> restart, frozen heartbeat -> restart,
// load error -> retry with back-off. More than 5 restarts in 60 s = stop and offer a manual button (no restart storm).
const KEY = 'mgdrust.restarts';
const now = () => Date.now();
function restarts() { try { return JSON.parse(sessionStorage.getItem(KEY) || '[]').filter(t => now() - t < 60000); } catch { return []; } }
function restart(why) {
  const r = restarts(); r.push(now()); try { sessionStorage.setItem(KEY, JSON.stringify(r)); } catch {}
  if (r.length > 5) {
    document.body.innerHTML = '<div style="padding:2em;color:#ececf0;font:16px system-ui">Machine God ist mehrfach abgestürzt (' + String(why).slice(0, 200).replace(/</g, '&lt;') + ').<br><br><button onclick="sessionStorage.removeItem(\'' + KEY + '\');location.reload()">Neu starten</button></div>';
    return;
  }
  const u = new URL(location.href); u.searchParams.delete('crashtest'); u.searchParams.delete('stalltest');   // test hooks fire once
  setTimeout(() => location.replace(u), 300 * r.length);
}
window.addEventListener('error', e => { if (/unreachable|RuntimeError|memory access/i.test(String(e.message))) restart(e.message); });
window.addEventListener('unhandledrejection', e => { if (/unreachable|RuntimeError/i.test(String(e.reason))) restart(e.reason); });
setInterval(() => { if (window.__mgd_panic) { const m = window.__mgd_panic; window.__mgd_panic = null; restart(m); } }, 200);
let started = now();
setInterval(() => {   // heartbeat: the app writes window.__mgd_beat every second; hidden tabs are throttled, so be patient there
  const limit = document.hidden ? 120000 : 15000, last = window.__mgd_beat || started;
  if (now() - last > limit) restart('heartbeat lost');
}, 3000);
(async () => {
  for (let i = 0; i < 8; i++) {
    try {
      const m = await import('/app/pkg/mgd-rustui-client.js');
      await m.default({ module_or_path: '/app/pkg/mgd-rustui-client_bg.wasm' });
      document.getElementById('boot')?.remove();
      started = now();
      return;
    } catch (e) {
      if (window.__mgd_panic) return;   // the panic watcher restarts
      document.getElementById('boot').textContent = 'Machine God startet… (Versuch ' + (i + 2) + ')';
      await new Promise(r => setTimeout(r, Math.min(15000, 1000 * 2 ** i)));
    }
  }
  document.getElementById('boot').innerHTML = 'Start fehlgeschlagen. <button onclick="location.reload()">Nochmal</button>';
})();
