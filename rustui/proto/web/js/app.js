// plain-JS baseline of the same workload (measures the harness and shows what the DOM costs without Rust/WASM)
// opt=1: DOM done "right" (content-visibility on history, containment, append-only text node) = the DOM floor
const W = ["alpha","beta","gamma","denke","Messung","Omnipool","Router","stream","token","Rust","fertig","gemessen","Pixel","Metall","Konsole","Gedaechtnis"];
let seed = 7; const words = n => { let s = ''; for (let i = 0; i < n; i++) { seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0; s += W[(seed >>> 24) % 16] + ' '; } return s; };
const P = new URLSearchParams(location.search), OPT = P.get('opt') === '1', tps = +(P.get('tps') || 50), per = +(P.get('per') || 4);
const CV_M = OPT ? ';content-visibility:auto;contain-intrinsic-size:auto 90px' : '', CV_F = OPT ? ';content-visibility:auto;contain-intrinsic-size:auto 40px' : '';
document.getElementById('c').remove();
document.body.innerHTML = '<div style="display:grid;grid-template-columns:2fr 1fr;height:100vh;font:14px system-ui;background:#0b0b0d;color:#ececf0"><div id="chat" style="overflow:auto;padding:8px"></div><div id="feed" style="overflow:auto;padding:8px;border-left:1px solid #28282e"></div></div>';
const chat = document.getElementById('chat'), feed = document.getElementById('feed');
for (let i = 0; i < 200; i++) { const d = document.createElement('div'); d.style.cssText = 'margin:6px 0;padding:8px;border:1px solid #28282e;border-radius:10px' + CV_M; d.textContent = '#' + i + ' ' + words(45); chat.appendChild(d); }
for (let i = 0; i < 500; i++) { const d = document.createElement('div'); d.style.cssText = 'margin:4px 0;font:12px monospace' + CV_F; d.textContent = words(30); feed.appendChild(d); }
const cur = document.createElement('div'); cur.style.cssText = 'margin:6px 0;padding:8px;border:1px solid #a72b32;border-radius:10px;white-space:pre-wrap'; chat.appendChild(cur);
const tn = document.createTextNode(''); cur.appendChild(tn); let text = '';
if (OPT) { cur.style.contain = 'layout paint'; chat.style.contain = 'strict'; feed.style.contain = 'strict'; }
setInterval(() => { const w = words(per); if (OPT) tn.appendData(w); else { text += w; cur.textContent = text; } chat.scrollTop = chat.scrollHeight; }, 1000 / tps);
setInterval(() => { const d = document.createElement('div'); d.style.cssText = 'margin:4px 0;font:12px monospace' + CV_F; d.textContent = words(30); feed.appendChild(d); if (feed.children.length > 800) feed.removeChild(feed.firstChild); }, 1000);
if (+(P.get('crash') || 0) > 0) setTimeout(() => { window.__mgd_panic = 'simulated crash (js)'; }, +P.get('crash') * 1000);
