"""Guest side of the OMEGA-mouth fallback (stdlib only). The mouth is the default when there is no internet and the fallback when the pool fails.
Mode file ~/.machine-god/state/mouth.mode: auto (default) | on (always the mouth) | off (never). Small home actions ("turn the AC on") go to the host's /home first."""
import json, os, time, urllib.request

URL = os.environ.get("MG_MOUTH_URL", "http://10.0.2.100:8887").rstrip("/")
MODEF = os.environ.get("MG_MOUTH_MODE_FILE", os.path.join(os.path.expanduser("~"), ".machine-god", "state", "mouth.mode"))
_c = {"t": 0.0, "v": None}


def _post(path, text, timeout=30):
    rq = urllib.request.Request(URL + path, json.dumps({"text": text}).encode(), {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(rq, timeout=timeout))


def mode():
    try:
        m = open(MODEF).read().strip()
        return m if m in ("auto", "on", "off") else "auto"
    except OSError:
        return "auto"


def online():
    """True when the internet AND the omnipool answer (host-side check, cached 10 s). Unknown (proxy down) counts as online: the normal path decides."""
    if _c["v"] is not None and time.time() - _c["t"] < 10:
        return _c["v"]
    try:
        o = json.load(urllib.request.urlopen(URL + "/online", timeout=3)); v = bool(o.get("internet") and o.get("omnipool"))
    except Exception:
        v = True
    _c.update(t=time.time(), v=v); return v


def answer(text, force=False):
    """Returns the reply text or None (not our job: let the normal harness run)."""
    m = mode()
    if m == "off" and not force:
        return None
    try:
        h = _post("/home", text, 10)
        if h.get("handled"):
            return h["text"]
    except Exception:
        pass
    if not force and m != "on" and online():
        return None
    try:
        r = _post("/chat", text)
        t = (r.get("text") or "").strip()
        return ("[offline mouth] " + t) if t else None
    except Exception:
        return None
