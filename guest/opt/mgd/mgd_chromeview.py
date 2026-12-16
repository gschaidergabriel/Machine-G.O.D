#!/usr/bin/env python3
"""mgd_chromeview: Machine God's own Chrome as a page INSIDE the Machine God GUI (tab "Chrome").
Guest side: inject(page) adds the tab, a live view and a URL bar. Host side (used by mgd_browser.py on 127.0.0.1:8865): tabs(), stream(), do_input().
The view is a DevTools screencast of the agent's real Chrome (JPEG frames over SSE) and the human's clicks/keys go back as trusted input, so the owner can log in
(Google, WhatsApp) right in the GUI. The agent itself still reads text only, never these frames. Same module pattern as mgd_minibrowser: inject(page)."""
import json, select, socket, time, urllib.parse

UI_CSS = r"""#p-chrome{padding:12px;overflow:hidden;height:100%;box-sizing:border-box}#p-chrome.on{display:flex;flex-direction:column}
#cvp{display:flex;flex-direction:column;gap:8px;min-height:0;flex:1}.cvh{display:flex;gap:6px;align-items:center;position:sticky;top:0;z-index:5;background:#0b0b0d;padding:4px 120px 4px 0}#cvu{font-size:15px!important}.cvn{color:#ef5359;letter-spacing:1.5px;font-size:12px;margin-right:6px}
.cvh button,.cvh select{font:inherit;color:#ececf0;background:#101012;border:1px solid #28282e;border-radius:3px;padding:5px 9px;cursor:pointer}.cvh button:hover{border-color:#ef5359;background:#271416}
#cvu{flex:1;font:inherit;color:#ececf0;background:#0b0b0d;border:1px solid #28282e;border-radius:3px;padding:6px 9px}#cvu:focus{outline:none;border-color:#ef5359}
#cvs{color:#7f7f8c;font-size:11px;min-height:14px}#cvw{flex:1;min-height:0;overflow:auto;border:1px solid #28282e;background:#000;display:flex;align-items:flex-start;justify-content:center;outline:none}#cvw:focus{border-color:#a72b32}
#cvi{width:100%;height:auto;cursor:default;user-select:none}"""
UI_HTML = r"""<div id="cvp"><div class="cvh"><span class="cvn">CHROME</span><button id="cvk" type="button" title="back">&larr;</button><button id="cvf" type="button" title="forward">&rarr;</button><button id="cvr" type="button" title="reload">&#8635;</button><input id="cvu" type="text" placeholder="URL or search (Machine God's own Chrome)" autocomplete="off" spellcheck="false" maxlength="2048"><button id="cvg" type="button">Go</button><select id="cvt" title="tab"></select></div><div id="cvs"></div><div id="cvw" tabindex="0"><img id="cvi" alt="" draggable="false"></div></div>"""
UI_JS = r"""(function(){
var BR=location.protocol+"//"+location.hostname+":"+(window.MGD_BROWSER_PORT||8865);
var bar=document.getElementById("bar"),panes=document.getElementById("panes"),p=document.getElementById("cvp");
if(!bar||!panes||!p)return;
var u=document.getElementById("cvu"),img=document.getElementById("cvi"),wrap=document.getElementById("cvw"),sel=document.getElementById("cvt"),st=document.getElementById("cvs");
var tabs=bar.querySelectorAll(".tab"),tab=document.createElement("div");tab.className="tab";tab.setAttribute("data-t","chrome");tab.textContent="Browser";tab.setAttribute("data-i","\u25CE");
tabs[0].insertAdjacentElement("afterend",tab);
var pane=document.createElement("div");pane.className="pane";pane.id="p-chrome";panes.appendChild(pane);pane.appendChild(p);
var es=null,W=1280,H=800,id="",last=0;
function say(t){st.textContent=t;}
function post(o){o.id=id;return fetch(BR+"/view/input",{method:"POST",headers:{"Content-Type":"application/json","X-MGD":"1"},body:JSON.stringify(o)}).then(function(r){return r.json();}).catch(function(){say("bridge unreachable ("+BR+") - is Machine God open on the host?");return {};});}
function stop(){if(es){es.close();es=null;}}
function start(){stop();if(!id)return;es=new EventSource(BR+"/view/stream?id="+encodeURIComponent(id));
 es.onmessage=function(e){var j=JSON.parse(e.data);W=j.w||W;H=j.h||H;img.src="data:image/jpeg;base64,"+j.img;last=Date.now();};
 es.onerror=function(){say("stream interrupted, retrying ...");};}
function load(){return fetch(BR+"/view/tabs").then(function(r){return r.json();}).then(function(j){
 var t=j.tabs||[];sel.textContent="";t.forEach(function(x){var o=document.createElement("option");o.value=x.id;o.textContent=(x.title||x.url||"tab").slice(0,40);sel.appendChild(o);});
 if(!t.length){say("no tab open");return;}
 if(!id||!t.some(function(x){return x.id===id;})){id=t[0].id;start();}sel.value=id;
 var cur=t.filter(function(x){return x.id===id;})[0];if(cur&&document.activeElement!==u)u.value=cur.url;say(cur?cur.title:"");
 }).catch(function(){say("bridge unreachable ("+BR+") - is Machine God open on the host?");});}
sel.onchange=function(){id=sel.value;start();};
function openTab(){try{cur="chrome";act("chrome");stopStream();stopOkulusPoll();}catch(e){}load();wrap.focus();}
tab.onclick=openTab;
function go(){var v=u.value.trim();if(v)post({type:"nav",url:v}).then(function(){setTimeout(load,1200);});}
document.getElementById("cvg").onclick=go;u.onkeydown=function(e){if(e.key==="Enter")go();};window.MGD_BROWSER_GO=function(v){u.value=v;go();};
document.getElementById("cvr").onclick=function(){post({type:"reload"});};
document.getElementById("cvk").onclick=function(){post({type:"back"});};
document.getElementById("cvf").onclick=function(){post({type:"forward"});};
function pos(e){var r=img.getBoundingClientRect();return {x:(e.clientX-r.left)/r.width*W,y:(e.clientY-r.top)/r.height*H};}
img.onclick=function(e){wrap.focus();var q=pos(e);q.type="click";post(q);};
img.ondblclick=function(e){var q=pos(e);q.type="click";q.n=2;post(q);};
wrap.addEventListener("wheel",function(e){e.preventDefault();var q=pos(e);q.type="scroll";q.dy=e.deltaY;q.dx=e.deltaX;post(q);},{passive:false});
wrap.addEventListener("paste",function(e){e.preventDefault();var t=(e.clipboardData||window.clipboardData).getData("text");if(t)post({type:"text",text:t});});
wrap.addEventListener("keydown",function(e){if(e.ctrlKey&&!e.altKey&&e.key.toLowerCase()==="v")return;e.preventDefault();
 var k=e.key;if(k.length===1&&!e.ctrlKey&&!e.metaKey&&!e.altKey){post({type:"text",text:k});return;}
 if(["Shift","Control","Alt","Meta","CapsLock"].indexOf(k)>=0)return;
 var c=(e.ctrlKey?"ctrl+":"")+(e.altKey?"alt+":"")+(e.shiftKey&&k.length>1?"shift+":"")+(k===" "?"space":k.toLowerCase());post({type:"key",text:c});});
setInterval(function(){var on=p.offsetParent!==null;if(on&&!es&&id)start();if(!on&&es)stop();},2000);
})();"""


