// Soak page driver: one headless Chrome keeps the Rust UI open for N minutes and prints one JSON sample line every 30 s.
// usage: node soak_browser.mjs <ui-url> <minutes> [ctl-url]   (ctl-url = fake VM: then it also chats every 2 min and takes the VM down for 20 s every 5 min)
import { spawn } from 'node:child_process';
import fs from 'node:fs';
const [BASE, MIN, CTL] = [process.argv[2], +process.argv[3], process.argv[4]];
const port = 9600 + Math.floor(Math.random() * 150), prof = `/var/tmp/mgd-rustui-chrome-soak-${process.pid}`;
const sleep = ms => new Promise(r => setTimeout(r, ms));
const chrome = spawn('google-chrome', ['--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${prof}`, '--no-first-run', '--disable-extensions', '--window-size=1280,800', '--enable-precise-memory-info', 'about:blank'], { stdio: 'ignore' });
const ctl = async p => { try { return await (await fetch(CTL + p)).text(); } catch (e) { return 'ERR'; } };
let ws, id = 0; const pend = new Map(); const errs = [];
const cdp = (method, params = {}) => new Promise(r => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async x => { try { return (await cdp('Runtime.evaluate', { expression: x, returnByValue: true, awaitPromise: true })).result?.result?.value; } catch { return null; } };
function rss() { let r = 0; for (const pid of fs.readdirSync('/proc').filter(x => /^\d+$/.test(x))) { try { const c = fs.readFileSync(`/proc/${pid}/cmdline`, 'utf8'); if (c.includes(prof) && c.includes('--type=renderer')) r += +fs.readFileSync(`/proc/${pid}/statm`, 'utf8').split(' ')[1] * 4; } catch {} } return +(r / 1024).toFixed(1); }
try {
  let list; for (let i = 0; i < 80; i++) { try { list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json(); break; } catch { await sleep(250); } }
  ws = new WebSocket(list.find(t => t.type === 'page').webSocketDebuggerUrl); await new Promise(r => ws.onopen = r);
  ws.onmessage = e => { const m = JSON.parse(e.data); if (m.id && pend.has(m.id)) { pend.get(m.id)(m); pend.delete(m.id); } else if (m.method === 'Runtime.exceptionThrown') errs.push('EXC ' + (m.params.exceptionDetails.exception?.description || '').slice(0, 120)); };
  await cdp('Runtime.enable'); await cdp('Page.enable'); await cdp('Performance.enable');
  await cdp('Page.navigate', { url: BASE + '/' });
  if (process.env.SOAK_POLL_SCALE) { await ev(`localStorage.setItem('mgdrust.poll_scale','${+process.env.SOAK_POLL_SCALE}')`); await cdp('Page.navigate', { url: BASE + '/' }); }   // accelerated polling (fake VM only)
  await ev(`new Promise(r=>setTimeout(r,3000))`);
  await ev(`document.querySelectorAll('[role=tab]')[1].click()`);   // stream tab open: its poll loop runs the whole soak
  const t0 = Date.now(); let chats = { started: 0, done: 0 }, outs = { induced: 0, recovered: 0, max_s: 0 }, lastChat = -1, lastOut = -1, lastAdd = -1;
  while ((Date.now() - t0) / 60000 < MIN) {
    const el = (Date.now() - t0) / 1000;
    if (CTL) {
      if (el - lastAdd >= 10) { lastAdd = el; await ctl('/add?n=6'); }   // accelerated: a thought every ~1.7 s (production: one per ~3 min), fills the stream window and the store cap within the run
      if (el - lastChat >= 120) { lastChat = el; await ev(`document.querySelectorAll('[role=tab]')[0].click()`); const idle = await ev(`document.querySelector('.bar .chip')?.innerText`); if (idle === 'bereit') { await ev(`(()=>{const i=document.getElementById('inp');i.value='STREAM soak';i.dispatchEvent(new Event('input',{bubbles:true}));document.querySelector('.send').click()})()`); chats.started++; } await sleep(20000); const c = await ev(`document.querySelector('.bar .chip')?.innerText`); if (c === 'bereit' && chats.started > chats.done) chats.done++; await ev(`document.querySelectorAll('[role=tab]')[1].click()`); }
      if (el - lastOut >= 300 && el > 150) { lastOut = el; outs.induced++; await ctl('/down'); await sleep(20000); const t1 = Date.now(); await ctl('/up'); for (let i = 0; i < 80; i++) { const p = await ev(`document.querySelector('.conn')?.innerText`); if (p && p.includes('bereit')) { outs.recovered++; outs.max_s = Math.max(outs.max_s, (Date.now() - t1) / 1000); break; } await sleep(500); } }
    }
    const m = Object.fromEntries(((await cdp('Performance.getMetrics')).result?.metrics || []).map(x => [x.name, x.value]));
    const pg = await ev(`JSON.stringify({heap:performance.memory?performance.memory.usedJSHeapSize/1048576:null,nodes:document.getElementsByTagName('*').length,chat_nodes:(document.getElementById('col')||document.body).getElementsByTagName('*').length,slog_nodes:(document.querySelector('.slog')||document.body).getElementsByTagName('*').length,msgs:document.querySelectorAll('.msg').length,bub:document.querySelectorAll('.bub').length,restarts:JSON.parse(sessionStorage.getItem('mgdrust.restarts')||'[]').length,beat_age:Date.now()-(window.__mgd_beat||0),pill:document.querySelector('.conn')?.innerText})`);
    console.log(JSON.stringify({ t: Math.round(el), renderer_mb: rss(), js_heap_mb: m.JSHeapUsedSize ? +(m.JSHeapUsedSize / 1048576).toFixed(1) : null, nodes: m.Nodes, listeners: m.JSEventListeners, page: pg ? JSON.parse(pg) : null, chats, outs, errors: errs.length }));
    await sleep(30000 - ((Date.now() - t0) % 30000));
  }
} finally { chrome.kill('SIGKILL'); await sleep(300); try { fs.rmSync(prof, { recursive: true, force: true }); } catch {} process.exit(0); }
