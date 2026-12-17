#!/usr/bin/env python3
"""MGD host side of the AI image studio (runs on the HOST inside the mgd_browser bridge, stdlib only).

The guest never sees the studio key or the ChatGPT account: it asks the bridge, the bridge runs the host CLIs.
  generate / edit -> `bild` (ChatGPT image studio, host service omega-bildstudio)
  research        -> `chatgpt-task run research` (ChatGPT quota, read-only)
Rules (every call is a real message in the user's ChatGPT account):
  * ONE job at a time, a second request is refused with "busy" (no queue, no retry, no batching)
  * nothing is retried here; errors are returned as text for the user to read
  * every job is audited (kind, sizes, sha8 of the prompt, outcome); never the prompt text beyond 80 chars, never keys
"""
import base64
import hashlib
import json
import mgd_mediahost
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time

MAX_IMAGE = 20 * 1024 * 1024
JOB_TIMEOUT = {"generate": 300, "edit": 300, "research": 300}
_LOCK = threading.Lock()
_JOBS = {}          # id -> dict(status running|done|error, ...)
_ACTIVE = [None]    # id of the running job


def _bild_cmd():
    """argv prefix for the studio CLI, or None when the studio is not installed on this host."""
    env = os.environ.get("MGD_IMAGE_BILD")
    if env:
        return env.split()
    p = shutil.which("bild")
    if p:
        return [p]
    cand = os.path.join(os.path.expanduser("~"), "omega-browser", "studio", "bild.py")
    return ["python3", cand] if os.path.isfile(cand) else None


def _task_cmd():
    env = os.environ.get("MGD_IMAGE_TASK")
    if env:
        return env.split()
    p = shutil.which("chatgpt-task")
    return [p] if p else None


def status():
    return {"studio": bool(_bild_cmd()), "research": bool(_task_cmd()), "media": bool(mgd_mediahost.ffmpeg()), "busy": _ACTIVE[0]}


def _sha8(s):
    return hashlib.sha256(s.encode("utf-8", "replace")).hexdigest()[:8]


def _pct(v):
    try:
        return max(0.0, min(100.0, float(v)))
    except (TypeError, ValueError):
        return None


def regions_args(regions, instruction):
    """['--region', 'x%,y%,w%,h%:desc', ...] (max 6, clamped); [] when none are usable."""
    out = []
    for r in (regions or [])[:6]:
        x, y, w, h = (_pct(r.get(k)) for k in ("x", "y", "w", "h")) if isinstance(r, dict) else (None,) * 4
        if None in (x, y, w, h) or w < 0.5 or h < 0.5:
            continue
        w = min(w, 100 - x)
        h = min(h, 100 - y)
        desc = str(r.get("text") or instruction)[:400]
        out += ["--region", "%.1f%%,%.1f%%,%.1f%%,%.1f%%:%s" % (x, y, w, h, desc)]
    return out


def explain_exit(rc, kind, out, err):
    """Honest, human error text. Never hides the tool's own words."""
    tail = (out or err or "").strip()[-600:]
    if rc == 127:
        return "The ChatGPT image studio (`bild`, service omega-bildstudio) is not installed on this host."
    if rc == 2:
        return "ChatGPT did not return an image (it asked a question or answered with text). ChatGPT says: " + tail
    if rc == 3:
        return "Timed out waiting for ChatGPT. The job may still finish inside the studio; check it there before asking again. " + tail
    if rc == 4:
        return "The ChatGPT delegation is switched off or its daily cap is reached (%s)." % (tail or kind)
    if rc == 5:
        return "Refused by the privacy filter: " + tail
    low = tail.lower()
    if "login" in low or "log in" in low or "sign in" in low or "not logged" in low:
        return "ChatGPT is not logged in. Log in yourself in the GUI Browser tab, then try again. " + tail
    if "limit" in low or "quota" in low or "rate" in low:
        return "ChatGPT reports a limit: " + tail
    return "%s failed (exit %s). %s" % (kind, rc, tail)


def _last_path(text):
    for line in reversed((text or "").strip().splitlines()):
        line = line.strip().strip("'\"")
        if line.startswith("/") and os.path.isfile(line):
            return line
    return None


