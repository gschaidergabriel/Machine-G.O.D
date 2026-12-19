#!/usr/bin/env python3
"""MGD guest side of the AI image studio (stdlib only). Routes /api/image/* + /api/upload, called from mgd-gui.py.

The guest has no DNS and never gets the studio key: every ChatGPT job goes through the host bridge
(http://10.0.2.100:8865, header X-MGD: 1) which runs `bild` / `chatgpt-task` and audits it.
Results are stored with mgd_media.add() so they appear in the console media drawer.
No retries here, one job at a time (the bridge refuses a second one): every job is a real ChatGPT message.
"""
import base64
import json
import os
import re
import statistics
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import mgd_media

BRIDGE = os.environ.get("MGD_BRIDGE", "http://10.0.2.100:8865")
HOME = os.path.expanduser("~")
STUDIO_DIR = os.path.join(HOME, ".mgd", "studio")
UPLOAD_DIR = os.path.join(HOME, ".mgd", "uploads")
MAX_UPLOAD = 50 * 1024 * 1024
MAX_BODY = 30 * 1024 * 1024
DEFAULT_ETA = {"generate": 70, "edit": 80, "research": 60, "resize": 6, "video": 45}
_LOCK = threading.Lock()
_DONE = {}          # job id -> final result (so a repeated poll never stores twice)
_META = {}          # job id -> dict(kind, project, parent, instruction, t0, eta)


def _j(code, obj):
    return code, {"Content-Type": "application/json", "Cache-Control": "no-store"}, json.dumps(obj).encode()


