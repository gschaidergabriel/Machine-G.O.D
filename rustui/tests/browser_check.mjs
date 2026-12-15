// Browser checks for the Rust UI (headless Chrome over CDP, no screenshots, DOM/JS measurements only).
// usage: node browser_check.mjs <ui-base-url> <ctl-base-url> [only-substring]
// Prints one line per check:  CHECK <ID> PASS|FAIL <detail>
import { spawn } from 'node:child_process';
import fs from 'node:fs';

const BASE = process.argv[2], CTL = process.argv[3], ONLY = process.argv[4] || '';
const port = 9800 + Math.floor(Math.random() * 150), prof = `/var/tmp/mgd-rustui-chrome-chk-${process.pid}`;
const sleep = ms => new Promise(r => setTimeout(r, ms));
const chrome = spawn('google-chrome', ['--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${prof}`, '--no-first-run', '--no-default-browser-check', '--disable-extensions',
  '--window-size=1280,800', '--use-angle=gl', '--use-gl=angle', '--ignore-gpu-blocklist', 'about:blank'], { stdio: 'ignore' });
const ctl = async p => { try { return await (await fetch(CTL + p)).text(); } catch (e) { return 'ERR ' + e; } };

let ws, id = 0, errors = [], dialogText = 'Umbenannt';
const pend = new Map();
const cdp = (method, params = {}) => new Promise(r => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async x => { const r = (await cdp('Runtime.evaluate', { expression: x, returnByValue: true, awaitPromise: true })).result; if (r?.exceptionDetails) return 'EXC ' + r.exceptionDetails.text; return r?.result?.value; };
async function until(expr, ms = 15000, step = 150) { const t0 = Date.now(); while (Date.now() - t0 < ms) { try { const v = await ev(expr); if (v && !String(v).startsWith('EXC')) return v; } catch {} await sleep(step); } return false; }
const nav = async (url) => { errors = []; await cdp('Page.navigate', { url }); await sleep(300); };
const freshNav = async (path = '/') => { await nav(BASE + path); await ev(`localStorage.clear(); sessionStorage.clear()`); await nav(BASE + path); };
let results = [];
function rep(idn, ok, detail = '') { results.push([idn, ok]); console.log(`CHECK ${idn} ${ok ? 'PASS' : 'FAIL'} ${String(detail).replace(/\n/g, ' ').slice(0, 300)}`); }
const want = idn => !ONLY || idn.includes(ONLY);
const VK = { Enter: 13, ArrowUp: 38, ArrowRight: 39, ArrowLeft: 37, Home: 36, End: 35 };
const type = async (text) => { await ev(`(()=>{const i=document.getElementById('inp');i.focus();i.value=${JSON.stringify(text)};i.dispatchEvent(new Event('input',{bubbles:true}))})()`); };
const key = async (k, extra = {}) => { await cdp('Input.dispatchKeyEvent', { type: 'keyDown', key: k, code: k, windowsVirtualKeyCode: VK[k] || 0, ...extra }); await cdp('Input.dispatchKeyEvent', { type: 'keyUp', key: k, code: k, windowsVirtualKeyCode: VK[k] || 0 }); };
const send = async (text) => { await type(text); await ev(`document.querySelector('.send').click()`); };
const chatText = () => ev(`[...document.querySelectorAll('.col > .msg, .col > .tool, .col > .banner')].filter(m=>m.textContent.trim()).map(m=>(m.classList.contains('user')?'user':m.classList.contains('tool')?'tool':m.classList.contains('banner')?'err':'bot')+': '+m.textContent).join(' | ')`);
const keyc = async (k, mods = 2, vk = 0) => { await cdp('Input.dispatchKeyEvent', { type: 'keyDown', key: k, code: 'Key' + k.toUpperCase(), modifiers: mods, windowsVirtualKeyCode: vk || k.toUpperCase().charCodeAt(0) }); await cdp('Input.dispatchKeyEvent', { type: 'keyUp', key: k, code: 'Key' + k.toUpperCase(), modifiers: mods, windowsVirtualKeyCode: vk || k.toUpperCase().charCodeAt(0) }); };
const ready = (ms = 20000) => until(`document.querySelector('.conn')?.innerText.includes('bereit')`, ms);

try {
  let list; for (let i = 0; i < 80; i++) { try { list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json(); break; } catch { await sleep(250); } }
  ws = new WebSocket(list.find(t => t.type === 'page').webSocketDebuggerUrl); await new Promise(r => ws.onopen = r);
  ws.onmessage = e => { const m = JSON.parse(e.data); if (m.id && pend.has(m.id)) { pend.get(m.id)(m); pend.delete(m.id); }
    else if (m.method === 'Page.javascriptDialogOpening') { cdp('Page.handleJavaScriptDialog', { accept: true, promptText: dialogText }); }
    else if (m.method === 'Runtime.exceptionThrown') errors.push('EXC ' + (m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text).slice(0, 160));
    else if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') errors.push('console.error ' + (m.params.args[0]?.value || '').toString().slice(0, 160)); };
  await cdp('Runtime.enable'); await cdp('Page.enable');
  await cdp('Browser.grantPermissions', { permissions: ['clipboardReadWrite', 'clipboardSanitizedWrite'], origin: new URL(BASE).origin });
  await cdp('Emulation.setDeviceMetricsOverride', { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await ctl('/reset');

  // ---------- boot, models, connection pill, tabs, keyboard, a11y
  if (want('U')) {
    await nav(BASE + '/');
    const ok = await until(`document.querySelector('.conn')?.innerText.includes('bereit') && document.querySelectorAll('select option').length>=3`, 20000);
    rep('U-BOOT', !!ok, await ev(`document.querySelector('.conn')?.innerText`));
    rep('U-TABS', (await ev(`JSON.stringify([...document.querySelectorAll('.mtab')].map(t=>t.innerText.replace(/\\d+$/,'')))`)) === '["Chat","Consciousness Stream","OmniSearch","Omni Brain","Free API","Settings"]', 'tabs');
    rep('U-MODELS', (await ev(`document.querySelector('select').value`)) === 'omnipool-smallh' && (await ev(`document.querySelectorAll('optgroup').length`)) === 2, await ev(`document.querySelector('select').value`));
    await ev(`(()=>{const s=document.querySelector('.tools select');s.value='claude-sonnet-5-5';s.dispatchEvent(new Event('change',{bubbles:true}))})()`); await sleep(600);
    rep('U-MODEL-SET', JSON.parse(await ctl('/log')).some(x => x[0] === '/api/model?set=claude-sonnet-5-5'), 'POST /api/model?set=');
    rep('U-NOERR-BOOT', errors.length === 0, errors.join(' ; '));
    await nav(BASE + '/');
    await ready();
    await ev(`document.querySelector('[role=tab]').focus()`);
    await key('ArrowRight');
    const t2 = await until(`document.querySelectorAll('[role=tab]')[1].getAttribute('aria-selected')==='true' && document.querySelectorAll('[role=tab]')[0].tabIndex===-1`, 3000);
    await key('Home');
    const t1 = await until(`document.querySelectorAll('[role=tab]')[0].getAttribute('aria-selected')==='true'`, 3000);
    rep('U-KEYS-TABS', !!(t1 && t2), 'ArrowRight/Home roving tabindex + aria-selected');
    rep('U-A11Y', (await ev(`document.documentElement.lang==='de' && !!document.querySelector('[role=log][aria-live=polite]') && !!document.querySelector('a.skip') && !!document.querySelector('textarea[aria-label]')`)) === true, 'lang, role=log, skip link, labels');
  }

  // ---------- chat streaming (hot path), result dedupe, frame stats
  if (want('CHAT')) {
    await ctl('/reset'); await freshNav();
    await ready();
    await ev(`(()=>{window.__d=[];let l=0;const f=t=>{if(l)window.__d.push(t-l);l=t;window.__raf=requestAnimationFrame(f)};window.__raf=requestAnimationFrame(f)})()`);
    await key('Enter'); // empty input: nothing happens
    await type('STREAM bitte'); await key('Enter');
    const live = await until(`(()=>{const l=document.querySelector('.msg.live');return l&&!l.classList.contains('hidden')&&l.textContent.length>200})()`, 15000);
    rep('CHAT-STREAM-LIVE', !!live, 'live text visible while running, chars=' + await ev(`document.querySelector('.msg.live')?.textContent.length`));
    const chip = await ev(`document.querySelector('.bar .chip').innerText`);
    rep('CHAT-STATUS-CHIP', /arbeitet|sende/.test(chip), chip);
    const sendTxt = await ev(`document.querySelector('.send').getAttribute('aria-label')`);
    rep('CHAT-SEND-IS-STOP', sendTxt === 'Stop', sendTxt);
    const done = await until(`document.querySelector('.bar .chip').innerText==='bereit'`, 40000);
    await ev(`cancelAnimationFrame(window.__raf)`);
    const d = JSON.parse(await ev(`JSON.stringify(window.__d)`)).slice(5).sort((a, b) => a - b);
    const q = p => d[Math.min(d.length - 1, Math.floor(p * d.length))] || 0;
    const stats = { frames: d.length, p50: +q(.5).toFixed(1), p95: +q(.95).toFixed(1), p99: +q(.99).toFixed(1), max: +(d[d.length - 1] || 0).toFixed(1), over50: d.filter(x => x > 50).length, over100: d.filter(x => x > 100).length };
    console.log('STAT chat-stream-frames ' + JSON.stringify(stats));
    rep('CHAT-DONE', !!done, 'run ended, chip idle');
    const txt = await chatText();
    const nbot = (txt.match(/bot: /g) || []).length;
    rep('CHAT-TRANSCRIPT', /user: STREAM bitte/.test(txt) && nbot >= 1 && txt.includes('ENDE-MARKER'), `bot messages=${nbot} len=${txt.length}`);
    rep('CHAT-RESULT-DEDUPE', (txt.match(/ENDE-MARKER/g) || []).length === 1, 'final result repeats the last text: shown once, got ' + (txt.match(/ENDE-MARKER/g) || []).length);
    rep('CHAT-FRAMES-SMOOTH', stats.frames > 100 && stats.p95 <= 34 && stats.over100 === 0, JSON.stringify(stats));
    rep('CHAT-NOERR', errors.length === 0, errors.join(' ; '));
    const look = await ev(`(()=>{const g=(q,p)=>getComputedStyle(document.querySelector(q))[p];return JSON.stringify({bg:g('body','backgroundColor'),grid:g('.app','display'),font:g('body','fontFamily').includes('system-ui'),ub:g('.msg.user .b','borderTopLeftRadius'),bubble:g('.msg.user .b','borderTopRightRadius'),red:g('.btn-new','borderRadius'),wash:g('.si.on','backgroundColor'),cols:g('.app','gridTemplateColumns').split(' ').length})})()`);
    const lk = JSON.parse(look);
    rep('LOOK-DESK-THEME', lk.bg === 'rgb(11, 11, 13)' && lk.grid === 'grid' && lk.font && lk.ub === '14px' && lk.bubble === '14px' && lk.red === '10px' && lk.wash === 'rgb(39, 20, 22)' && lk.cols === 3, look);
    await ev(`document.getElementById('inp').value=''`);
    await ev(`document.getElementById('inp').focus()`);
    await key('ArrowUp');
    rep('CHAT-ARROWUP-RECALL', (await ev(`document.getElementById('inp').value`)) === 'STREAM bitte', await ev(`document.getElementById('inp').value`));
  }

  if (want('STOP')) {
    await ctl('/reset'); await freshNav();
    await ready();
    await send('LONG endlos');
    await until(`document.querySelector('.send').getAttribute('aria-label')==='Stop'`, 15000);
    await sleep(1500);
    await ev(`document.querySelector('.send').click()`);
    const stopped = await until(`document.querySelector('.bar .chip').innerText==='bereit'`, 20000);
    const txt = await chatText();
    rep('CHAT-STOP', !!stopped && txt.includes('Run stopped.') && (await ctl('/stats')).includes('"cancels": 1'), txt.slice(0, 120));
  }

  if (want('ERR')) {
    await ctl('/reset'); await freshNav();
    await ready();
    await ctl('/fail_next_send');
    await send('FAIL1 hallo');
    const banner = await until(`document.querySelector('.col .banner .tx')?.innerText`, 10000);
    rep('CHAT-ERROR-BANNER', typeof banner === 'string' && banner.length > 5, banner);
    await ev(`document.querySelector('.col .banner button').click()`);
    const ok = await until(`!document.querySelector('.col .banner') && document.querySelector('.bar .chip').innerText==='bereit' && document.querySelectorAll('.msg.user').length===1`, 20000);
    rep('CHAT-RETRY-ONCE', !!ok, 'retry works, exactly 1 user message: ' + await ev(`document.querySelectorAll('.msg.user').length`));
  }

  // ---------- reconnect: VM goes away and comes back; a run survives the outage
  if (want('RECON')) {
    await ctl('/reset'); await freshNav();
    await ready();
    await ctl('/down');
    const off = await until(`/VM aus/.test(document.querySelector('.conn').innerText) && document.querySelector('.netbar.show')`, 25000);
    rep('RECON-VM-AUS', !!off, await ev(`document.querySelector('.conn').innerText + ' / netbar=' + !!document.querySelector('.netbar.show')`));
    const cmd = await ev(`document.querySelector('.netbar code')?.innerText`);
    rep('RECON-HOWTO-CMD', cmd === 'mgd up', 'cmd=' + cmd);
    const cd = await ev(`document.querySelector('.netbar .nx').innerText`);
    rep('RECON-COUNTDOWN', /nächster Versuch in \d+ s/.test(cd), cd);
    const t0 = Date.now(); await ctl('/up');
    const back = await until(`/bereit/.test(document.querySelector('.conn').innerText) && !document.querySelector('.netbar.show')`, 40000);
    rep('RECON-BACK', !!back, `back in ${((Date.now() - t0) / 1000).toFixed(1)} s without reload`);
    const toast = await until(`document.querySelector('.toast.show')?.innerText`, 5000);
    rep('RECON-TOAST', typeof toast === 'string' && toast.includes('wieder da'), toast);
    await ctl('/starting');
    const st = await until(`/VM startet/.test(document.querySelector('.conn').innerText)`, 25000);
    rep('RECON-VM-STARTET', !!st, await ev(`document.querySelector('.conn').innerText`));
    await ctl('/ready');
    await until(`/bereit/.test(document.querySelector('.conn').innerText)`, 30000);
    await send('STREAM outage');
    await until(`document.querySelector('.msg.live') && document.querySelector('.msg.live').textContent.length>100`, 15000);
    await ctl('/down'); await sleep(4000);
    const rc = await ev(`document.querySelector('.bar .chip').innerText`);
    rep('RECON-RUN-RECONNECTING', /verbinde|arbeitet/.test(rc), 'chip during outage: ' + rc);
    await ctl('/up');
    const fin = await until(`document.querySelector('.bar .chip').innerText==='bereit'`, 60000);
    const txt = await chatText();
    rep('RECON-RUN-SURVIVES', !!fin && txt.includes('ENDE-MARKER'), 'run completed after the outage, len=' + txt.length);
  }

  // ---------- stream tab
  if (want('STREAM')) {
    await ctl('/reset'); await freshNav();
    await ev(`localStorage.setItem('mgdrust.unread_ms','1500'); localStorage.removeItem('mg.stream.seen')`);
    await nav(BASE + '/');
    await ready();
    await sleep(3500);   // first unread poll records the newest id as "seen"
    await ctl('/add?n=3');
    const badge = await until(`document.querySelector('.ub')?.innerText`, 15000);
    rep('STREAM-UNREAD-BADGE', badge === '3', 'badge=' + badge);
    await ev(`document.querySelectorAll('[role=tab]')[1].click()`);
    const items = await until(`document.querySelectorAll('.bub').length>=3 && document.querySelectorAll('.bub').length`, 15000);
    rep('STREAM-ITEMS', items >= 3, 'bubbles=' + items);
    rep('STREAM-BADGE-CLEARS', !(await ev(`document.querySelector('.ub')`)), 'badge gone after opening the tab');
    const chips = await ev(`JSON.stringify([...document.querySelectorAll('.chip2')].map(c=>c.innerText))`);
    rep('STREAM-CHIPS-COUNTS', /all \d+/.test(chips) && /identity self \d+/.test(chips) && /plan \d+/.test(chips), chips);
    const before = await ev(`document.querySelectorAll('.bub').length`);
    await ev(`[...document.querySelectorAll('.chip2')].find(c=>/^plan/.test(c.innerText)).click()`);
    await sleep(300);
    const after = await ev(`document.querySelectorAll('.bub').length`);
    rep('STREAM-CHIP-FILTER', after > 0 && after < before && (await ev(`document.querySelector('.shead .mode[role=status]').innerText`)).startsWith(after + ' of'), `${before} -> ${after}`);
    await ev(`[...document.querySelectorAll('.chip2')][0].click()`);
    await ev(`(()=>{const i=document.querySelector('.shead input[type=search]');i.value='zzz-nichts';i.dispatchEvent(new Event('input',{bubbles:true}))})()`);
    await sleep(300);
    rep('STREAM-TEXT-FILTER-EMPTY', (await ev(`document.querySelectorAll('.bub').length`)) === 0 && /no thought matches/.test(await ev(`document.querySelector('.slog').innerText`)), 'no-match line: bubs=' + (await ev(`document.querySelectorAll('.bub').length`)) + ' slog=' + (await ev(`document.querySelector('.slog').innerText.slice(0,80)`)));
    await ev(`(()=>{const i=document.querySelector('.shead input[type=search]');i.value='';i.dispatchEvent(new Event('input',{bubbles:true}))})()`);
    await sleep(300);
    const longBubble = await ev(`!!document.querySelector('.more')`);
    await ev(`document.querySelector('.more').click()`); await sleep(200);
    rep('STREAM-SHOW-MORE', longBubble && (await ev(`document.querySelector('.more').innerText`)) === 'Show less' && (await ev(`!document.querySelector('.bub .body.clip')||document.querySelectorAll('.bub .body.clip').length<document.querySelectorAll('.bub').length`)), 'long thought collapses/expands');
    rep('STREAM-RELTIME', /just now|min ago|h ago|older/.test(await ev(`document.querySelector('.bub .time').innerText`)), await ev(`document.querySelector('.bub .time').innerText`));
    // pause: new items must not arrive while paused
    const n0 = await ev(`document.querySelectorAll('.bub').length`);
    await ev(`document.querySelector('.shead button').click()`); await sleep(200);
    const pb = await ev(`document.querySelector('.shead button').innerText`);
    await ctl('/add?n=2'); await sleep(7000);
    const n1 = await ev(`document.querySelectorAll('.bub').length`);
    rep('STREAM-PAUSE', pb === 'Resume' && n1 === n0, `paused: ${n0} -> ${n1}`);
    await ev(`document.querySelector('.shead button').innerText==='Resume' && document.querySelector('.shead button').click()`);
    await ctl('/add?n=250'); await sleep(8000);
    const nb = await ev(`document.querySelectorAll('.bub').length`), eb = await ev(`document.querySelector('.slog .earlier')?.innerText`);
    rep('STREAM-WINDOWING', nb === 200 && /Show earlier thoughts \(\d+\)/.test(eb || ''), `bubbles ${nb}, button "${eb}"`);
    rep('STREAM-NOERR', errors.length === 0, errors.join(' ; '));
  }

  // ---------- resize 390..1920 (DOM measurement, no screenshot)
  if (want('RESIZE')) {
    await ctl('/reset'); await freshNav();
    await ready();
    const bad = [];
    for (const w of [390, 480, 600, 768, 900, 1024, 1280, 1440, 1920]) {
      await cdp('Emulation.setDeviceMetricsOverride', { width: w, height: 800, deviceScaleFactor: 1, mobile: w < 700 });
      await sleep(250);
      for (const tabIdx of [0, 1, 4, 5]) {
        await ev(`document.querySelectorAll('.mtab')[${tabIdx}].click()`); await sleep(200);
        const r = JSON.parse(await ev(`(()=>{const W=innerWidth;const q=s=>document.querySelector(s);const rc=e=>e&&e.getBoundingClientRect();
          const out={sw:document.documentElement.scrollWidth,W,off:[]};
          for(const s of ['.bar','.conn','.mtabs','.ttl','.cmp textarea','.send','.cmp select','.settings','.slog','.card']){const e=q(s);if(!e||e.offsetParent===null)continue;const r=rc(e);if(r.width>0&&(r.right>W+1||r.left<-1))out.off.push(s+':'+Math.round(r.left)+'..'+Math.round(r.right))}
          const a=rc(q('.bar .ttl')),b=rc(q('.bar .chip')),c=rc(q('.bar .conn'));
          const ov=(x,y)=>x&&y&&x.width>0&&y.width>0&&x.left<y.right-1&&y.left<x.right-1&&x.top<y.bottom-1&&y.top<x.bottom-1;
          out.overlap=[ov(a,b)&&'ttl/chip',ov(b,c)&&'chip/conn',ov(a,c)&&'ttl/conn'].filter(Boolean);
          return JSON.stringify(out)})()`));
        if (r.sw > r.W || r.off.length || r.overlap.length) bad.push(`w${w} tab${tabIdx}: ${JSON.stringify(r)}`);
      }
      // side panel open: an overlay at <=1100 px, a column above; sidebar open at narrow widths is an overlay too
      await ev(`document.querySelectorAll('.mtab')[0].click()`);
      await keyc('j'); await sleep(300);
      const r2 = JSON.parse(await ev(`(()=>{const W=innerWidth;const rp=document.querySelector('.rp').getBoundingClientRect();return JSON.stringify({sw:document.documentElement.scrollWidth,W,rpl:Math.round(rp.left),rpr:Math.round(rp.right),open:document.body.classList.contains('rp-open')})})()`));
      if (!r2.open || r2.sw > r2.W || r2.rpr > r2.W + 1) bad.push(`w${w} rp: ${JSON.stringify(r2)}`);
      await keyc('j'); await sleep(250);
    }
    rep('RESIZE-390-1920', bad.length === 0, bad.length ? bad[0] : 'no horizontal overflow, nothing outside the viewport, bar parts do not overlap, side panel fits: 9 widths x 4 views');
    await cdp('Emulation.setDeviceMetricsOverride', { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  }

  // ---------- crash recovery: wasm trap, panic flag, frozen app, restart-storm guard
  if (want('CRASH')) {
    await ctl('/reset'); await nav(BASE + '/?crashtest=2');
    await ready();
    await ev(`window.__marker='before'`);
    const gone = await until(`window.__marker===undefined`, 12000, 100);   // the real wasm trap (unreachable) -> panic hook -> boot.js reload
    const t0 = Date.now();
    const back = await until(`document.querySelector('.conn')?.innerText.includes('bereit')`, 20000, 100);
    rep('CRASH-WASM-TRAP-RESTART', !!gone && !!back, `trap at 2 s, app restarted itself and is ready ${((Date.now() - t0) / 1000).toFixed(1)} s after the reload`);
    await nav(BASE + '/'); await ready();
    await ev(`sessionStorage.removeItem('mgdrust.restarts'); window.__marker='x'; window.__mgd_panic='simulated'`);
    rep('CRASH-PANIC-FLAG-RESTART', !!(await until(`window.__marker===undefined && document.querySelector('.conn')?.innerText.includes('bereit')`, 15000, 100)), 'panic flag restarts the app');
    await nav(BASE + '/?stalltest=2'); await ready();
    await ev(`sessionStorage.removeItem('mgdrust.restarts'); window.__marker='y'`);
    const t1 = Date.now();
    const stalled = await until(`window.__marker===undefined && document.querySelector('.conn')?.innerText.includes('bereit')`, 40000, 250);
    rep('CRASH-STALLED-WATCHDOG', !!stalled, `app that stops its heartbeat (page alive) was restarted by boot.js after ${((Date.now() - t1) / 1000).toFixed(1)} s`);
    await ev(`sessionStorage.setItem('mgdrust.restarts', JSON.stringify([1,2,3,4,5].map(i=>Date.now()-i*1000))); window.__mgd_panic='storm'`);
    const stopped = await until(`document.body.innerText.includes('mehrfach abgestürzt')`, 8000, 100);
    rep('CRASH-STORM-GUARD', !!stopped, 'after 5 restarts in 60 s the page stops restarting and offers a manual button');
    await ev(`sessionStorage.removeItem('mgdrust.restarts')`);
  }

  // ---------- sessions: list, new, switch, search, rename, delete, persistence, keyboard
  if (want('SESS')) {
    await ctl('/reset'); await freshNav();
    await ev(`localStorage.clear()`); await nav(BASE + '/'); await ready();
    await ev(`document.querySelector('.sb').classList.contains('x')`);
    rep('SESS-INITIAL', (await ev(`document.querySelectorAll('.si').length`)) === 1, 'one empty session on first start');
    await send('Erste Frage'); await until(`document.querySelector('.bar .chip').innerText==='bereit' && document.querySelectorAll('.msg.asst').length>=1`, 20000);
    const t1 = await ev(`document.querySelector('.si .tt').innerText`);
    rep('SESS-TITLE-FROM-FIRST-MESSAGE', t1 === 'Erste Frage', t1);
    await keyc('n'); await sleep(300);
    rep('SESS-NEW-CTRL-N', (await ev(`document.querySelectorAll('.si').length`)) === 2 && (await ev(`document.querySelectorAll('.col > .msg:not(.live)').length`)) === 0 && !!(await ev(`document.querySelector('.hero')`)), 'Ctrl+N creates an empty session with the start screen');
    await keyc('n'); await sleep(200);
    rep('SESS-NEW-REUSES-EMPTY', (await ev(`document.querySelectorAll('.si').length`)) === 2, 'no second empty session');
    await send('Zweite Frage'); await until(`document.querySelector('.bar .chip').innerText==='bereit' && document.querySelectorAll('.msg.asst').length>=1`, 20000);
    await ev(`[...document.querySelectorAll('.si')].find(r=>r.innerText.includes('Erste Frage')).click()`); await sleep(300);
    rep('SESS-SWITCH', /Erste Frage/.test(await chatText()) && !/Zweite Frage/.test(await chatText()), (await chatText()).slice(0, 80));
    await ev(`(()=>{const i=document.getElementById('q');i.value='zweite';i.dispatchEvent(new Event('input',{bubbles:true}))})()`); await sleep(300);
    rep('SESS-SEARCH', (await ev(`document.querySelectorAll('.si').length`)) === 1 && /Zweite/.test(await ev(`document.querySelector('.si .tt').innerText`)), 'search filters the list');
    await ev(`(()=>{const i=document.getElementById('q');i.value='nichtda';i.dispatchEvent(new Event('input',{bubbles:true}))})()`); await sleep(300);
    rep('SESS-SEARCH-EMPTY', /No session matches/.test(await ev(`document.querySelector('.sess').innerText`)), 'no-match line: bubs=' + (await ev(`document.querySelectorAll('.bub').length`)) + ' slog=' + (await ev(`document.querySelector('.slog').innerText.slice(0,80)`)));
    await ev(`(()=>{const i=document.getElementById('q');i.value='';i.dispatchEvent(new Event('input',{bubbles:true}))})()`); await sleep(300);
    dialogText = 'Neuer Titel';
    await ev(`document.querySelector('.bar .ttl').click()`); await sleep(400);
    rep('SESS-RENAME', (await ev(`document.querySelector('.bar .ttl').innerText`)) === 'Neuer Titel' && /Neuer Titel/.test(await ev(`document.querySelector('.sess').innerText`)), await ev(`document.querySelector('.bar .ttl').innerText`));
    await sleep(900);   // debounce of the localStorage write
    await nav(BASE + '/'); await ready();
    rep('SESS-PERSIST', (await ev(`document.querySelectorAll('.si').length`)) === 2 && /Neuer Titel/.test(await ev(`document.querySelector('.sess').innerText`)), 'sessions survive a reload (key mgdesk.v1)');
    const fmt = await ev(`(()=>{const o=JSON.parse(localStorage.getItem('mgdesk.v1'));return o.v===1&&Array.isArray(o.sessions)&&o.sessions.every(s=>s.id&&s.title&&Array.isArray(s.msgs))})()`);
    rep('SESS-STORE-FORMAT', fmt === true, 'same JSON format as the old desk');
    await ev(`document.querySelector('.si').focus()`); await key('ArrowDown'); await sleep(100);
    rep('SESS-KEYS', (await ev(`document.activeElement.classList.contains('si') && document.activeElement !== document.querySelector('.si')`)) === true, 'ArrowDown moves focus in the list');
    await ev(`document.querySelector('.si .ib[aria-label=Delete]').click()`); await sleep(400);
    rep('SESS-DELETE', (await ev(`document.querySelectorAll('.si').length`)) === 1, 'delete (confirm accepted) removes one');
    // long sessions: only the newest 80 messages are in the DOM
    await ev(`(()=>{const m=[];for(let i=0;i<150;i++)m.push({role:i%2?'assistant':'user',text:'Nachricht '+i,ts:1000+i});localStorage.setItem('mgdesk.v1',JSON.stringify({v:1,active:'s-long',sessions:[{id:'s-long',title:'lang',created:1,updated:2000,job:null,msgs:m}]}))})()`);
    await nav(BASE + '/'); await ready();
    const n80 = await ev(`document.querySelectorAll('.col > .msg:not(.live)').length`);
    const btn = await ev(`document.querySelector('.earlier')?.innerText`);
    await ev(`document.querySelector('.earlier').click()`); await sleep(400);
    rep('CHAT-WINDOWING', n80 === 80 && btn === 'Show earlier messages (70)' && (await ev(`document.querySelectorAll('.col > .msg:not(.live)').length`)) === 150 && !(await ev(`document.querySelector('.earlier')`)), `shown ${n80}, button "${btn}", after click all 150`);
    rep('SESS-NOERR', errors.length === 0, errors.join(' ; '));
  }

  // ---------- markdown, code blocks, tool cards, XSS
  if (want('MD')) {
    await ctl('/reset'); await freshNav(); await ev(`localStorage.clear()`); await nav(BASE + '/'); await ready();
    await send('MD zeigen');
    await until(`document.querySelector('.bar .chip').innerText==='bereit' && document.querySelector('.msg.asst .md h3')`, 20000);
    const q = x => ev(x);
    rep('MD-HEADING', (await q(`document.querySelector('.msg.asst .md h3')?.innerText`)) === 'Titel', 'h3');
    rep('MD-INLINE', (await q(`!!document.querySelector('.msg.asst .md strong') && document.querySelector('.msg.asst .md p code')?.innerText==='code'`)) === true, 'bold + inline code');
    rep('MD-LIST', (await q(`document.querySelectorAll('.msg.asst .md ul li').length`)) === 2, 'ul with 2 items');
    rep('MD-CODEBLOCK', (await q(`document.querySelector('.msg.asst .md .code pre code')?.textContent`)) === 'let x = 1 < 2;', await q(`document.querySelector('.msg.asst .md .code pre code')?.textContent`));
    rep('MD-LINK', (await q(`(()=>{const a=document.querySelector('.msg.asst .md a');return a&&a.getAttribute('href')==='http://example.com/x'&&a.target==='_blank'&&a.rel.includes('noopener')})()`)) === true, 'safe link');
    rep('MD-NO-XSS', (await q(`window.__xss===undefined && !document.querySelector('.msg.asst .md script')`)) === true, 'script text is escaped, not executed');
    await ev(`document.querySelector('.msg.asst .md button[data-copy]').click()`); await sleep(300);
    rep('MD-COPY-BUTTON', (await q(`document.querySelector('.msg.asst .md button[data-copy]').innerText`)) === 'Copied', 'copy button feedback');
    rep('MD-TOOL-CARD', (await q(`(()=>{const t=document.querySelector('.col .tool');return t&&t.querySelector('.nm').innerText==='Bash'&&t.querySelector('.sm').innerText==='ls -la'})()`)) === true, 'tool card name + summary');
    const closed = await q(`getComputedStyle(document.querySelector('.col .tool pre')).display`);
    await ev(`document.querySelector('.col .tool button').click()`); await sleep(200);
    rep('MD-TOOL-TOGGLE', closed === 'none' && (await q(`getComputedStyle(document.querySelector('.col .tool pre')).display`)) === 'block' && (await q(`document.querySelector('.col .tool button').getAttribute('aria-expanded')`)) === 'true', 'tool card opens');
    rep('MD-ASSISTANT-ONCE', (await q(`document.querySelectorAll('.msg.asst .md h3').length`)) === 1, 'result dedupe: heading only once');
    rep('MD-NOERR', errors.length === 0, errors.join(' ; '));
  }

  // ---------- side panel, Systemlage, activity, organs, console iframe
  if (want('PANEL')) {
    await ctl('/reset'); await freshNav(); await ev(`localStorage.clear()`); await nav(BASE + '/'); await ready();
    await send('MD fuer die Aktivitaet'); await until(`document.querySelector('.bar .chip').innerText==='bereit' && document.querySelector('.col .tool')`, 20000);
    rep('PANEL-CLOSED-BY-DEFAULT', (await ev(`document.body.classList.contains('rp-open')`)) === false, 'closed');
    await keyc('j'); await sleep(300);
    rep('PANEL-TOGGLE-CTRL-J', (await ev(`document.body.classList.contains('rp-open')`)) === true, 'Ctrl+J opens');
    rep('PANEL-ACTIVITY', (await ev(`document.querySelector('#p-act .act .n')?.innerText`)) === 'Bash' && /ls -la/.test(await ev(`document.querySelector('#p-act .act .d')?.innerText`)), 'tool calls listed');
    await keyc('2', 1, 50); await sleep(300);
    rep('PANEL-ALT-2-ORGANS', (await ev(`document.getElementById('t-org').getAttribute('aria-selected')`)) === 'true', 'Alt+2');
    const org = await until(`document.querySelectorAll('#p-org .kv .k').length>=2 && document.getElementById('p-org').innerText`, 10000);
    rep('PANEL-ORGANS-KV', typeof org === 'string' && /mode/.test(org) && /ORGANS|organs/i.test(org), org && org.slice(0, 80));
    await keyc('3', 1, 51); await sleep(300);
    const tiles = await until(`document.querySelectorAll('#p-lage .tile').length===9 && document.querySelectorAll('#p-lage .tile').length`, 25000);
    rep('LAGE-9-TILES', tiles === 9, 'tiles=' + tiles);
    rep('LAGE-OVERVIEW', /Achtung|Fehler|Alles in Ordnung/.test(await ev(`document.querySelector('#p-lage .lhead .ov').innerText`)), await ev(`document.querySelector('#p-lage .lhead .ov').innerText`));
    rep('LAGE-LEVELS', (await ev(`document.querySelector('#p-lage .tile.lv-ok')!==null && document.querySelector('#p-lage .tile.lv-off')!==null`)) === true, 'ok and grey tiles present (router/adapter absent in the fake)');
    rep('LAGE-NO-RAW-TEXT', !/GEHEIM|TESTTOKEN/.test(await ev(`document.getElementById('p-lage').innerText`)), 'no raw text in tiles');
    await keyc('4', 1, 52); await sleep(500);
    const fr = await until(`document.querySelector('#p-con iframe')?.getAttribute('src')`, 5000);
    rep('PANEL-CONSOLE-IFRAME', typeof fr === 'string' && fr.startsWith('/classic'), fr);
    const loaded = await until(`(()=>{try{return document.querySelector('#p-con iframe').contentDocument.body.innerText.includes('CLASSIC-PAGE')}catch(e){return false}})()`, 8000);
    rep('PANEL-CONSOLE-SAME-ORIGIN', !!loaded, 'classic page loads through the single port');
    const brg = await ev(`document.querySelector('#p-con iframe').contentWindow.eval('BRG')`);
    rep('PANEL-CONSOLE-BRIDGE-REWRITTEN', typeof brg === 'string' && brg.endsWith('/bridge') && !brg.includes(':8865'), brg);
    await keyc('j'); await sleep(250);
    rep('PANEL-CLOSE', (await ev(`document.body.classList.contains('rp-open')`)) === false, 'Ctrl+J closes');
    rep('PANEL-NOERR', errors.length === 0, errors.join(' ; '));
  }

  // ---------- frames, free API, settings, bridge
  if (want('VIEWS')) {
    await ctl('/reset'); await freshNav(); await ev(`localStorage.clear()`); await nav(BASE + '/'); await ready();
    await ev(`document.querySelectorAll('.mtab')[2].click()`); await sleep(600);
    rep('FRAME-OMNISEARCH', (await until(`(()=>{try{return document.querySelector('.view.on iframe').contentDocument.body.innerText.includes('FRAME-/assets/omnisearch.html')}catch(e){return false}})()`, 8000)) === true, 'OmniSearch page in an iframe');
    await ev(`document.querySelectorAll('.mtab')[3].click()`); await sleep(600);
    rep('FRAME-OMNIBRAIN', (await until(`(()=>{try{return document.querySelector('.view.on iframe').contentDocument.body.innerText.includes('FRAME-/omni/')}catch(e){return false}})()`, 8000)) === true, 'Omni Brain page in an iframe');
    await ev(`document.querySelectorAll('.mtab')[4].click()`);
    const roles = await until(`document.querySelectorAll('.view.on .card').length>=3 && document.querySelector('.view.on').innerText`, 15000);
    rep('FREEAPI-CARDS', typeof roles === 'string' && /free api pool/i.test(roles) && /4\/5 keys ok/.test(roles) && /small helper/i.test(roles) && /chatgpt route/i.test(roles), roles && roles.slice(0, 100));
    await ev(`[...document.querySelectorAll('.view.on button')].find(b=>b.innerText==='Respawn').click()`); await sleep(500);
    await ev(`[...document.querySelectorAll('.view.on button')].find(b=>b.innerText==='Rescan pool').click()`); await sleep(500);
    const lg = JSON.parse(await ctl('/log'));
    rep('FREEAPI-ACTIONS', lg.some(x => x[0] === '/api/omni/respawn?role=smallh') && lg.some(x => x[0] === '/api/omni/rescan'), JSON.stringify(lg.map(x => x[0])));
    await ev(`document.querySelectorAll('.mtab')[5].click()`);
    const prof = await until(`document.querySelector('.view.on .fld input')?.value==='Andreas' && document.querySelectorAll('.view.on .card').length>=5`, 15000);
    rep('SETTINGS-PROFILE-LOAD', !!prof, 'name loaded');
    await ev(`(()=>{const i=document.querySelector('.view.on .fld input');i.value='Andi';i.dispatchEvent(new Event('input',{bubbles:true}))})()`);
    await ev(`[...document.querySelectorAll('.view.on .chk input')].find(c=>c.closest('label').innerText.includes('May use my profile')).click()`);
    await ev(`[...document.querySelectorAll('.view.on button')].find(b=>b.innerText==='Save profile').click()`); await sleep(800);
    const lg2 = JSON.parse(await ctl('/log')); const sv = lg2.find(x => x[0] === '/api/profile');
    rep('SETTINGS-PROFILE-SAVE', !!sv && sv[1].name === 'Andi' && sv[1].approvals.use_profile === true && /saved/.test(await ev(`document.querySelector('.view.on span.msg')?.innerText`)), JSON.stringify(sv && sv[1]).slice(0, 120));
    const devs = await ev(`document.querySelectorAll('.view.on .dev-line').length`);
    await ev(`[...document.querySelectorAll('.view.on .dev-line')].find(d=>d.innerText.includes('host-hoeren')).click()`); await sleep(800);
    const lg3 = JSON.parse(await ctl('/log'));
    rep('SETTINGS-DEVICES', devs === 2 && lg3.some(x => x[0] === '/api/retina/device' && x[1].id === 'd2' && x[1].approved === true) && /\[x\]/.test(await ev(`[...document.querySelectorAll('.view.on .dev-line')].find(d=>d.innerText.includes('host-hoeren')).innerText`)), 'list + approve toggle');
    await ev(`(()=>{const i=document.querySelector('.view.on .dev-form input');i.value='kamera-x';i.dispatchEvent(new Event('input',{bubbles:true}))})()`);
    await ev(`[...document.querySelectorAll('.view.on button')].find(b=>b.innerText==='Add device').click()`); await sleep(800);
    rep('SETTINGS-DEVICE-ADD', (await ev(`document.querySelector('.view.on .dev-token')?.innerText`) || '').includes('token for kamera-x'), 'register + token shown once');
    await ev(`[...document.querySelectorAll('.view.on .chk input')].find(c=>c.closest('label').innerText.includes('Block live voice')).click()`); await sleep(700);
    await ev(`[...document.querySelectorAll('.view.on button')].find(b=>b.innerText==='My Chrome').click()`); await sleep(700);
    const bl = JSON.parse(await ctl('/blog'));
    rep('BRIDGE-VOICE-BLOCK', bl.some(x => x[0] === 'POST' && x[1] === '/voice/block' && x[3] === '1' && x[2] && x[2].startsWith('http://127.0.0.1:') && JSON.parse(x[4]).on === true), JSON.stringify(bl.slice(-2)));
    rep('BRIDGE-CHROME-OPEN', bl.some(x => x[0] === 'POST' && x[1] === '/chrome/open'), 'My Chrome reaches the bridge through /bridge');
    rep('BRIDGE-STATE-READ', bl.some(x => x[0] === 'GET' && x[1] === '/voice/state'), 'voice state read');
    rep('SETTINGS-DB-EXPORT', (await ev(`document.querySelector('.view.on a.btn')?.getAttribute('href')`)) === '/api/export/unified.db' && /1048576 bytes/.test(await ev(`document.querySelector('.view.on').innerText`)), 'info + export link');
    await ev(`[...document.querySelectorAll('.view.on button')].find(b=>/^auth:/.test(b.innerText)).click()`); await sleep(600);
    await ev(`[...document.querySelectorAll('.view.on button')].find(b=>/Grok/.test(b.innerText)).click()`); await sleep(700);
    const lg4 = JSON.parse(await ctl('/log'));
    rep('SETTINGS-AUTH-CONNECTORS', lg4.some(x => x[0].startsWith('/api/auth?set=')) && lg4.some(x => x[0].startsWith('/api/connector?name=grok&on=0')), 'auth cycle + connector switch');
    rep('VIEWS-NOERR', errors.length === 0, errors.join(' ; '));
  }

  // ---------- shortcuts, runs across sessions
  if (want('SHORT')) {
    await ctl('/reset'); await freshNav(); await ev(`localStorage.clear()`); await nav(BASE + '/'); await ready();
    await keyc('b'); await sleep(250);
    const sbClosed = await ev(`document.body.classList.contains('sb-closed')`);
    await keyc('b'); await sleep(250);
    rep('SHORT-CTRL-B', sbClosed === true && (await ev(`document.body.classList.contains('sb-closed')`)) === false, 'Ctrl+B toggles the sidebar');
    await keyc('k'); await sleep(250);
    rep('SHORT-CTRL-K', (await ev(`document.activeElement.id`)) === 'q', 'Ctrl+K focuses the search');
    await ev(`document.getElementById('inp').focus()`);
    await send('LONG start');
    await until(`document.querySelector('.send').getAttribute('aria-label')==='Stop' && document.querySelector('.msg.live') && document.querySelector('.msg.live').textContent.length>20`, 15000);
    await keyc('n'); await sleep(300);     // new session while the run goes on
    rep('XRUN-LIVE-HIDDEN-IN-OTHER-SESSION', (await ev(`document.querySelector('.msg.live').classList.contains('hidden')`)) === true && !!(await ev(`document.querySelector('.si .dot')`)), 'run indicator in the list, live text only in its own session');
    await type('Andere Sitzung'); await key('Enter');
    rep('XRUN-ONE-RUN-AT-A-TIME', /active/i.test((await until(`document.querySelector('.toast.show')?.innerText`, 4000)) || ''), 'second send refused while a run is active');
    await ev(`[...document.querySelectorAll('.si')].find(r=>r.innerText.includes('LONG start')).click()`); await sleep(400);
    rep('XRUN-LIVE-BACK', (await ev(`document.querySelector('.msg.live').classList.contains('hidden')`)) === false, 'live text visible again in its session');
    await ev(`document.getElementById('inp').focus()`);
    await key('Escape'); const esc = await until(`document.querySelector('.bar .chip').innerText==='bereit'`, 20000);
    rep('SHORT-ESC-STOPS', !!esc && /Run stopped/.test(await chatText()), 'Escape stops the run');
    await ev(`window.dispatchEvent(new KeyboardEvent('keydown',{key:'l',altKey:true}))`); await sleep(300);
    rep('SHORT-ALT-L', (await ev(`document.body.classList.contains('rp-open')`)) === true && (await ev(`document.getElementById('t-lage').getAttribute('aria-selected')`)) === 'true', 'Alt+L opens Systemlage');
      }

  // ---------- leak regression: with unchanged content, polling cycles must not add DOM nodes or listeners
  if (want('LEAK')) {
    await ctl('/reset'); await freshNav(); await ready();
    await cdp('Performance.enable'); await cdp('HeapProfiler.enable');
    await ev(`localStorage.setItem('mgdrust.poll_scale','10')`);   // 10x faster polling: 1 minute here = 10 minutes of production cycles
    await nav(BASE + '/'); await ready();
    await ev(`document.querySelectorAll('.mtab')[1].click()`);        // stream tab polls
    await keyc('j'); await ev(`window.dispatchEvent(new KeyboardEvent('keydown',{key:'l',altKey:true}))`);   // Systemlage polls
    await sleep(12000);                                                 // warm-up: first fills, lazily created nodes
    const snap = async () => { await cdp('HeapProfiler.collectGarbage'); const m = Object.fromEntries(((await cdp('Performance.getMetrics')).result.metrics).map(x => [x.name, x.value])); return { nodes: m.Nodes, listeners: m.JSEventListeners, heap: +(m.JSHeapUsedSize / 1048576).toFixed(2), bub: await ev(`document.querySelectorAll('.bub').length`), tiles: await ev(`document.querySelectorAll('#p-lage .tile').length`) }; };
    const a = await snap();
    const st0 = JSON.parse(await ctl('/stats'));
    for (let i = 0; i < 3; i++) { await ctl('/down'); await sleep(7000); await ctl('/up'); await sleep(9000); }   // 3 reconnect cycles
    await ev(`document.querySelectorAll('.mtab')[0].click()`); await sleep(2000); await ev(`document.querySelectorAll('.mtab')[1].click()`);
    await sleep(30000);                                                 // ~100 conn probes, ~100 stream polls, ~40 lage polls at 10x
    const b = await snap();
    const st1 = JSON.parse(await ctl('/stats'));
    rep('LEAK-CYCLES-RAN', st1.okulus_polls - st0.okulus_polls >= 15 && st1.stream_polls - st0.stream_polls >= 15, `Systemlage polls +${st1.okulus_polls - st0.okulus_polls}, stream polls +${st1.stream_polls - st0.stream_polls}`);
    rep('LEAK-DOM-NODES', b.nodes === a.nodes && b.bub === a.bub && b.tiles === a.tiles, `before ${JSON.stringify(a)} after ${JSON.stringify(b)}`);
    rep('LEAK-LISTENERS', b.listeners === a.listeners, `listeners ${a.listeners} -> ${b.listeners}`);
    rep('LEAK-JS-HEAP', b.heap - a.heap < 1.5, `heap after GC ${a.heap} -> ${b.heap} MB`);
    rep('LEAK-NOERR', errors.length === 0, errors.join(' ; '));
  }

  // ---------- offline: no external requests at all
  if (want('OFFLINE')) {
    await ctl('/reset');
    await cdp('Network.enable');
    const hosts = new Set();
    const h = e => { const m = JSON.parse(e.data); if (m.method === 'Network.requestWillBeSent') hosts.add(new URL(m.params.request.url).origin); };
    ws.addEventListener('message', h);
    await nav(BASE + '/'); await ready();
    await sleep(1500); ws.removeEventListener('message', h);
    rep('OFFLINE-NO-CDN', [...hosts].every(o => o === new URL(BASE).origin), [...hosts].join(','));
  }
} catch (e) {
  console.log('CHECK HARNESS-EXCEPTION FAIL ' + String(e.stack || e).slice(0, 300));
} finally {
  const failed = results.filter(r => !r[1]).length;
  console.log(`SUMMARY ${results.length - failed}/${results.length} passed`);
  chrome.kill('SIGKILL'); await sleep(300); try { fs.rmSync(prof, { recursive: true, force: true }); } catch {}
  process.exit(0);
}