def inject(page):
    if not isinstance(page, str):
        return page
    h = page.find("</head>")
    if h != -1:
        page = page[:h] + "<style>" + UI_CSS + "</style>" + page[h:]
    e = page.rfind("</body>")
    if e != -1:
        page = page[:e] + UI_HTML + "<script>" + UI_JS + "</script>" + page[e:]
    return page


# ---- host side (mgd_browser.py) -------------------------------------------------------------------------------------------------
def _page(tid):
    import mgd_chrome
    mgd_chrome.ensure()
    for x in mgd_chrome.http("/json/list"):
        if x.get("id") == tid and x.get("type") == "page":
            return mgd_chrome, x
    raise KeyError("tab %s not found" % tid)


def tabs():
    import mgd_chrome
    mgd_chrome.ensure()
    return [{"id": x["id"], "title": x.get("title", "")[:80], "url": x.get("url", "")[:300]} for x in mgd_chrome.http("/json/list") if x.get("type") == "page"]


def _shot(w2):
    """One still frame (the screencast sends nothing while the page is idle, so an idle view would stay blank)."""
    m = w2.call("Page.getLayoutMetrics")["cssVisualViewport"]
    d = w2.call("Page.captureScreenshot", {"format": "jpeg", "quality": 55})["data"]
    return ("data: " + json.dumps({"w": m["clientWidth"], "h": m["clientHeight"], "img": d}) + "\n\n").encode()