def bridge(method, path, body=None, timeout=20):
    """-> (http_code, dict). A dead bridge becomes a readable error, never an exception."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BRIDGE + path, data, {"Content-Type": "application/json", "X-MGD": "1"}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {"error": "bridge answered HTTP %d" % e.code}
    except (urllib.error.URLError, OSError, ValueError) as e:
        return 502, {"error": "The host bridge is not reachable (%s). Is mgd-bridge running?" % str(e)[:80]}


# ---- durations -> countdown -------------------------------------------------------------------------
def _dur_file():
    return os.path.join(STUDIO_DIR, "durations.json")


def _durations():
    try:
        with open(_dur_file()) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def eta(kind):
    xs = _durations().get(kind) or []
    return round(statistics.median(xs[-10:])) if len(xs) >= 2 else DEFAULT_ETA.get(kind, 70)


def _record_duration(kind, secs):
    try:
        os.makedirs(STUDIO_DIR, exist_ok=True)
        d = _durations()
        d[kind] = (d.get(kind, []) + [round(float(secs), 1)])[-20:]
        with open(_dur_file(), "w") as f:
            json.dump(d, f)
    except (OSError, TypeError, ValueError):
        pass


# ---- projects / versions ----------------------------------------------------------------------------
def _pid(s):
    s = re.sub(r"[^A-Za-z0-9_-]", "", str(s or ""))[:40]
    return s or None


def _proj_file(pid):
    return os.path.join(STUDIO_DIR, "p-%s.json" % pid)


def project(pid):
    pid = _pid(pid)
    if not pid:
        return None
    try:
        with open(_proj_file(pid)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"id": pid, "versions": []}


def _add_version(pid, v):
    pid = _pid(pid)
    if not pid:
        return
    with _LOCK:
        p = project(pid)
        p["versions"].append(v)
        try:
            os.makedirs(STUDIO_DIR, exist_ok=True)
            with open(_proj_file(pid), "w") as f:
                json.dump(p, f)
        except OSError:
            pass


# ---- jobs -------------------------------------------------------------------------------------------
def _media_bytes(mid):
    if not re.fullmatch(r"[A-Za-z0-9_-]{4,64}", str(mid or "")) or not mgd_media.get_media(mid):
        return None
    try:
        with open(os.path.join(mgd_media.INBOX_DIR, mid), "rb") as f:
            return f.read()
    except OSError:
        return None


def start(kind, body):
    """Start ONE ChatGPT job through the bridge. Never retries. -> (code, dict)"""
    if kind not in ("generate", "edit", "research", "resize", "video"):
        return 404, {"error": "unknown job kind"}
    fwd = {}
    size = body.get("size") if isinstance(body.get("size"), dict) else None
    text = str(body.get("prompt") or body.get("q") or body.get("instruction") or "").strip()
    if kind == "video":
        frames = [_media_bytes(m) for m in (body.get("frames") or [])[:12]] if isinstance(body.get("frames"), list) else []
        if not frames or None in frames:
            return 400, {"error": "a video needs 1 to 12 frames from the media drawer"}
        fwd = {"frames_b64": [base64.b64encode(f).decode() for f in frames], "size": size, "fps": body.get("fps"), "secs": body.get("secs"),
               "motion": body.get("motion")}
        text = str(body.get("title") or "video")[:80]
    elif kind in ("edit", "resize"):
        img = _media_bytes(body.get("parent"))
        if img is None and body.get("image_b64"):
            try:
                img = base64.b64decode(body["image_b64"], validate=True)
            except ValueError:
                img = None
        if not img:
            return 400, {"error": "%s needs the image (parent media id or image_b64)" % kind}
        fwd = {"image_b64": base64.b64encode(img).decode(), "instruction": text, "general": str(body.get("general") or "")[:800],
               "regions": body.get("regions") if isinstance(body.get("regions"), list) else [], "size": size}
        if kind == "resize":
            text = "resize"
    elif kind == "generate":
        fwd = {"prompt": text, "size": size}
    else:
        fwd = {"q": text}
    code, r = bridge("POST", "/research" if kind == "research" else "/image/" + kind, fwd, timeout=120)
    if code != 200:
        return code, {"error": r.get("error") or "bridge error", "code": r.get("code")}
    jid = r["job"]
    _META[jid] = {"kind": kind, "project": _pid(body.get("project")), "parent": body.get("parent"), "instruction": text[:400],
                  "t0": time.time(), "eta": eta(kind)}
    return 200, {"job": jid, "eta": _META[jid]["eta"], "kind": kind}


_POLL = threading.Lock()


def poll(jid):
    """Serialized, so two overlapping polls of a finished job can never store the result twice."""
    with _POLL:
        return _poll(jid)


def _poll(jid):
    """Ask the bridge; on completion store the result ONCE (media inbox + project version). -> (code, dict)"""
    if not re.fullmatch(r"j[0-9a-f]{6,24}", jid or ""):
        return 400, {"error": "bad job id"}
    with _LOCK:
        if jid in _DONE:
            return 200, _DONE[jid]
    code, r = bridge("GET", "/image/job?id=" + jid)
    if code != 200:
        return code, {"status": "error", "error": r.get("error") or "bridge error"}
    meta = _META.get(jid, {})
    out = {"id": jid, "status": r["status"], "elapsed": r.get("elapsed"), "eta": meta.get("eta"), "kind": r.get("kind")}
    if r["status"] == "running":
        return 200, out
    if r["status"] == "error":
        out["error"] = r.get("error")
    else:
        kind = r.get("kind")
        _record_duration(kind, r.get("secs") or r.get("elapsed") or 0)
        try:
            if kind == "research":
                out["text"] = r.get("text", "")
                e = mgd_media.add((out["text"] + "\n").encode(), "research-%s.md" % jid, "Research: " + meta.get("instruction", "")[:60])
                out["media"] = e["id"]
            else:
                e = mgd_media.add(base64.b64decode(r["image_b64"]), ("video-%s.mp4" if kind == "video" else "image-%s.png") % jid if kind in ("video", "resize") else r.get("name") or "image-%s.png" % jid,
                                  (meta.get("instruction") or "image")[:80])
                out.update(media=e["id"], mime=e["mime"], size=r.get("size"), upscaled=r.get("upscaled"))
                if kind != "video":
                    _add_version(meta.get("project"), {"id": e["id"], "kind": kind, "instruction": meta.get("instruction"),
                                                       "parent": meta.get("parent"), "ts": time.time(), "size": r.get("size")})
        except (ValueError, KeyError, OSError) as ex:
            out.update(status="error", error="could not store the result: %s" % str(ex)[:120])
    with _LOCK:
        _DONE[jid] = out
    return 200, out


# ---- uploads (drag & drop into the console, file picker in the studio) -----------------------------
def save_upload(name, data):
    """Keep ANY file in ~/.mgd/uploads (so the model can read it by path); images also go to the media drawer."""
    if not data:
        return 400, {"error": "empty file"}
    if len(data) > MAX_UPLOAD:
        return 413, {"error": "file over 50 MB"}
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.basename(name or "file"))[:100].lstrip(".") or "file"
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    stem, ext = os.path.splitext(safe)
    dest = os.path.join(UPLOAD_DIR, safe)
    n = 1
    while os.path.exists(dest):
        dest = os.path.join(UPLOAD_DIR, "%s-%d%s" % (stem, n, ext))
        n += 1
    with open(dest, "wb") as f:
        f.write(data)
    os.chmod(dest, 0o644)
    out = {"path": dest, "name": os.path.basename(dest), "bytes": len(data)}
    try:
        e = mgd_media.add(data, os.path.basename(dest), os.path.basename(dest))
        out.update(media=e["id"], mime=e["mime"])
    except (ValueError, OSError):
        pass    # not a media type: the path alone is enough
    return 200, out


def logins(method, p, qs, read_body):
    """Owner moves his Chrome cookies into MGD's Chrome; the work and the human YES dialog live on the host."""
    if method == "GET" and p == "/api/logins/profiles":
        return _j(*bridge("GET", "/cookies/profiles", timeout=10))
    if method == "GET" and p == "/api/logins/sites":
        return _j(*bridge("GET", "/cookies/sites?profile=" + urllib.parse.quote(qs.get("profile", [""])[0]), timeout=30))
    if method == "POST" and p == "/api/logins/transfer":      # waits for the human on the host desktop (up to 120 s)
        try:
            body = json.loads(read_body(100000) or b"{}")
        except ValueError:
            return _j(400, {"error": "bad json"})
        return _j(*bridge("POST", "/cookies/transfer", body if isinstance(body, dict) else {}, timeout=150))
    if method == "POST" and p == "/api/logins/setup":
        return _j(*bridge("POST", "/cookies/setup", {}, timeout=90))
    return _j(404, {"error": "not found"})


