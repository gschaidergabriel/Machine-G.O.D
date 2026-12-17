#!/usr/bin/env python3
"""Regenerate docs/img/studio-*.png for docs/IMAGE-STUDIO.md.

These are screenshots of the REAL studio.js/studio.css running against a MOCK API on 127.0.0.1:8899
(drawn sample images, no ChatGPT call, no key). Headless Chrome only, on this machine only.
Usage: python3 tools/make_studio_screenshots.py [outdir]   (default docs/img)
"""
import http.server
import io
import json
import os
import subprocess
import sys
import threading

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "..", "guest", "opt", "mgd", "assets")
OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "docs", "img"))
PORT = 8899


def scene(house):
    im = Image.new("RGB", (960, 600), (24, 24, 28))
    d = ImageDraw.Draw(im)
    for y in range(380):
        c = 30 + y // 8
        d.line([(0, y), (960, y)], fill=(c, c, c + 4))
    d.ellipse([740, 60, 840, 160], fill=(214, 214, 214))
    d.polygon([(0, 380), (220, 250), (470, 380)], fill=(48, 48, 52))
    d.polygon([(330, 380), (620, 210), (960, 380)], fill=(58, 58, 62))
    d.rectangle([0, 380, 960, 600], fill=(38, 40, 38))
    if house:
        d.rectangle([380, 330, 560, 480], fill=(120, 116, 110))
        d.polygon([(365, 332), (470, 250), (575, 332)], fill=(80, 30, 34))
        d.rectangle([450, 400, 490, 480], fill=(30, 26, 24))
        d.rectangle([400, 355, 435, 390], fill=(200, 190, 150))
    else:
        d.rectangle([465, 380, 485, 480], fill=(70, 50, 36))
        d.ellipse([410, 270, 540, 400], fill=(36, 80, 44))
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


MEDIA = {"m1": scene(True), "edited": scene(False)}


def sample_video():
    """A real H.264 clip made by the real host module (mgd_mediahost) from the two sample scenes."""
    import tempfile
    sys.path.insert(0, os.path.join(HERE, "..", "guest", "opt", "mgd"))
    import mgd_mediahost
    with tempfile.TemporaryDirectory() as td:
        for n in ("m1", "edited"):
            open(os.path.join(td, n + ".png"), "wb").write(MEDIA[n])
        dst = os.path.join(td, "v.mp4")
        err = mgd_mediahost.make_video([os.path.join(td, "m1.png"), os.path.join(td, "edited.png")], dst, 1280, 720, secs=2, fps=24)
        return b"" if err else open(dst, "rb").read()
