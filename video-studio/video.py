#!/usr/bin/env python3
# CLI for the multimedia studio (also called as `video`). multimedia url | new "prompt" [--mode photo|video] [--style S] [--seconds N] [--voice V]
#   [--n 4] [--aspect 16:9] [--ref RID ...] | ref FILE-or-YouTube-URL | show ID | approve ID | list | status
import argparse, json, os, sys, time, urllib.request, urllib.parse
ROOT = os.path.dirname(os.path.realpath(__file__)); BASE = f"http://127.0.0.1:{os.environ.get('STUDIO_PORT', '18797')}"
KEY = open(os.path.join(ROOT, "run", "studio_key")).read().strip()
def call(path, data=None, method=None):
    req = urllib.request.Request(BASE + path, data=None if data is None else json.dumps(data).encode(), method=method or ("POST" if data is not None else "GET"), headers={"X-Key": KEY})
    with urllib.request.urlopen(req, timeout=30) as r: return json.load(r)
a = argparse.ArgumentParser(); a.add_argument("cmd"); a.add_argument("arg", nargs="?"); a.add_argument("--style"); a.add_argument("--mode", default="video", choices=("photo", "video"))
a.add_argument("--n", type=int, default=4); a.add_argument("--aspect", default="16:9"); a.add_argument("--ref", action="append", default=[])
a.add_argument("--seconds", type=int, default=60); a.add_argument("--voice"); a.add_argument("--json", action="store_true"); a.add_argument("--timeout", type=int, default=1800)
o = a.parse_args()
def out(x, txt): print(json.dumps(x) if o.json else txt)
def wait(jid, until):
    t0 = time.time()
    while time.time() - t0 < o.timeout:
        j = call(f"/api/jobs/{jid}")
        if j["meta"].get("status") in until: return j
        time.sleep(3)
    sys.exit(3)
if o.cmd == "url": print(call("/api/ott", {})["url"])  # one-time, 90 s; do not log it
elif o.cmd == "list": [print(j["id"], j["status"], (j["prompt"] or "")[:60]) for j in call("/api/jobs")]
elif o.cmd == "new":
    jid = call("/api/jobs", dict(prompt=o.arg, mode=o.mode, style=o.style, seconds=o.seconds, voice=o.voice, n=o.n, aspect=o.aspect, refs=o.ref))["id"]
    j = wait(jid, ("planned", "failed")); p = j["plan"] or {}
    if o.mode == "photo": out(j, f"{jid} {j['meta']['status']} · {len(p.get('images', []))} images · {p.get('source')}\n" + "\n".join(f"  {x['id']} {x['prompt']}" for x in p.get("images", [])))
    else: out(j, f"{jid} {j['meta']['status']} · {len(p.get('beats', []))} beats · ~{p.get('est')}s · {p.get('source')}\n" + "\n".join(f"  {b['id']} [{b['kind']}] {b['vo']}" for b in p.get("beats", [])))
elif o.cmd == "show": j = call(f"/api/jobs/{o.arg}"); print(json.dumps(j, indent=1))
elif o.cmd == "approve":
    call(f"/api/jobs/{o.arg}/approve", {}); j = wait(o.arg, ("done", "failed"))
    out(j, f"{o.arg} {j['meta']['status']} {json.dumps(j['meta'].get('result') or j['meta'].get('error'))}\n{ROOT}/jobs/{o.arg}/" + ("*.jpg" if j["meta"].get("mode") == "photo" else "out.mp4"))
    sys.exit(0 if j["meta"]["status"] == "done" else 1)
elif o.cmd == "ref":
    if os.path.isfile(o.arg or ""):
        req = urllib.request.Request(BASE + "/api/refs", data=open(o.arg, "rb").read(), headers={"X-Key": KEY, "X-Filename": urllib.parse.quote(os.path.basename(o.arg))})
        rid = json.load(urllib.request.urlopen(req, timeout=120))["id"]
    else: rid = call("/api/refs/youtube", {"url": o.arg})["id"]
    t0 = time.time()
    while time.time() - t0 < o.timeout:
        r = call(f"/api/refs/{rid}")
        if r["status"] in ("ready", "failed"): break
        time.sleep(3)
    out(r, f"{rid} {r['status']} {r.get('error') or ''}\n  Retina: {r.get('styles')}\n  reading: {json.dumps(r.get('reading'))}")
elif o.cmd == "status": print(call("/api/meta")["styles"].keys())
else: sys.exit("unknown command")