# ---- HTTP -------------------------------------------------------------------------------------------
def handle(method, path, headers, read_body):
    """-> (status, headers, body). read_body(limit) returns the raw request body."""
    u = urllib.parse.urlparse(path)
    p = u.path
    qs = urllib.parse.parse_qs(u.query)
    if p.startswith("/api/logins/"):
        return logins(method, p, qs, read_body)
    if method == "GET" and p == "/api/image/status":
        code, r = bridge("GET", "/image/status", timeout=6)
        return _j(200, {"bridge": code == 200, "studio": bool(r.get("studio")), "research": bool(r.get("research")), "busy": r.get("busy"),
                        "media": bool(r.get("media")),
                        "eta": {k: eta(k) for k in DEFAULT_ETA}, "error": r.get("error") if code != 200 else None})
    if method == "GET" and p.startswith("/api/image/job/"):
        return _j(*poll(p.rsplit("/", 1)[1]))
    if method == "GET" and p.startswith("/api/image/project/"):
        pr = project(p.rsplit("/", 1)[1])
        return _j(200 if pr else 400, pr or {"error": "bad project id"})
    if method == "POST" and p == "/api/upload":
        return _j(*save_upload(qs.get("name", ["file"])[0], read_body(MAX_UPLOAD + 1)))
    if method == "POST" and p in ("/api/image/generate", "/api/image/edit", "/api/research", "/api/image/resize", "/api/image/video"):
        try:
            body = json.loads(read_body(MAX_BODY) or b"{}")
        except ValueError:
            return _j(400, {"error": "bad json"})
        if not isinstance(body, dict):
            return _j(400, {"error": "a JSON object is required"})
        return _j(*start("research" if p == "/api/research" else p.rsplit("/", 1)[1], body))
    return _j(404, {"error": "not found"})