def _parse_path(out):
    """bild --json prints an object (or list) with a path; fall back to the last absolute file path in stdout."""
    try:
        d = json.loads(out)
        if isinstance(d, list) and d:
            d = d[0]
        if isinstance(d, dict):
            for k in ("path", "file", "output"):
                if isinstance(d.get(k), str) and os.path.isfile(d[k]):
                    return d[k]
            if isinstance(d.get("paths"), list):
                for p in d["paths"]:
                    if isinstance(p, str) and os.path.isfile(p):
                        return p
    except ValueError:
        pass
    return _last_path(out)


def _run(argv, timeout):
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        return 3, (e.stdout or "") if isinstance(e.stdout, str) else "", "timeout after %ss" % timeout
    except OSError as e:
        return 127, "", str(e)


def _audit(fn, **kw):
    if fn:
        try:
            fn(**kw)
        except Exception:
            pass


def do_generate(prompt, bild):
    rc, out, err = _run(bild + ["generate", prompt, "--json"], JOB_TIMEOUT["generate"])
    if rc:
        return None, explain_exit(rc, "generate", out, err)
    p = _parse_path(out)
    if not p:
        return None, "The studio finished but returned no image file. " + (out or err).strip()[-400:]
    return p, None


def do_edit(image_bytes, regions, instruction, general, bild):
    td = tempfile.mkdtemp(prefix="mgd-img-")
    try:
        src = os.path.join(td, "source.png")
        with open(src, "wb") as f:
            f.write(image_bytes)
        rc, out, err = _run(bild + ["upload", src, "--json"], 120)
        if rc:
            return None, explain_exit(rc, "upload", out, err)
        name = None
        try:
            d = json.loads(out)
            name = d.get("name") if isinstance(d, dict) else None
        except ValueError:
            pass
        name = name or (out.strip().splitlines() or [""])[-1].strip()
        if not name:
            return None, "The studio did not accept the image (no name returned)."
        argv = bild + ["edit", name] + regions_args(regions, instruction)
        if general or not regions_args(regions, instruction):
            argv += ["--general", (general or instruction)[:800]]
        argv += ["--json"]
        rc, out, err = _run(argv, JOB_TIMEOUT["edit"])
        if rc:
            return None, explain_exit(rc, "edit", out, err)
        p = _parse_path(out)
        if not p:
            return None, "The studio finished but returned no image file. " + (out or err).strip()[-400:]
        return p, None
    finally:
        shutil.rmtree(td, ignore_errors=True)


def do_research(question, task):
    rc, out, err = _run(task + ["run", "research", question, "--wait", "280"], JOB_TIMEOUT["research"])
    if rc:
        return None, explain_exit(rc, "research", out, err)
    text = (out or "").strip()
    return (text or None), (None if text else "ChatGPT returned no text.")


def do_local(kind, mplan, image):
    """resize / video: ffmpeg on the host, no ChatGPT message. -> (path, error)"""
    td = tempfile.mkdtemp(prefix="mgd-media-")
    if kind == "video":
        return mgd_mediahost.build_video(mplan, td)
    src = os.path.join(td, "in.img")
    with open(src, "wb") as f:
        f.write(image)
    path, err, up = mgd_mediahost.finish_image(src, mplan, td)
    _LOCAL_META["up"] = up
    return path, err


_LOCAL_META = {}


