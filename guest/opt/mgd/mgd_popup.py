"""mgd_popup: the 'Machine God needs you' window. One self-contained HTML page in the Machine God UI style (same palette, mono font,
">_" prompts, red accent), animated with CSS/JS only: scanlines, typed question, blinking cursor, pulsing frame, waiting bar, glitch title.
Served by mgd_browser.py at /popup/<id>?t=<token>; the answer goes back with POST /popup/<id>/answer {t, answer} from the same origin."""
import html
import json

CSS = """
:root{--bg:#0b0b0d;--surface:#101012;--el:#151518;--line:#28282e;--text:#ececf0;--muted:#a5a5b0;--dim:#7f7f8c;--red:#ef5359;--deep:#a72b32;--wash:#271416;--ok:#9be0a8}
*{box-sizing:border-box}html,body{margin:0;height:100%;background:var(--bg);color:var(--text);font:13px "DejaVu Sans Mono","Liberation Mono",Consolas,monospace;overflow:hidden}
body::before{content:"";position:fixed;inset:0;pointer-events:none;z-index:9;background:repeating-linear-gradient(0deg,rgba(255,255,255,.025) 0 1px,transparent 1px 3px)}
body::after{content:"";position:fixed;left:0;right:0;height:90px;top:-90px;pointer-events:none;z-index:8;background:linear-gradient(180deg,transparent,rgba(239,83,89,.07),transparent);animation:sweep 5.5s linear infinite}
@keyframes sweep{to{top:100%}}
#win{position:absolute;inset:14px;border:1px solid var(--deep);background:var(--surface);display:flex;flex-direction:column;animation:pulse 2.6s ease-in-out infinite,boot .5s ease-out}
@keyframes pulse{50%{border-color:var(--red);box-shadow:0 0 0 1px var(--wash)}}
@keyframes boot{from{opacity:0;transform:scale(.97) translateY(6px)}}
#hd{display:flex;align-items:center;gap:12px;height:44px;padding:0 16px;border-bottom:1px solid var(--line);flex:none}
#hd svg{width:24px;height:24px;flex:none;animation:flick 6s steps(1) infinite}
@keyframes flick{0%,93%,97%{opacity:1}94%{opacity:.25}95%{opacity:1}96%{opacity:.4}}
#hd b{letter-spacing:1.5px;font-size:14px;position:relative}#hd b i{font-style:normal;font-weight:400;color:var(--muted)}
#hd b::after{content:attr(data-t);position:absolute;left:0;top:0;color:var(--red);opacity:0;animation:glitch 7s steps(1) infinite;clip-path:inset(0 0 55% 0)}
@keyframes glitch{0%,90%,100%{opacity:0;transform:none}91%{opacity:.9;transform:translate(-2px,0)}93%{opacity:.9;transform:translate(2px,1px)}95%{opacity:0}}
#hd .tag{margin-left:auto;color:var(--dim);font-size:11px;letter-spacing:2px}
#bd{flex:1;padding:18px 20px;display:flex;flex-direction:column;gap:12px;min-height:0;overflow:auto}
.k{color:var(--red);font-size:12px;letter-spacing:1px;text-transform:uppercase}.k::before{content:">_ ";font-weight:700}
#q{font-size:15px;line-height:1.55;white-space:pre-wrap;min-height:4.6em}#q .c{display:inline-block;width:8px;height:15px;background:var(--red);vertical-align:-2px;animation:blink 1s steps(1) infinite}
@keyframes blink{50%{opacity:0}}
.why{color:var(--dim);font-size:12px;border-left:1px solid var(--line);padding-left:10px}
#opts{display:flex;flex-direction:column;gap:8px;margin-top:auto}
button{font:inherit;color:var(--text);background:var(--surface);border:1px solid var(--line);border-radius:3px;cursor:pointer;padding:9px 12px;text-align:left;opacity:0;animation:rise .35s ease-out forwards}
@keyframes rise{from{opacity:0;transform:translateX(-8px)}to{opacity:1}}
button:hover,button:focus-visible{border-color:var(--red);background:var(--wash);outline:none}button b{color:var(--red);margin-right:10px}
button.deny:hover{border-color:var(--deep)}
#ft{height:30px;border-top:1px solid var(--line);display:flex;align-items:center;gap:12px;padding:0 16px;color:var(--dim);font-size:11px;flex:none}
#bar{flex:1;height:3px;background:var(--line);position:relative;overflow:hidden}#bar i{position:absolute;top:0;bottom:0;width:30%;background:var(--red);animation:scan 1.8s ease-in-out infinite}
@keyframes scan{0%{left:-30%}100%{left:100%}}
#done{position:absolute;inset:0;background:var(--bg);display:none;align-items:center;justify-content:center;flex-direction:column;gap:10px;z-index:10;font-size:15px;color:var(--ok);letter-spacing:2px}
#done.on{display:flex;animation:boot .3s}#done small{color:var(--dim);font-size:11px;letter-spacing:1px}
"""

