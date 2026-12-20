"""Real renders through the studio API, each checked mechanically. usage: e2e_matrix.py [rounds]  (loops until time budget ENV E2E_MIN minutes)"""
import json, os, re, subprocess, sys, time, urllib.request
ST = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); K = open(ST + "/run/studio_key").read().strip()
def rq(path, data=None):
    r = urllib.request.Request("http://127.0.0.1:18797" + path, data=None if data is None else json.dumps(data).encode(), headers={"X-Key": K}, method="POST" if data is not None else "GET")
    return json.loads(urllib.request.urlopen(r, timeout=60).read())
def meta(j): return json.load(open(f"{ST}/jobs/{j}/meta.json"))
def wait(j, ok, to):
    t = time.time()
    while time.time() - t < to:
        s = meta(j).get("status")
        if s in ok or s == "failed": return s
        time.sleep(4)
    return "timeout"
def lufs(p):
    r = subprocess.run(["ffmpeg", "-i", p, "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True).stderr
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", r)[-1])
def probe(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "json", p], capture_output=True, text=True)
    return {s["codec_type"]: float(s["duration"]) for s in json.loads(r.stdout)["streams"]}
CASES = [("interdimensional", 30, "The history of the lighthouse and why sailors trusted it."), ("cinematic" if False else "explainer", 45, "How a bill becomes a law, in plain words."),
         ("interdimensional", 20, "A cat discovers the door to another universe."), ("explainer", 300, "The secret life of the deep ocean floor.")]
budget = float(os.environ.get("E2E_MIN", "60")) * 60; t0 = time.time(); bad = 0; n = 0
meta0 = rq("/api/meta"); styles = list(meta0["styles"])
while time.time() - t0 < budget:
    for i, (st, sec, pr) in enumerate(CASES):
        st = styles[(n + i) % len(styles)] if sec < 100 else st
        if time.time() - t0 > budget: break
        n += 1; tag = f"[{n} {st} {sec}s]"
        try:
            j = rq("/api/jobs", {"prompt": pr, "style": st, "seconds": sec})["id"]
            s = wait(j, ("planned",), 600)
            if s != "planned": print(tag, "PLAN_FAIL", s, meta(j).get("error"), flush=True); bad += 1; continue
            pl = json.load(open(f"{ST}/jobs/{j}/plan.json")); amb = {b.get("ambience") for b in pl["beats"]} - {"none", None}
            rq(f"/api/jobs/{j}/approve", {}); s = wait(j, ("done",), 1800)
            if s != "done": print(tag, "BUILD_FAIL", s, meta(j).get("error"), flush=True); bad += 1; continue
            o = f"{ST}/jobs/{j}/out.mp4"; d = probe(o); L = lufs(o)
            errs = []
            if abs(d["video"] - d["audio"]) > 0.15: errs.append(f"sync {d}")
            if not -19 < L < -12: errs.append(f"lufs {L}")
            if abs(d["video"] - sec) > sec * 0.35 + 6: errs.append(f"len {d['video']:.0f} vs {sec}")
            if not amb: errs.append("planner chose no ambience")
            if len(pl["beats"]) < 3: errs.append("few beats")
            print(tag, "OK" if not errs else "BAD " + "; ".join(errs), f"{d['video']:.0f}s {L:.1f}LUFS amb={sorted(amb)} src={pl['source'][:40]}", flush=True); bad += bool(errs)
        except Exception as e:
            print(tag, "EXC", repr(e)[:200], flush=True); bad += 1
print("MATRIX_DONE runs=%d bad=%d" % (n, bad))
