# Mechanical gate checks for the v4 video + studio task. Usage: gates.py NAME -> prints NAME_OK only if every assertion passed.
import json, os, subprocess, sys, urllib.request, urllib.error
H = os.path.expanduser("~"); ST = os.path.join(H, "mgd-video/studio"); KEY = open(os.path.join(ST, "run/studio_key")).read().strip()
def probe(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "json", p], capture_output=True, text=True)
    return {s["codec_type"]: float(s["duration"]) for s in json.loads(r.stdout)["streams"]}
def req(path, data=None, hdr=None):
    rq = urllib.request.Request("http://127.0.0.1:18797" + path, data=data, headers=hdr or {}, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(rq, timeout=20) as r: return r.status, r.read()
    except urllib.error.HTTPError as e: return e.code, e.read()
g = sys.argv[1]
if g == "V4":
    f = os.path.join(H, "Desktop/frankenstein_show4.mp4"); d = probe(f)
    assert os.path.getsize(f) < 25_000_000 and abs(d["video"] - d["audio"]) < 0.1 and d["video"] > 400, (os.path.getsize(f), d)
elif g == "SERVICE":
    assert req("/")[0] == 401 and req("/api/meta")[0] == 401
    s, b = req("/api/meta", hdr={"X-Key": KEY}); assert s == 200 and len(json.loads(b)["styles"]) == 4
elif g == "E2E":
    jd = os.path.join(ST, "jobs/20261216-002810-05d1"); m = json.load(open(jd + "/meta.json")); p = json.load(open(jd + "/plan.json"))
    assert m["status"] == "done" and m["result"]["sync_ok"], m
    assert p["beats"][3]["vo"] == "First, it plans. Out loud. With you."  # edit made in the UI before approval reached the build
    ev = [json.loads(l)["type"] for l in open(jd + "/events.jsonl")]
    assert ev.index("approved") < ev.index("frame") and ev.count("frame") > 50, (ev.count("frame"),)
    d = probe(jd + "/out.mp4"); assert abs(d["video"] - d["audio"]) < 0.15
elif g == "CONSENT":
    s, b = req("/api/jobs/20261216-003049-ab92/clone", data=b"x" * 100, hdr={"X-Key": KEY}); assert s == 400 and b"consent missing" in b, (s, b)
    s, b = req("/api/jobs/20261216-002810-05d1/approve", data=b"{}", hdr={"X-Key": KEY}); assert s == 409, s  # done job cannot be rebuilt
    p = json.load(open(os.path.join(ST, "jobs/20261216-003049-ab92/plan.json")))["voice"]; assert p["consent"] and p["consent_text"].startswith("I own")
elif g == "CLONE":
    jd = os.path.join(ST, "jobs/20261216-003049-ab92"); m = json.load(open(jd + "/meta.json"))
    assert m["status"] == "done" and m["result"]["sync_ok"], m.get("status")
    spec = json.load(open(jd + "/tts_job.json")); assert spec.get("ref", "").endswith("ref.wav")
elif g == "GUIDE":
    s = open(os.path.join(ST, "VIDEO_GUIDE.md")).read()
    for k in ["Voiceover", "Cut and pacing", "Aesthetics", "Sound", "Sync trap", "lexfix", "Chatterbox"]: assert k in s, k
elif g == "MM_UI":
    assert subprocess.run(["systemctl", "--user", "is-active", "omega-multimediastudio"], capture_output=True, text=True).stdout.strip() == "active"
    assert subprocess.run(["systemctl", "--user", "is-active", "omega-videostudio"], capture_output=True, text=True).stdout.strip() != "active"
    assert req("/")[0] == 401
    c, b = req("/", hdr={"X-Key": KEY}); assert c == 200 and b"Multimedia Studio" in b and b"m-photo" in b and b'id="drop"' in b and b'id="chat"' in b
    m = json.loads(req("/api/meta", hdr={"X-Key": KEY})[1]); assert len(m["photo_styles"]) >= 6 and "16:9" in m["aspects"] and m["styles"]
    c, b = req("/api/refs/youtube", json.dumps({"url": "https://example.com/x"}).encode(), {"X-Key": KEY}); assert c == 400, c
elif g == "MM_PHOTO":
    jd = os.path.join(ST, "jobs/20261216-200837-50bd"); m = json.load(open(jd + "/meta.json"))
    assert m["status"] == "done" and m["mode"] == "photo" and m["result"]["images"] == 2, m.get("status")
    for x in json.load(open(jd + "/images.json")): assert os.path.getsize(os.path.join(jd, x["file"])) > 50_000
    c, b = req("/api/jobs/20261216-200837-50bd/img/i01.jpg", hdr={"X-Key": KEY}); assert c == 200 and b[:2] == b"\xff\xd8"
elif g == "MM_REF":
    for rid, kind, nmin in (("r9dad6ade03", "image", 1), ("r08c4d47d71", "video", 4)):
        r = json.loads(req("/api/refs/" + rid, hdr={"X-Key": KEY})[1]); assert r["status"] == "ready" and r["kind"] == kind, (rid, r.get("status"))
        assert r["styles"] and r["colors"] and r["reading"]["look"] and r["reading"]["video_preset"], rid
        assert len(os.listdir(os.path.join(ST, "refs", rid, "kf"))) >= nmin if kind == "video" else os.path.exists(os.path.join(ST, "refs", rid, "thumb.jpg"))
    assert json.loads(req("/api/refs/r9dad6ade03", hdr={"X-Key": KEY})[1])["reading"]["by"] == "free pool"
elif g == "MM_CHAT":
    c = json.load(open(os.path.join(ST, "styles_custom.json")))["c-80s-polaroid-neon"]; assert c["prompt_suffix"] and c["look"]
    assert "c-80s-polaroid-neon" in json.loads(req("/api/meta", hdr={"X-Key": KEY})[1])["custom"]
elif g == "MM_REFPLAN":
    ok = []
    for jid in os.listdir(os.path.join(ST, "jobs")):
        try: m = json.load(open(os.path.join(ST, "jobs", jid, "meta.json")))
        except Exception: continue
        if m.get("refs") and m.get("style") == "auto" and m.get("status") in ("planned", "done"):
            ev = open(os.path.join(ST, "jobs", jid, "events.jsonl")).read()
            if "reference r" in ev and '"type": "plan"' in ev: ok.append((m.get("mode"), jid))
    assert {"photo", "video"} <= {x[0] for x in ok}, ok
elif g == "MM_YT":
    r = json.loads(req("/api/refs/r94fd99ac01", hdr={"X-Key": KEY})[1]); assert r["status"] == "ready" and r["kind"] == "youtube" and r["title"] == "Me at the zoo"
    assert r["reading"]["by"] == "free pool" and r["styles"] and len(os.listdir(os.path.join(ST, "refs/r94fd99ac01/kf"))) >= 4
    m = json.load(open(os.path.join(ST, "refs/r94fd99ac01/meta.json"))); assert len(m.get("transcript", "")) > 50
else: sys.exit("unknown gate")
print(g + "_OK")