LOGO = '<svg viewBox="0 0 32 32"><path d="M6 25V8l5-3 5 3 5-3 5 3v17l-5 3-5-3-5 3-5-3Z" fill="none" stroke="#ef5359" stroke-width="1.6"/><path d="M11 11v10m5-7v9m5-12v10" stroke="#ef5359" stroke-width="1.6"/></svg>'

JS = """
const D=%s,Q=D.question,box=document.getElementById('q');let i=0;
const type=()=>{box.textContent=Q.slice(0,i);const c=document.createElement('span');c.className='c';box.appendChild(c);if(i<Q.length){i++;setTimeout(type,Q.length>160?8:18)}};type();
const o=document.getElementById('opts');
D.options.forEach((t,n)=>{const b=document.createElement('button');b.style.animationDelay=(0.4+n*0.12)+'s';if(/^(deny|no|cancel|nein|abbrechen)/i.test(t))b.className='deny';b.innerHTML='<b>['+(n+1)+']</b>';b.appendChild(document.createTextNode(t));b.onclick=()=>send(t);o.appendChild(b)});
const t0=Date.now(),tm=document.getElementById('tm');setInterval(()=>{const s=Math.floor((Date.now()-t0)/1000);tm.textContent='waiting '+String(Math.floor(s/60)).padStart(2,'0')+':'+String(s%%60).padStart(2,'0')},500);
function send(a){fetch('/popup/'+D.id+'/answer',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({t:D.t,answer:a})}).then(r=>{if(!r.ok)throw 0;document.getElementById('done').classList.add('on');setTimeout(()=>window.close(),1400)}).catch(()=>{document.getElementById('ft').firstChild.textContent='could not deliver the answer, try again'})}
document.addEventListener('keydown',e=>{const n=parseInt(e.key,10);if(n>=1&&n<=D.options.length)send(D.options[n-1]);if(e.key==='Escape')send(D.options[D.options.length-1])});
"""


QR_CSS = """
#qr{align-self:center;flex:none;width:min(100%,62vh,560px);aspect-ratio:1/1;height:auto;object-fit:contain;image-rendering:pixelated;padding:22px;background:#fff;border-radius:6px;position:relative;z-index:9}#q{min-height:0}
"""

QR_JS = """
const qr=document.getElementById('qr'),path='/popup/'+D.id,token='?t='+encodeURIComponent(D.t);
let counter=0;
function refreshQR(){qr.src=path+'/qr.png'+token+'&n='+counter++}
refreshQR();
const images=setInterval(refreshQR,2000);
const statusPoll=setInterval(async()=>{
    try{
        const response=await fetch(path+'/status'+token,{cache:'no-store'});
        if(response.ok&&(await response.json()).answered){
            clearInterval(images);
            clearInterval(statusPoll);
            document.getElementById('done').classList.add('on');
            setTimeout(()=>window.close(),1400);
        }
    }catch{}
},2000);
"""


def render(ask):
    data = json.dumps({"id": ask["id"], "t": ask["token"], "question": ask["question"], "options": ask["options"]}).replace("</", "<\\/")
    kind = html.escape(ask.get("kind", "question")).upper()
    why = '<div class="why">%s</div>' % html.escape(ask["why"]) if ask.get("why") else ""
    qr = ask.get("qr")
    image = '<img id="qr" alt="WhatsApp linking QR code">' if qr else ""
    return ('<!doctype html><html><head><meta charset="utf-8"><title>Machine God needs you</title><style>%s</style></head><body>'
            '<div id="win"><div id="hd">%s<b data-t="MACHINE GOD">MACHINE GOD <i>needs you</i></b><span class="tag">%s</span></div>'
            '<div id="bd"><div class="k">request %s</div><div id="q"></div>%s%s<div id="opts"></div></div>'
            '<div id="ft"><span>press 1-%d, Esc = last option</span><div id="bar"><i></i></div><span id="tm">waiting 00:00</span></div>'
            '<div id="done">&gt;_ ANSWER SENT<small>Machine God continues</small></div></div><script>%s</script></body></html>'
            % (CSS + (QR_CSS if qr else ""), LOGO, kind, html.escape(ask["id"]), why, image,
               max(1, len(ask["options"])), (JS % data) + (QR_JS if qr else "")))
