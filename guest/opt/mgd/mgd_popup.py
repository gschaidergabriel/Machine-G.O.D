"""mgd_popup: the 'Machine God needs you' window. One self-contained HTML page (no external src/href) in the Machine God UI style: red/black palette,
brushed-steel buttons, an animated speech bubble that pops in with a soft WebAudio 'plop', typed question, and an embedded chat with Machine God.
Served by mgd_browser.py at /popup/<id>?t=<token>; the answer goes back with POST /popup/<id>/answer {t, answer}, chat with POST /popup/<id>/chat {t, text}
(same origin only, token-bound). Optional spoken question: only when the owner setting popup_speak is on AND the voice block switch is off (flags in render())."""
import html
import json
import re

import os


def _asset(name):
    """Shared metal button CSS, inlined because the host bridge serves no /assets. Missing file = old look, never a crash."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", name), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


POP_STONE = """
#win{background:radial-gradient(120% 60% at 50% 0,rgba(120,18,26,.22),transparent 60%),var(--stone,none) 0 0/256px 256px,#0a0b0e;box-shadow:inset 0 1px 0 rgba(255,255,255,.07),inset 0 0 0 1px rgba(0,0,0,.8),inset 0 -30px 50px rgba(0,0,0,.45),0 18px 50px rgba(0,0,0,.7)}
#chat{background:var(--stone,none) 0 0/256px 256px,#06070a;box-shadow:inset 0 2px 8px rgba(0,0,0,.8),inset 0 0 0 1px rgba(255,255,255,.03)}
.bubble{background-image:var(--stone,none);background-size:256px 256px}
#mute{width:32px;height:32px}
@media(prefers-reduced-motion:reduce){.mb::before,.mb::after{display:none}}
"""
POP_JS = """
if(!matchMedia('(prefers-reduced-motion: reduce)').matches)document.addEventListener('pointermove',e=>{const b=e.target.closest&&e.target.closest('.mb,.knob');if(!b||b.disabled)return;const r=b.getBoundingClientRect();b.style.setProperty('--hx',(e.clientX-r.left)+'px');b.style.setProperty('--hy',(e.clientY-r.top)+'px')},true);
"""

CSS = """
:root{--bg:#07080a;--surface:#0d0f12;--el:#12151a;--line:#1f232a;--text:#f0f1f4;--muted:#aab0ba;--dim:#8a909c;--red:#ff4d55;--deep:#a3202a;--wash:#1a0d10;--ok:#4fdc8a}
*{box-sizing:border-box}html,body{margin:0;height:100%;background:var(--bg);color:var(--text);font:13px "DejaVu Sans Mono","Liberation Mono",Consolas,monospace;overflow:hidden}
body::before{content:"";position:fixed;inset:0;pointer-events:none;z-index:9;background:repeating-linear-gradient(0deg,rgba(255,255,255,.02) 0 1px,transparent 1px 3px)}
body::after{content:"";position:fixed;left:0;right:0;height:90px;top:-90px;pointer-events:none;z-index:8;background:linear-gradient(180deg,transparent,rgba(255,77,85,.06),transparent);animation:sweep 6s linear infinite}
@keyframes sweep{to{top:100%}}
#win{position:absolute;inset:12px;border:1px solid var(--deep);border-radius:10px;background:radial-gradient(120% 60% at 50% 0,#1a0d10,var(--surface) 55%);display:flex;flex-direction:column;overflow:hidden;animation:pulse 3s ease-in-out infinite,boot .55s cubic-bezier(.2,.74,.24,1)}
@keyframes pulse{50%{border-color:var(--red);box-shadow:0 0 28px rgba(200,30,40,.28)}}
@keyframes boot{from{opacity:0;transform:scale(.96) translateY(10px)}}
#hd{display:flex;align-items:center;gap:12px;height:50px;padding:0 14px 0 16px;border-bottom:1px solid var(--line);flex:none;background:linear-gradient(180deg,#0e1014,#0a0b0e)}
#hd svg{width:26px;height:26px;flex:none;filter:drop-shadow(0 0 6px rgba(255,45,55,.6))}
#hd b{letter-spacing:2px;font-size:14px;position:relative}#hd b i{font-style:normal;font-weight:400;color:var(--muted)}
#hd b::after{content:attr(data-t);position:absolute;left:0;top:0;color:var(--red);opacity:0;animation:glitch 7s steps(1) infinite;clip-path:inset(0 0 55% 0)}
@keyframes glitch{0%,90%,100%{opacity:0;transform:none}91%{opacity:.9;transform:translate(-2px,0)}93%{opacity:.9;transform:translate(2px,1px)}95%{opacity:0}}
#hd .tag{margin-left:auto;color:var(--dim);font-size:10.5px;letter-spacing:2px}
.knob{width:32px;height:32px;border-radius:50%;border:0;padding:0;cursor:pointer;color:#fff;font-size:13px;display:grid;place-items:center;background:radial-gradient(circle at 34% 26%,rgba(255,255,255,.6) 0,rgba(255,255,255,.1) 24%,transparent 46%),conic-gradient(from 200deg,#2b2e35,#8a909b,#2b2e35 22%,#a3a9b4 46%,#25282e 68%,#7c828d 86%,#2b2e35);box-shadow:inset 0 1px 0 rgba(255,255,255,.5),inset 0 -2px 4px rgba(0,0,0,.55),0 0 0 1px #000,0 4px 8px rgba(0,0,0,.7);transition:transform .12s,filter .2s}
.knob:hover{filter:brightness(1.2)}.knob:active{transform:translateY(2px) scale(.95);box-shadow:inset 0 3px 6px rgba(0,0,0,.85),0 0 0 1px #000}.knob[aria-pressed=true]{background:radial-gradient(circle at 34% 26%,rgba(255,255,255,.5) 0,transparent 40%),conic-gradient(from 200deg,#5e0c12,#ff5a62,#5e0c12 30%,#ff3a44 55%,#4a090e 75%,#5e0c12)}
#bd{flex:1;padding:16px 18px 10px;display:flex;flex-direction:column;gap:12px;min-height:0;overflow:hidden}
.k{color:var(--red);font-size:11px;letter-spacing:1.5px;text-transform:uppercase}.k::before{content:">_ ";font-weight:700}
#stage{display:flex;gap:14px;align-items:flex-start}
#av{flex:none;width:54px;height:54px;border-radius:50%;position:relative;display:grid;place-items:center;background:radial-gradient(circle at 35% 30%,#2a0f12,#0a0b0e);border:1px solid var(--deep);animation:avp 2.6s ease-in-out infinite}
#av svg{width:30px;height:30px}
#av::before,#av::after{content:"";position:absolute;inset:-1px;border-radius:50%;border:1px solid rgba(255,77,85,.5);animation:ring 2.6s ease-out infinite}#av::after{animation-delay:1.3s}
@keyframes ring{from{transform:scale(1);opacity:.7}to{transform:scale(1.7);opacity:0}}
@keyframes avp{50%{box-shadow:0 0 18px rgba(255,45,55,.45)}}
.bubble{position:relative;max-width:100%;padding:11px 14px;border-radius:14px;line-height:1.55;word-break:break-word;white-space:pre-wrap;animation:pop .5s cubic-bezier(.3,1.6,.5,1) both;transform-origin:0 0}
@keyframes pop{0%{opacity:0;transform:scale(.4) translateY(8px)}100%{opacity:1;transform:none}}
#bub{flex:1;min-width:0;background:linear-gradient(180deg,#1d1114,#150c0e);border:1px solid var(--deep);border-top-left-radius:3px;box-shadow:0 6px 22px rgba(0,0,0,.5),0 0 18px rgba(200,30,40,.15);font-size:14.5px}
#bub::before{content:"";position:absolute;left:-7px;top:12px;width:12px;height:12px;background:#1d1114;border-left:1px solid var(--deep);border-bottom:1px solid var(--deep);transform:rotate(45deg)}
#q{min-height:3.2em}#q .c{display:inline-block;width:8px;height:15px;background:var(--red);vertical-align:-2px;animation:blink 1s steps(1) infinite}
@keyframes blink{50%{opacity:0}}
.why{color:var(--dim);font-size:12px;border-left:2px solid var(--line);padding-left:10px;margin-left:68px}
#opts{display:flex;flex-direction:column;gap:8px}
.mb{position:relative;isolation:isolate;overflow:hidden;font:600 12px "DejaVu Sans Mono",monospace;letter-spacing:.06em;color:#eceef2;text-align:left;border:0;border-radius:7px;cursor:pointer;padding:10px 14px;text-shadow:0 -1px 0 rgba(0,0,0,.75);opacity:0;animation:rise .4s cubic-bezier(.2,.74,.24,1) forwards;
background:linear-gradient(180deg,rgba(255,255,255,.4) 0,rgba(255,255,255,.08) 8%,rgba(255,255,255,.02) 46%,rgba(0,0,0,.22) 54%,rgba(0,0,0,.42) 100%),linear-gradient(100deg,#4b505a 0,#23262c 20%,#868d98 36%,#343840 52%,#16181d 74%,#555b66 100%);
box-shadow:inset 0 1px 0 rgba(255,255,255,.6),inset 0 -2px 3px rgba(0,0,0,.55),0 0 0 1px #07080a,0 6px 12px -3px rgba(0,0,0,.75);transition:transform .14s,box-shadow .14s,filter .2s}
@keyframes rise{from{opacity:0;transform:translateX(-10px)}to{opacity:1}}
.mb:hover,.mb:focus-visible{filter:brightness(1.14);outline:none;box-shadow:inset 0 1px 0 rgba(255,255,255,.7),inset 0 -2px 3px rgba(0,0,0,.5),0 0 0 1px #000,0 0 0 2px rgba(200,30,40,.6),0 0 22px rgba(200,30,40,.3)}
.mb:active{transform:translateY(2px) scale(.99);filter:brightness(.88);box-shadow:inset 0 3px 7px rgba(0,0,0,.85),0 0 0 1px #000}
.mb b{color:#ff6b72;margin-right:10px}.mb.deny b{color:var(--dim)}.mb.red{background:linear-gradient(180deg,rgba(255,255,255,.45) 0,rgba(255,255,255,.1) 8%,rgba(0,0,0,.25) 54%,rgba(0,0,0,.5) 100%),linear-gradient(100deg,#8c141c 0,#c81e28 24%,#ff5a62 38%,#b0181f 54%,#5e0c12 78%,#a3202a 100%);color:#fff}
#chat{flex:1;min-height:90px;display:flex;flex-direction:column;border:1px solid var(--line);border-radius:10px;background:#06070a;overflow:hidden}
#chat .ch{padding:7px 12px;border-bottom:1px solid var(--line);color:var(--dim);font-size:10.5px;letter-spacing:2px;text-transform:uppercase}
#log{flex:1;min-height:0;overflow:auto;padding:10px 12px;display:flex;flex-direction:column;gap:8px}
#log .bubble{max-width:86%;font-size:12.5px;padding:8px 12px;animation-duration:.35s}
#log .me{align-self:flex-end;background:linear-gradient(180deg,#2a2d34,#1b1d22);border:1px solid #3a3e46;border-bottom-right-radius:3px;transform-origin:100% 100%}
#log .mg{align-self:flex-start;background:#1d1114;border:1px solid var(--deep);border-bottom-left-radius:3px;transform-origin:0 100%}
#log .think{display:inline-flex;gap:5px;align-items:center}#log .think i{width:6px;height:6px;border-radius:50%;background:var(--red);animation:dot 1s ease-in-out infinite}#log .think i:nth-child(2){animation-delay:.15s}#log .think i:nth-child(3){animation-delay:.3s}
@keyframes dot{0%,100%{opacity:.25;transform:translateY(0)}50%{opacity:1;transform:translateY(-3px)}}
#cf{display:flex;gap:8px;padding:8px;border-top:1px solid var(--line)}
#cin{flex:1;min-width:0;font:inherit;color:var(--text);background:var(--surface);border:1px solid var(--line);border-radius:7px;padding:9px 11px;outline:none}#cin:focus{border-color:var(--red);box-shadow:0 0 0 3px rgba(255,77,85,.12)}
#ft{height:30px;border-top:1px solid var(--line);display:flex;align-items:center;gap:12px;padding:0 16px;color:var(--dim);font-size:11px;flex:none}
#bar{flex:1;height:3px;background:var(--line);position:relative;overflow:hidden;border-radius:2px}#bar i{position:absolute;top:0;bottom:0;width:30%;background:linear-gradient(90deg,transparent,var(--red),transparent);animation:scan 1.8s ease-in-out infinite}
@keyframes scan{0%{left:-30%}100%{left:100%}}
#done{position:absolute;inset:0;background:var(--bg);display:none;align-items:center;justify-content:center;flex-direction:column;gap:10px;z-index:10;font-size:15px;color:var(--ok);letter-spacing:2px}
#done.on{display:flex;animation:boot .3s}#done small{color:var(--dim);font-size:11px;letter-spacing:1px}
@media(prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}.mb{opacity:1}}
"""

LOGO = '<svg viewBox="0 0 32 32"><path d="M6 25V8l5-3 5 3 5-3 5 3v17l-5 3-5-3-5 3-5-3Z" fill="none" stroke="#ff4d55" stroke-width="1.6"/><path d="M11 11v10m5-7v9m5-12v10" stroke="#ff4d55" stroke-width="1.6"/></svg>'

JS = """
const D=@@DATA@@,Q=D.question,box=document.getElementById('q');let i=0;
let AC=null,muted=false;try{muted=localStorage.getItem('mg.mute')==='1'}catch(e){}
function plop(f0,f1,gain){if(muted)return;try{AC=AC||new (window.AudioContext||window.webkitAudioContext)();if(AC.state==='suspended')AC.resume();const t=AC.currentTime,o=AC.createOscillator(),g=AC.createGain();o.type='sine';o.frequency.setValueAtTime(f0,t);o.frequency.exponentialRampToValueAtTime(f1,t+.11);g.gain.setValueAtTime(.0001,t);g.gain.exponentialRampToValueAtTime(gain,t+.012);g.gain.exponentialRampToValueAtTime(.0001,t+.17);o.connect(g);g.connect(AC.destination);o.start(t);o.stop(t+.2)}catch(e){}}
const mute=document.getElementById('mute');function paintMute(){mute.setAttribute('aria-pressed',muted?'false':'true');mute.textContent=muted?'\\u00d7':'\\u266a';mute.title=muted?'sound off':'sound on'}
mute.onclick=()=>{muted=!muted;try{localStorage.setItem('mg.mute',muted?'1':'0')}catch(e){}paintMute();if(!muted)plop(520,190,.06)};paintMute();
setTimeout(()=>plop(520,190,.06),120);document.addEventListener('pointerdown',()=>{if(AC&&AC.state==='suspended')AC.resume()},{once:true});
const type=()=>{box.textContent=Q.slice(0,i);const c=document.createElement('span');c.className='c';box.appendChild(c);if(i<Q.length){i++;setTimeout(type,Q.length>160?8:20)}else speak()};setTimeout(type,450);
function speak(){if(!D.speak||D.blocked||!('speechSynthesis' in window))return;try{const u=new SpeechSynthesisUtterance(Q);u.rate=1;window.speechSynthesis.speak(u)}catch(e){}}
const o=document.getElementById('opts');
D.options.forEach((t,n)=>{const b=document.createElement('button');b.className='mb'+(/^(deny|no|cancel|nein|abbrechen)/i.test(t)?' deny':(n==0?' red':''));b.style.animationDelay=(0.6+n*0.12)+'s';b.innerHTML='<b>['+(n+1)+']</b>';b.appendChild(document.createTextNode(t));b.onclick=()=>send(t);o.appendChild(b)});
const t0=Date.now(),tm=document.getElementById('tm');setInterval(()=>{const s=Math.floor((Date.now()-t0)/1000);tm.textContent='waiting '+String(Math.floor(s/60)).padStart(2,'0')+':'+String(s%60).padStart(2,'0')},500);
function send(a){plop(700,300,.04);fetch('/popup/'+D.id+'/answer',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({t:D.t,answer:a})}).then(r=>{if(!r.ok)throw 0;document.getElementById('done').classList.add('on');setTimeout(()=>window.close(),1400)}).catch(()=>{document.getElementById('tm').textContent='connection lost: try again'})}
const log=document.getElementById('log'),cin=document.getElementById('cin');
function bub(who,text){const d=document.createElement('div');d.className='bubble '+who;if(text)d.textContent=text;log.appendChild(d);log.scrollTop=log.scrollHeight;return d}
async function say(){const v=cin.value.trim();if(!v)return;cin.value='';plop(600,320,.03);bub('me',v);const th=bub('mg','');th.className='bubble mg think';th.innerHTML='<i></i><i></i><i></i>';
 try{const r=await fetch('/popup/'+D.id+'/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({t:D.t,text:v})});const j=await r.json();th.className='bubble mg';th.textContent=r.ok?(j.reply||'...'):(j.error||'error');plop(640,260,.045);log.scrollTop=log.scrollHeight}catch(e){th.className='bubble mg';th.textContent='no connection to Machine God'}}
document.getElementById('cf').onsubmit=e=>{e.preventDefault();say()};
document.addEventListener('keydown',e=>{if(document.activeElement===cin)return;const n=parseInt(e.key,10);if(n>=1&&n<=D.options.length)send(D.options[n-1]);if(e.key==='Escape')send(D.options[D.options.length-1]);if(e.key==='/'){e.preventDefault();cin.focus()}});
bub('mg','Ask me anything about this request. Press / to type.');
"""

CHAT_JS = """
const muteKey='mgd-popup-muted';
const muted=localStorage.getItem(muteKey)==='true'||window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const audioCtx=muted?null:((()=>{const ctx=new(window.AudioContext||window.webkitAudioContext)();const osc=ctx.createOscillator(),gain=ctx.createGain();osc.frequency.setValueAtTime(220,ctx.currentTime);osc.frequency.exponentialRampToValueAtTime(90,ctx.currentTime+0.12);gain.gain.setValueAtTime(0,ctx.currentTime);gain.gain.linearRampToValueAtTime(0.12,ctx.currentTime+0.02);gain.gain.exponentialRampToValueAtTime(0.001,ctx.currentTime+0.18);osc.connect(gain);gain.connect(ctx.destination);osc.start();osc.stop(ctx.currentTime+0.18);return ctx;})());
const chats=document.getElementById('chats'),input=document.getElementById('chat'),send=document.getElementById('send');
let chatVisible=false;
const addBubble=(text,isMg=(text==='The Human: '+input.value||'')||text.startsWith('Machine God:'))=>{const div=document.createElement('div');div.className='bubble'+(isMg?' mg':' human');div.textContent=text;chats.appendChild(div);chats.scrollTop=chats.scrollHeight;};
const addTyping=()=>{const div=document.createElement('div');div.className='bubble mg';div.innerHTML='<span class="typing">Machine God is thinking</span>';chats.appendChild(div);chats.scrollTop=chats.scrollHeight;};
const doChat=(text)=>{const clean=text.trim().slice(0,2000);if(!clean)return;addBubble('The Human: '+clean);fetch('/popup/'+D.id+'/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({t:D.t,text:clean})}).then(r=>{if(!r.ok)return;return r.json();}).then(d=>{if(d&&d.reply){const reply=d.reply.trim().slice(0,2000);const replyDiv=document.createElement('div');replyDiv.className='bubble mg';replyDiv.textContent=reply;chats.appendChild(replyDiv);chats.scrollTop=chats.scrollHeight;}}).catch(()=>{});};
input.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();doChat(input.value);input.value='';}});
send.addEventListener('click',()=>{doChat(input.value);input.value='';});
"""

CHAT_CSS = """
#chatsContainer{display:none}
#chatsContainer.show{display:flex;flex-direction:column;height:100%}
#chats{flex:1;overflow-y:auto;gap:8px;display:flex;flex-direction:column-reverse;padding:10px}
bubble message{display:block}
"""

CHAT_HTML = """
<div id="chatsContainer" class="popin">
  <div id="chats"></div>
  <div id="inputArea">
    <input id="chat" placeholder="Ask Machine God..." maxlength="2000">
    <button id="send">&#8634;</button>
  </div>
</div>
<script>%s</script>
<script>%s</script>
<script>
(function(){
if(muted||!audioCtx)return;
const playPlop=()=>{};
})();
document.addEventListener('DOMContentLoaded',()=>{if(!muted&&audioCtx){const playPlop=()=>{};}});
</script>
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
    data = json.dumps({"id": ask["id"], "t": ask["token"], "question": ask["question"], "options": ask["options"],
                       "speak": bool(ask.get("popup_speak")), "blocked": bool(ask.get("blocked"))}).replace("</", "<\\/")
    kind = html.escape(ask.get("kind", "question")).upper()
    why = '<div class="why">%s</div>' % html.escape(ask["why"]) if ask.get("why") else ""
    qr = ask.get("qr")
    image = '<img id="qr" alt="WhatsApp linking QR code">' if qr else ""
    blocked = ' &middot; voice blocked' if ask.get("blocked") else ""
    page = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Machine God needs you</title><style>@@CSS@@</style></head><body>'
            '<div id="win"><div id="hd">@@LOGO@@<b data-t="MACHINE GOD">MACHINE GOD <i>needs you</i></b><span class="tag">@@KIND@@@@BLOCKED@@</span>'
            '<button class="knob" id="mute" type="button" aria-label="sound on or off" aria-pressed="true">&#9834;</button></div>'
            '<div id="bd"><div class="k">request @@ID@@</div>'
            '<div id="stage"><div id="av">@@LOGO@@</div><div class="bubble" id="bub"><div id="q"></div></div></div>@@WHY@@@@IMG@@<div id="opts"></div>'
            '<div id="chat"><div class="ch">chat with machine god</div><div id="log" aria-live="polite"></div>'
            '<form id="cf" autocomplete="off"><input id="cin" maxlength="2000" placeholder="Type to Machine God..." aria-label="message"><button class="mb red" type="submit" style="opacity:1;animation:none">Send</button></form></div></div>'
            '<div id="ft"><span>press 1-@@N@@, Esc = last option, / = chat</span><div id="bar"><i></i></div><span id="tm">waiting 00:00</span></div>'
            '<div id="done">&gt;_ ANSWER SENT<small>Machine God continues</small></div></div><script>@@JS@@</script></body></html>')
    for k, v in (("@@CSS@@", CSS + _asset("metal.css") + POP_STONE + re.sub(r"@font-face\{[^}]*\}", "", _asset("pixel.css")) + (QR_CSS if qr else "")), ("@@LOGO@@", LOGO), ("@@KIND@@", kind), ("@@BLOCKED@@", blocked), ("@@ID@@", html.escape(ask["id"])),
                 ("@@WHY@@", why), ("@@IMG@@", image), ("@@N@@", str(max(1, len(ask["options"])))), ("@@JS@@", JS.replace("@@DATA@@", data) + POP_JS + (QR_JS if qr else ""))):
        page = page.replace(k, v)
    return page
