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
.bubble{position:relative;max-width:80%;padding:10px 14px;border-radius:12px;font-size:14px;line-height:1.4;background:var(--el);border:1px solid var(--line);box-shadow:0 2px 4px rgba(0,0,0,.2)}
.bubble.mg{background:var(--red);color:var(--text);border-color:var(--deep)}
.bubble.human{align-self:flex-end;background:var(--el);border-color:var(--line)}
.bubble::after{content:"";position:absolute;bottom:0;-1px 1px;background:var(--surface);transform:rotate(45deg);width:12px;height:12px;z-index:2}
.bubble.mg::after{right:-5px;bottom:-5px}
.bubble.human::after{left:-5px;bottom:-5px}
.typing{opacity:.6;font-size:16px;color:var(--muted);animation:dots 1.4s infinite}
@keyframes dots{0%{content:"..."}50%{content:".."}100%{content:"."}}
#chats{display:flex;flex-direction:column;gap:8px;margin-top:auto;min-height:0;overflow-y:auto}
#inputArea{display:flex;gap:8px;align-items:center;padding:8px 10px;background:var(--el);border-top:1px solid var(--line)}
#chat{width:120px;font:inherit;background:var(--surface);border:1px solid var(--line);border-radius:4px;padding:4px 8px;color:var(--text);outline:none}
#send{display:inline-flex;align-items:center;justify-content:center;width:28px;height:28px;border:none;background:var(--red);border-radius:4px;cursor:pointer;color:var(--text);font-weight:700;opacity:0;animation:rise .35s ease-out .5s forwards}
@keyframes rise{from{opacity:0;transform:translateX(-6px)}to{opacity:1}}
#send:hover{background:var(--wash);border-color:var(--red)}
#chatContainer{display:none}
#chatContainer.show{display:flex;flex-direction:column;height:100%}
</style><style id="chat-style"></style>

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
