# /image: Machine God asks for a ChatGPT image in a preset size; result is a host file under outbox/youtube/<preset>/ (usable by file_upload and /short)
import base64, json, re, time, urllib.request
from pathlib import Path
BR = "http://127.0.0.1:8865"; OUT = Path.home() / "mgd" / "outbox" / "youtube"
def _j(path, body=None):
    r = urllib.request.Request(BR + path, json.dumps(body).encode() if body else None, {"Content-Type": "application/json", "X-MGD": "1"})
    return json.loads(urllib.request.urlopen(r, timeout=30).read())
def call(b):
    p, name = b.get("preset"), re.sub(r"[^A-Za-z0-9_-]", "", str(b.get("name") or "img"))[:40] or "img"
    if p not in ("banner", "avatar", "short"): return {"ok": False, "reason": "preset must be banner, avatar or short"}
    j = _j("/image/generate", {"prompt": str(b.get("prompt") or "")[:3900], "preset": p})
    if "job" not in j: return {"ok": False, "reason": str(j)[:200]}
    for _ in range(100):
        time.sleep(4); s = _j("/image/job?id=" + j["job"])
        if s.get("status") != "running": break
    if s.get("status") != "done": return {"ok": False, "reason": str(s.get("error") or s.get("status"))[:200]}
    f = OUT / p / ("%s-%d.png" % (name, int(time.time()))); f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(base64.b64decode(s["image_b64"]))
    return {"ok": True, "path": str(f), "bytes": f.stat().st_size}