def start(kind, body, audit=None, runner=None):
    """Validate and start one background job. Returns (http_code, dict)."""
    if kind not in ("generate", "edit", "research", "resize", "video"):
        return 404, {"error": "unknown kind"}
    prompt = str(body.get("prompt") or body.get("q") or body.get("instruction") or "").strip()
    if kind == "edit":
        prompt = str(body.get("instruction") or body.get("general") or "").strip()
    local = kind in ("resize", "video")      # ffmpeg only: no ChatGPT message
    if local:
        prompt = kind
    mplan, perr = mgd_mediahost.plan(kind, body)
    if perr:
        return 400, {"error": perr}
    if not prompt:
        return 400, {"error": "empty prompt"}
    if len(prompt) > 4000:
        return 400, {"error": "prompt too long (4000 chars max)"}
    image = None
    if kind in ("edit", "resize"):
        try:
            image = base64.b64decode(body.get("image_b64") or "", validate=True)
        except (ValueError, TypeError):
            return 400, {"error": "image_b64 is not valid base64"}
        if not image or len(image) > MAX_IMAGE:
            return 400, {"error": "image missing or over 20 MB"}
        if not (image.startswith(b"\x89PNG") or image.startswith(b"\xff\xd8\xff")):
            return 400, {"error": "image must be PNG or JPEG"}
    if kind == "resize" and not mplan:
        return 400, {"error": "resize needs a size"}
    tool = _task_cmd() if kind == "research" else _bild_cmd()
    if local and not mgd_mediahost.ffmpeg():
        return 503, {"error": "ffmpeg is not installed on this host.", "code": "not_installed"}
    if tool is None and runner is None and not local:
        msg = explain_exit(127, kind, "", "") if kind != "research" else "chatgpt-task is not installed on this host."
        _audit(audit, kind="image-" + kind, outcome="not-installed", sha8=_sha8(prompt))
        return 503, {"error": msg, "code": "not_installed"}
    with _LOCK:
        if _ACTIVE[0]:
            return 429, {"error": "Another ChatGPT job is still running. Wait for it; nothing was sent.", "code": "busy", "job": _ACTIVE[0]}
        jid = "j%d%s" % (int(time.time()), _sha8(prompt + str(time.time_ns()))[:4])
        _ACTIVE[0] = jid
        _JOBS[jid] = {"id": jid, "kind": kind, "status": "running", "t0": time.time()}
        for old in sorted(_JOBS, key=lambda k: _JOBS[k]["t0"])[:-20]:
            _JOBS.pop(old, None)
    _audit(audit, kind="image-" + kind, outcome="start", job=jid, sha8=_sha8(prompt), chars=len(prompt), bytes=len(image or b""),
           prompt=prompt[:80])

    def work():
        try:
            if runner:
                res, err = runner(kind, body, image)
            elif local:
                res, err = do_local(kind, mplan, image)
            elif kind == "generate":
                res, err = do_generate(prompt, tool)
            elif kind == "edit":
                res, err = do_edit(image, body.get("regions"), prompt, body.get("general"), tool)
            else:
                res, err = do_research(prompt, tool)
            job = _JOBS[jid]
            job["secs"] = round(time.time() - job["t0"], 1)
            if err:
                job.update(status="error", error=err)
            elif kind == "research":
                job.update(status="done", text=res)
            elif mplan and not local:
                sized, serr, up = mgd_mediahost.finish_image(res, mplan, tempfile.mkdtemp(prefix="mgd-size-"))
                job.update(status="error", error=serr) if serr else job.update(status="done", path=sized, size="%dx%d" % (mplan["w"], mplan["h"]), upscaled=up)
            else:
                job.update(status="done", path=res, size=("%dx%d" % (mplan["w"], mplan["h"]) if mplan else None))
            _audit(audit, kind="image-" + kind, outcome=job["status"], job=jid, secs=job["secs"], err=(err or "")[:160])
        except Exception as e:   # a crashed worker must still free the slot
            _JOBS[jid].update(status="error", error="internal error: %s" % str(e)[:160])
        finally:
            with _LOCK:
                _ACTIVE[0] = None

    threading.Thread(target=work, daemon=True).start()
    return 200, {"job": jid}


def job(jid):
    """(http_code, dict). Image results are returned base64 so the guest can store them; the host path is not exposed."""
    j = _JOBS.get(jid)
    if not j:
        return 404, {"error": "unknown job"}
    out = {"id": jid, "kind": j["kind"], "status": j["status"], "elapsed": round(time.time() - j["t0"], 1)}
    if j["status"] == "error":
        out["error"] = j.get("error")
    elif j["status"] == "done":
        out["secs"] = j.get("secs")
        if j["kind"] == "research":
            out["text"] = j.get("text", "")
        else:
            p = j.get("path")
            try:
                cap = mgd_mediahost.MAX_OUT if j["kind"] == "video" else MAX_IMAGE
                with open(p, "rb") as f:
                    data = f.read(cap + 1)
                if len(data) > cap:
                    raise OSError("over %d MB" % (cap // 1048576))
                out["image_b64"] = base64.b64encode(data).decode()
                out["size"], out["upscaled"] = j.get("size"), bool(j.get("upscaled") or (j["kind"] == "resize" and _LOCAL_META.get("up")))
                out["mime"] = "video/mp4" if j["kind"] == "video" else "image/png"
                out["name"] = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.basename(p))[:80]
            except OSError as e:
                out["status"], out["error"] = "error", "result file unreadable: %s" % e
    return 200, out
