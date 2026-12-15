// node bench.mjs <url> [throttle=1] [timeoutS=90]   -> one JSON line with frame stats, CPU, RSS per chrome process type.
// Headless Chrome (own profile under /var/tmp), CDP over the node-22 built-in WebSocket. No screenshots.
import { spawn } from 'node:child_process';
import fs from 'node:fs';
const url = process.argv[2], throttle = +(process.argv[3] || 1), tmo = +(process.argv[4] || 90) * 1000;
const port = 9300 + Math.floor(Math.random() * 500), prof = `/var/tmp/mgd-rustui-chrome-${process.pid}`;
const chrome = spawn('google-chrome', ['--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${prof}`, '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--window-size=1280,800', '--enable-precise-memory-info', ...(process.env.BENCH_FLAGS ? process.env.BENCH_FLAGS.split(' ') : []), 'about:blank'], { stdio: 'ignore' });
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function jget(p) { for (let i = 0; i < 60; i++) { try { return await (await fetch(`http://127.0.0.1:${port}${p}`)).json(); } catch { await sleep(250); } } throw new Error('chrome did not start'); }
function procs() { // all processes of this chrome (profile in cmdline)
  const out = [];
  for (const pid of fs.readdirSync('/proc').filter(x => /^\d+$/.test(x))) {
    try {
      const cmd = fs.readFileSync(`/proc/${pid}/cmdline`, 'utf8');
      if (!cmd.includes(prof)) continue;
      const type = (cmd.match(/--type=([a-z-]+)/) || [, 'browser'])[1];
      const st = fs.readFileSync(`/proc/${pid}/stat`, 'utf8').split(') ')[1].split(' ');
      const rss = +fs.readFileSync(`/proc/${pid}/statm`, 'utf8').split(' ')[1] * 4;
      out.push({ pid: +pid, type, rss_kb: rss, cpu_ticks: +st[11] + +st[12] });
    } catch {}
  }
  return out;
}
const sum = (ps, t) => ps.filter(p => !t || p.type === t).reduce((a, p) => a + p.rss_kb, 0);
const cpu = (ps, t) => ps.filter(p => p.type === t).reduce((a, p) => a + p.cpu_ticks, 0);
try {
  const targets = await jget('/json/list'); const page = targets.find(t => t.type === 'page');
  const ws = new WebSocket(page.webSocketDebuggerUrl); await new Promise(r => ws.onopen = r);
  let id = 0; const pend = new Map();
  ws.onmessage = e => { const m = JSON.parse(e.data); if (m.id && pend.has(m.id)) { pend.get(m.id)(m); pend.delete(m.id); } };
  const cdp = (method, params = {}) => new Promise(r => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
  const ev = async x => (await cdp('Runtime.evaluate', { expression: x, returnByValue: true, awaitPromise: true })).result?.result?.value;
  await cdp('Performance.enable'); await cdp('Page.enable');
  if (throttle > 1) await cdp('Emulation.setCPUThrottlingRate', { rate: throttle });
  await cdp('Emulation.setDeviceMetricsOverride', { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  const t0 = Date.now();
  await cdp('Page.navigate', { url });
  const rssSeries = []; let m0 = null, cpu0 = null, done = false, res = null;
  while (Date.now() - t0 < tmo) {
    await sleep(2000);
    let b; try { b = await ev('window.__bench ? JSON.stringify({done:window.__bench.done,s:window.__bench.summary||null,n:window.__bench.frames,p:window.__bench.panics}) : "null"'); } catch { b = null; }
    const ps = procs(); rssSeries.push({ t: Math.round((Date.now() - t0) / 1000), renderer_mb: +(sum(ps, 'renderer') / 1024).toFixed(1), gpu_mb: +(sum(ps, 'gpu-process') / 1024).toFixed(1) });
    if (!b || b === 'null') continue;
    const j = JSON.parse(b);
    if (j.n > 0 && !m0) { m0 = Object.fromEntries((await cdp('Performance.getMetrics')).result.metrics.map(x => [x.name, x.value])); cpu0 = { r: cpu(ps, 'renderer'), g: cpu(ps, 'gpu-process'), t: Date.now() }; }
    if (j.done) { res = j.s; break; }
  }
  const m1 = Object.fromEntries((await cdp('Performance.getMetrics')).result.metrics.map(x => [x.name, x.value]));
  const ps = procs(); const wall = (Date.now() - cpu0.t) / 1000;
  const gl = await ev('(()=>{try{const c=document.createElement("canvas").getContext("webgl");const e=c.getExtension("WEBGL_debug_renderer_info");return c.getParameter(e.UNMASKED_RENDERER_WEBGL)}catch(e){return "none"}})()');
  const out = {
    url, throttle, ok: !!res, summary: res, gl_renderer: gl, js_err: await ev('window.__mgd_err||null'),
    main_thread_ms: m0 ? { task: Math.round((m1.TaskDuration - m0.TaskDuration) * 1000), script: Math.round((m1.ScriptDuration - m0.ScriptDuration) * 1000), layout: Math.round((m1.LayoutDuration - m0.LayoutDuration) * 1000), style: Math.round((m1.RecalcStyleDuration - m0.RecalcStyleDuration) * 1000) } : null,
    renderer_cpu_pct: cpu0 ? +(((cpu(ps, 'renderer') - cpu0.r) / 100 / wall) * 100).toFixed(1) : null,
    gpu_cpu_pct: cpu0 ? +(((cpu(ps, 'gpu-process') - cpu0.g) / 100 / wall) * 100).toFixed(1) : null,
    rss_mb: { renderer_end: +(sum(ps, 'renderer') / 1024).toFixed(1), gpu_end: +(sum(ps, 'gpu-process') / 1024).toFixed(1), browser_end: +(sum(ps, 'browser') / 1024).toFixed(1), all_end: +(sum(ps) / 1024).toFixed(1) },
    rss_series: rssSeries,
  };
  console.log(JSON.stringify(out));
  ws.close();
} finally { chrome.kill('SIGKILL'); await sleep(300); try { fs.rmSync(prof, { recursive: true, force: true }); } catch {} }