JOBS = {}
N = [0]
SCENE = [""]
PAGE = b"""<!doctype html><meta charset=utf-8><title>studio harness</title>
<body style='margin:0;background:#0a0a0a;color:#ddd;font:14px system-ui'>
<link rel=stylesheet href=/assets/studio.css><link rel=stylesheet href=/assets/logins.css>
<div id=p-mg style='position:relative;height:100vh'>
<div id=tbar style='padding:10px 14px;background:#141414;border-bottom:1px solid #2a2a2a'><b style='color:#ff2d37'>MACHINE GOD</b>
 <button id=tmedia style='margin-left:16px'>Media 1</button></div>
<div id=mgt style='padding:18px;font:13px monospace;color:#999'>console session (harness)<br>$ mgd-image generate "a quiet hill at dusk"</div></div>
<script>var S={mg:{ws:{readyState:1,sent:[],send:function(t){this.sent.push(t)}}}}</script>
<script src=/assets/studio.js></script><script src=/assets/logins.js></script>
<script>
var sc=new URLSearchParams(location.search).get("s"),Q=function(s){return document.querySelector(s)};
function by(t){return [].find.call(document.querySelectorAll("button"),function(b){return (b.textContent+" "+b.title).toLowerCase().indexOf(t)>=0})}
function stroke(pts){var w=Q(".mgs-stage-wrap"),ev=function(t,p){w.dispatchEvent(new PointerEvent(t,{clientX:p[0],clientY:p[1],button:0,buttons:1,pointerId:1,bubbles:true}))};
 ev("pointerdown",pts[0]);pts.slice(1).forEach(function(p){ev("pointermove",p)});ev("pointerup",pts[pts.length-1])}
function paintHouse(){var r=Q(".mgs-stage").getBoundingClientRect(),k=r.width/960,x=r.left,y=r.top,P=[];
 for(var i=0;i<14;i++){var yy=y+(300+i*14)*k;P.push([x+395*k,yy]);P.push([x+545*k,yy])}stroke(P)}
function type(t){var i=Q(".mgs-chat-input");i.value=t;i.dispatchEvent(new Event("input",{bubbles:true}))}
if(sc>=8){setTimeout(function(){window.mgdStudio.open("m1")},200);
 setTimeout(function(){var z=Q(".mgs-select");z.value=sc==9?"4k":"fullhd";z.dispatchEvent(new Event("change"));
  if(sc==8){by("export size").click()} else {by("video").click()}
  if(sc==10){setTimeout(function(){by("make video").click()},500)}
 },900)}
else if(sc>=6){setTimeout(function(){window.mgdLogins.open()},500);
 setTimeout(function(){by("tick chatgpt").click()},1800);
 if(sc==7)setTimeout(function(){by("move 2").click()},2400)}
else if(sc){setTimeout(function(){window.mgdStudio.open("m1")},200);
 setTimeout(function(){
  if(sc>=2){by("brush")&&by("brush").click();paintHouse();type("Remove the marked house and put a pine tree there")}
  if(sc==3||sc==5){by("apply").click()}
  if(sc==5){setTimeout(function(){var c=by("compare");c&&c.click()},2600)}
 },900)}
</script>"""


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def out(self, c, b, t="application/json"):
        if not isinstance(b, bytes):
            b = json.dumps(b).encode()
        self.send_response(c)
        self.send_header("Content-Type", t)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/":
            return self.out(200, PAGE, "text/html")
        if p.startswith("/assets/"):
            f = os.path.join(ASSETS, os.path.basename(p))
            return self.out(200, open(f, "rb").read(), "text/css" if p.endswith("css") else "text/javascript")
        if p == "/api/logins/profiles":
            return self.out(200, {"profiles": [{"dir": "Profile 1", "name": "Example User", "has_cookies": True}],
                                  "presets": {"ChatGPT / OpenAI": ["chatgpt.com", "openai.com"], "Grok / X": ["grok.com", "x.com", "x.ai"]}})
        if p == "/api/logins/sites":
            return self.out(200, {"sites": [{"domain": d, "count": n} for d, n in (
                ("google.com", 31), ("chatgpt.com", 14), ("github.com", 12), ("openai.com", 9), ("x.com", 8), ("youtube.com", 7), ("wikipedia.org", 4))]})
        if p.startswith("/api/media/"):
            k = p.rsplit("/", 1)[1]
            return self.out(200, MEDIA[k], "video/mp4" if k == "vid" else "image/png")
        if p.startswith("/api/image/job/"):
            j = JOBS.get(p.rsplit("/", 1)[1])
            if j:
                j["polls"] += 1
            if not j or j["polls"] <= j["need"]:
                return self.out(200, {"status": "running"})
            if j.get("video"):
                return self.out(200, {"status": "done", "media": "vid", "mime": "video/mp4", "size": "1920x1080"})
            return self.out(200, {"status": "done", "media": "edited", "mime": "image/png", "size": j.get("size"), "upscaled": bool(j.get("size"))})
        self.out(404, {})

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        kind = self.path.rsplit("/", 1)[1]
        if self.path == "/api/logins/transfer":
            return self.out(200, {"ok": True, "domains": 2, "cookies": 23, "backup": None})
        if self.path == "/api/logins/setup":
            return self.out(200, {"chrome": True, "extension": "mock-extension-id", "chatgpt": "logged_in", "codex_bridge_switch": {"chatgpt": {"on": True}},
                                  "codex": {"codex_cli": True, "chatgpt_task": True, "pcbridge-gate": "active", "pcbridge-remote": "active"}})
        N[0] += 1
        jid = "j%06d" % N[0]
        # scene 3 stays "running" (locked chat + timer); scene 5 finishes on the 3rd poll (virtual time is faster than real)
        JOBS[jid] = {"polls": 0, "need": 10 ** 9 if SCENE[0] == "3" else 2, "video": kind == "video", "size": "1920x1080" if kind == "resize" else None}
        self.out(200, {"job": jid, "eta": {"video": 45, "resize": 6}.get(kind, 70), "kind": kind})


def shot(s, name, w=1440, h=900, budget=8000):
    SCENE[0] = str(s)
    out = os.path.join(OUT, name)
    subprocess.run(["google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                    "--user-data-dir=/tmp/mgd-shot-profile", "--window-size=%d,%d" % (w, h),
                    "--virtual-time-budget=%d" % budget, "--screenshot=" + out,
                    "http://127.0.0.1:%d/?s=%s" % (PORT, s)], check=True, capture_output=True, timeout=90)
    print(out, os.path.getsize(out))


def main():
    os.makedirs(OUT, exist_ok=True)
    MEDIA["vid"] = sample_video()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    shot(1, "studio-1-open.png", budget=4000)
    shot(2, "studio-2-mask.png", budget=5000)
    shot(3, "studio-3-timer-locked.png", budget=9000)
    shot(5, "studio-4-result-compare.png", budget=12000)
    shot(6, "logins-1-pick.png", budget=5000)
    shot(7, "logins-2-selfsetup.png", budget=8000)
    shot(8, "studio-5-export-size.png", budget=12000)
    shot(9, "studio-6-video-panel.png", budget=5000)
    srv.shutdown()


if __name__ == "__main__":
    main()
