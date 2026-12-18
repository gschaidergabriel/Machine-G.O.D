# /asset: free-to-use element library for videos (CC0 / public domain only), via Openverse. Stored under ~/mgd/outbox/assets/<kind>/, license inventory in INVENTORY.json.
# call({"cmd":"search","kind":"audio|image","q":"..."}) | {"cmd":"get","kind":..,"id":<openverse id>} | {"cmd":"list","kind":..} | {"cmd":"pick","kind":..,"q":..} (random stored match)
import hashlib, json, random, re, urllib.parse, urllib.request
from pathlib import Path
ROOT = Path("/home/immortal369/mgd/outbox/assets"); INV = ROOT / "INVENTORY.json"
EP = {"audio": "audio", "image": "images"}
OK_LIC = {"cc0", "pdm"}
OK_HOSTS = ("freesound.org", "stocksnap.io", "wikimedia.org", "nasa.gov", "archive.org", "openverse.org", "kenney.nl", "opengameart.org", "pixabay.com", "pexels.com", "staticflickr.com", "jamendo.com", "wordpress.com")
def _get(u, t=40): return urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "mgd-assets/1"}), timeout=t).read()
def _inv(): return json.loads(INV.read_text()) if INV.exists() else []
def _host_ok(u): h = urllib.parse.urlparse(u).hostname or ""; return any(h == x or h.endswith("." + x) for x in OK_HOSTS)
def call(b):
    cmd, kind = b.get("cmd"), b.get("kind", "image")
    if kind not in ("audio", "image"): return {"ok": False, "reason": "kind audio|image"}
    if cmd == "list": return {"ok": True, "items": [i for i in _inv() if i["kind"] == kind]}
    if cmd == "pick":
        q = str(b.get("q", "")).lower(); m = [i for i in _inv() if i["kind"] == kind and (not q or q in (i["title"] + " " + i.get("q", "")).lower())] or [i for i in _inv() if i["kind"] == kind]
        return {"ok": True, "item": random.choice(m)} if m else {"ok": False, "reason": "library empty for this kind"}
    if cmd == "search":
        q = urllib.parse.quote(str(b.get("q", ""))[:80]); ex = "&aspect_ratio=tall" if kind == "image" else ""
        d = json.loads(_get("https://api.openverse.org/v1/%s/?q=%s&license=cc0,pdm&page_size=%d%s" % (EP[kind], q, min(int(b.get("n", 10)), 20), ex)))
        return {"ok": True, "results": [{"id": r["id"], "title": r["title"], "license": r["license"], "creator": r.get("creator"), "url": r["url"], "source": r.get("source"), "page": r.get("foreign_landing_url")} for r in d.get("results", []) if r["license"] in OK_LIC]}
    if cmd == "get":
        r = json.loads(_get("https://api.openverse.org/v1/%s/%s/" % (EP[kind], urllib.parse.quote(str(b.get("id", ""))))))
        if r["license"] not in OK_LIC: return {"ok": False, "reason": "license %s not allowed (cc0/pdm only)" % r["license"]}
        if not _host_ok(r["url"]): return {"ok": False, "reason": "host not on allowlist: %s" % urllib.parse.urlparse(r["url"]).hostname}
        raw = _get(r["url"], 90); ext = (re.search(r"\.(mp3|ogg|wav|png|jpg|jpeg)(\?|$)", r["url"].lower()) or [0, "jpg" if kind == "image" else "mp3"])[1]
        sha = hashlib.sha256(raw).hexdigest(); (ROOT / kind).mkdir(parents=True, exist_ok=True); f = ROOT / kind / (re.sub(r"[^a-z0-9]+", "-", r["title"].lower())[:40].strip("-") + "-" + sha[:8] + "." + ext); f.write_bytes(raw)
        inv = _inv(); item = {"kind": kind, "id": r["id"], "title": r["title"], "license": r["license"], "creator": r.get("creator"), "source_url": r.get("foreign_landing_url"), "url": r["url"], "path": str(f), "sha256": sha, "q": str(b.get("q", ""))}
        inv = [i for i in inv if i["sha256"] != sha] + [item]; INV.write_text(json.dumps(inv, indent=1)); return {"ok": True, "item": item}
    return {"ok": False, "reason": "cmd search|get|list|pick"}
