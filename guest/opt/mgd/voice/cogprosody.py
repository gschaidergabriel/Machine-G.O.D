"""Cognition -> prosody for the hybrid voice: FranKenstein's E-PQ state (precision, risk, empathy, autonomy, vigilance, mood_buffer) steers how Piper speaks.
Piper stays the speech engine; this module only chooses rate, pause length, expressiveness, rhythm variation and breath spacing.
Read-only: it never writes the E-PQ file. Identity at BASE (the long-run level), bounded to a few percent..25 percent so the voice cannot go odd."""
import json
import os
import time

EPQ_PATH = os.environ.get("MGD_VOICE_EPQ", os.path.join(os.path.expanduser("~"), ".claude", "state", "gefuehl", "epq.json"))
KEYS = ("precision", "risk", "empathy", "autonomy", "vigilance")
BASE = {"precision": 0.70, "risk": 0.20, "empathy": 0.70, "autonomy": 0.70, "vigilance": 0.50, "mood": 0.0}   # long-run level: prosody offsets are relative to it
_cache = {"t": 0.0, "c": None}


def _clip(x, lo, hi):
    return max(lo, min(hi, x))


def read(path=None, max_age=5.0):
    """Current cognition dict (all in [-1, 1]); BASE when the file is missing or unreadable (so the voice falls back to neutral prosody)."""
    path = path or EPQ_PATH
    now = time.time()
    if _cache["c"] is not None and now - _cache["t"] < max_age and _cache.get("p") == path:
        return dict(_cache["c"])
    try:
        d = json.load(open(path))
        v = d["vectors"]
        c = {k: _clip(float(v[k + "_val"]), -1.0, 1.0) for k in KEYS}
        c["mood"] = _clip(float(d.get("mood_buffer", 0.0)), -1.0, 1.0)
    except Exception:
        c = dict(BASE)
    _cache.update(t=now, c=c, p=path)
    return dict(c)


def prosody(c):
    """Cognition dict -> speaking parameters. Pure and deterministic; c == BASE gives the neutral values (all multipliers 1.0)."""
    d = {k: float(c.get(k, BASE[k])) - BASE[k] for k in BASE}
    a = _clip(0.5 * d["vigilance"] + 0.5 * d["risk"], -1.0, 1.0)   # arousal: alert and risky = tenser
    v = _clip(0.7 * d["mood"] + 0.3 * d["empathy"], -1.0, 1.0)     # valence: warm and happy = open
    return {
        "rate": round(_clip(1.0 - 0.10 * a - 0.05 * v, 0.88, 1.12), 4),            # <1 faster (Piper length_scale multiplier)
        "pause_scale": round(_clip(1.0 + 0.25 * d["precision"] - 0.20 * a, 0.7, 1.3), 4),   # precise = more deliberate pauses
        "noise_scale": round(_clip(1.0 + 0.25 * d["empathy"] + 0.20 * a, 0.8, 1.25), 4),    # timbre variation = expressiveness
        "noise_w": round(_clip(1.0 + 0.25 * a - 0.15 * d["precision"], 0.8, 1.25), 4),      # rhythm variation
        "breath_after": round(_clip(1.0 - 0.20 * a, 0.8, 1.2), 4),                           # tenser = breathes sooner
        "arousal": round(a, 4),
        "valence": round(v, 4),
    }