def stream(write, tid):
    """SSE: one JPEG frame per message until the client goes away. write(bytes) raises when the client is gone."""
    mc, x = _page(tid)
    w = mc.WS(x["webSocketDebuggerUrl"], timeout=30)
    w2 = mc.WS(x["webSocketDebuggerUrl"], timeout=30)
    try:
        w.call("Page.bringToFront")   # a background tab renders no frames; the user opened this view on purpose
        w.call("Page.startScreencast", {"format": "jpeg", "quality": 70, "maxWidth": 1920, "maxHeight": 1200, "everyNthFrame": 1})
        while True:
            if not select.select([w.s], [], [], 2)[0]:
                write(_shot(w2))
                continue
            m = w.recv()
            if m.get("method") == "Page.screencastFrame":
                p = m["params"]
                md = p.get("metadata", {})
                write(("data: " + json.dumps({"w": md.get("deviceWidth"), "h": md.get("deviceHeight"), "img": p["data"]}) + "\n\n").encode())
                w.n += 1
                w.send({"id": w.n, "method": "Page.screencastFrameAck", "params": {"sessionId": p["sessionId"]}})
    finally:
        try:
            w.call("Page.stopScreencast")
        except Exception:
            pass
        w.s.close()
        w2.s.close()


def to_url(v):
    v = v.strip()
    if "://" in v:
        return v
    return "https://" + v if "." in v and " " not in v else "https://www.google.com/search?q=" + urllib.parse.quote(v)


def do_input(b):
    mc, x = _page(str(b.get("id", "")))
    w = mc.WS(x["webSocketDebuggerUrl"], timeout=15)
    t = b.get("type")
    try:
        if t == "click":
            mc.mouse(w, float(b["x"]), float(b["y"]), "click", int(b.get("n", 1)))
        elif t == "scroll":
            w.call("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": float(b["x"]), "y": float(b["y"]), "deltaX": float(b.get("dx", 0)), "deltaY": float(b.get("dy", 0))})
        elif t == "text":
            w.call("Input.insertText", {"text": str(b.get("text", ""))[:5000]})
        elif t == "key":
            mc.key(w, str(b.get("text", ""))[:40])
        elif t == "nav":
            w.call("Page.navigate", {"url": to_url(str(b.get("url", "")))})
        elif t == "reload":
            w.call("Page.reload")
        elif t in ("back", "forward"):
            h = w.call("Page.getNavigationHistory")
            i = h["currentIndex"] + (-1 if t == "back" else 1)
            if 0 <= i < len(h["entries"]):
                w.call("Page.navigateToHistoryEntry", {"entryId": h["entries"][i]["id"]})
        else:
            raise ValueError("unknown input type")
    finally:
        w.s.close()
    return {"ok": True}
