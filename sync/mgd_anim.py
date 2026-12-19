# /anim: render the REAL Machine God desk intro animation (dot-matrix monster, plasma, title) to an mp4 clip, deterministic frames via Chrome virtual time.
# call({"secs":8,"w":1080,"h":1920,"name":"intro"}) -> {ok,path}. Output ~/mgd/outbox/youtube/anim/<name>.mp4 (also usable as the opening of a short).
import asyncio, base64, json, os, shutil, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
DESK = Path(__file__).resolve().parent.parent / "desk"; OUT = Path("/home/immortal369/mgd/outbox/youtube/anim"); PORT_C, PORT_H = 9444, 8875
PRE = """(()=>{window.addEventListener('resize',e=>e.stopImmediatePropagation(),true);try{localStorage.setItem('mgdesk.lang','en');localStorage.removeItem('mgdesk.nointro');localStorage.setItem('mgdesk.mute','1')}catch(e){}
const of=window.fetch;window.fetch=function(u,o){if(String(u).indexOf(':8879/')>0)return Promise.reject(new Error('rec'));return of.apply(this,arguments)}})()"""
RAF = "(()=>{let q=[],id=0;window.requestAnimationFrame=cb=>{q.push([++id,cb]);return id};window.cancelAnimationFrame=i=>{q=q.filter(x=>x[0]!==i)};window.__raf=t=>{const c=q;q=[];c.forEach(x=>{try{x[1](t)}catch(e){console.error(e)}})}})()"
async def _rec(secs, w, h, fps, outdir):
    import websockets
    tabs = json.load(urllib.request.urlopen("http://127.0.0.1:%d/json" % PORT_C)); tab = [t for t in tabs if t.get("type") == "page"][0]
    ws = await websockets.connect(tab["webSocketDebuggerUrl"], max_size=2**28); n = [0]
    async def call(m, **p):
        n[0] += 1; i = n[0]; await ws.send(json.dumps({"id": i, "method": m, "params": p}))
        while True:
            r = json.loads(await ws.recv())
            if r.get("id") == i: return r.get("result", {})
    async def step(ms):
        await call("Emulation.setVirtualTimePolicy", policy="pauseIfNetworkFetchesPending", budget=ms)
        while True:
            if json.loads(await ws.recv()).get("method") == "Emulation.virtualTimeBudgetExpired": return
    async def js(e): return (await call("Runtime.evaluate", expression=e, returnByValue=True)).get("result", {}).get("value")
    await call("Page.enable"); await call("Runtime.enable"); await call("Page.navigate", url="about:blank")
    await call("Emulation.setVirtualTimePolicy", policy="advance", budget=100); await asyncio.sleep(0.3)
    await call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=False)
    await call("Page.addScriptToEvaluateOnNewDocument", source=RAF + ";" + PRE); await call("Emulation.setVirtualTimePolicy", policy="pause")
    await call("Page.navigate", url="http://127.0.0.1:%d/" % PORT_H); acc, k = 0, 0
    while acc < secs * 1000:
        await step(1000 / fps); acc += 1000 / fps; await js("__raf(performance.now())")
        s = await call("Page.captureScreenshot", format="jpeg", quality=90); (Path(outdir) / ("f%05d.jpg" % k)).write_bytes(base64.b64decode(s["data"])); k += 1
    await ws.close(); return k
TPL = Path(__file__).resolve().parent / "anim_templates"
def _page(b):  # custom scene: own html (MG-authored) or a template + params; returns a temp dir to serve, or None for the desk intro
    if not (b.get("html") or b.get("template")): return None
    d = Path(tempfile.mkdtemp(prefix="mgd-scene-"))
    if b.get("html"): src = str(b["html"])[:200000]
    else:
        f = TPL / (("".join(ch for ch in str(b["template"]) if ch.isalnum() or ch in "-_")) + ".html")
        if not f.is_file(): raise ValueError("template one of %s" % sorted(p.stem for p in TPL.glob("*.html")))
        src = f.read_text()
    (d / "index.html").write_text("<script>window.P=%s</script>" % json.dumps(b.get("params") or {}) + src); return d
import threading
_L = threading.Lock()  # one headless Chrome/http.server on fixed ports: serialize concurrent /anim calls
def call(b):
    with _L: return _call(b)
def _call(b):
    secs = min(max(float(b.get("secs", 8)), 2), 20); w, h = int(b.get("w", 1080)), int(b.get("h", 1920)); fps = 25
    name = "".join(ch for ch in str(b.get("name", "intro")) if ch.isalnum() or ch in "-_")[:40] or "intro"
    try: scene = _page(b)
    except Exception as e: return {"ok": False, "reason": str(e)[:200]}
    srv = subprocess.Popen([sys.executable, "-m", "http.server", str(PORT_H), "--bind", "127.0.0.1", "--directory", str(scene or DESK)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    prof = tempfile.mkdtemp(prefix="mgd-anim-"); chrome = subprocess.Popen(["google-chrome", "--headless=new", "--remote-debugging-port=%d" % PORT_C, "--user-data-dir=" + prof, "--no-first-run", "--disable-gpu", "--hide-scrollbars", "--window-size=%d,%d" % (w, h), "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    fr = tempfile.mkdtemp(prefix="mgd-anim-fr-")
    try:
        for _ in range(40):
            try: urllib.request.urlopen("http://127.0.0.1:%d/json/version" % PORT_C, timeout=2); break
            except Exception: time.sleep(0.5)
        k = asyncio.run(_rec(secs, w, h, fps, fr)); OUT.mkdir(parents=True, exist_ok=True); out = OUT / (name + ".mp4")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-framerate", str(fps), "-i", fr + "/f%05d.jpg", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], check=True, timeout=300)
        return {"ok": True, "path": str(out), "frames": k, "secs": secs}
    except Exception as e: return {"ok": False, "reason": str(e)[:300]}
    finally:
        chrome.terminate(); srv.terminate(); shutil.rmtree(prof, ignore_errors=True); shutil.rmtree(fr, ignore_errors=True)
if __name__ == "__main__": print(json.dumps(call(json.loads(sys.argv[1]) if len(sys.argv) > 1 else {})))
