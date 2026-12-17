#!/usr/bin/env python3
"""Collectors that feed the GWT router with two senders that used to have a registered kind but no one posting: EPQ (mood) and Retina (percept).
Thin on purpose: read cheap local state, build ONE typed signal each, post it under the producer's own name; the router already drops unchanged values, rate-limits per
kind and redacts. Never raises. Spec: docs/GWT_ROUTER.md (Collectors). Tests: test_mgd_collectors.py."""
import re

TEXT = 160
_SECRET = re.compile(r"sk-[A-Za-z0-9_-]{8,}|nvapi-\S+|Bearer\s+\S+|(?i:api[_-]?key|token|password|secret)\s*[=:]\s*\S+")


def _one_line(text):
    return _SECRET.sub("[redacted]", " ".join(str(text or "").split()))[:TEXT]


def _epq(post, status):
    s = status()
    if not s or not s.get("ok"):
        return "skip: epq unavailable"
    mood = str(s.get("stimmung") or "").strip()
    if not mood:
        return "skip: no mood"
    first = (str(s.get("gefuehle") or "").splitlines() or [""])[0]
    post("epq", "epq.mood", "mood", _one_line("EPQ mood: %s. %s" % (mood, first)), 0.5, mood)
    return "posted"


def _retina(post, read):
    if getattr(read, "okulus_gated", False):            # Andreas' order 2026-12-09: raw Retina text never goes to the router; Okulus (pre-stage) hands on only its verdict as okulus.urteil
        return "skip: gated by Okulus (only its verdict travels)"
    seen = read()
    if not seen or not str(seen.get("text") or "").strip():
        return "skip: nothing seen"
    post("retina", "retina.percept", "screen", _one_line(seen["text"]), 0.5, seen.get("hash") or _one_line(seen["text"]))
    return "posted"


def collect(router, epq, retina):
    """epq() -> the guest's EPQ status dict; retina() -> {'text','hash'} or None (mgd_okulus.own_retina). Returns {'epq': ..., 'retina': ...}."""
    out = {}
    for name, fn, src in (("epq", _epq, epq), ("retina", _retina, retina)):
        try:
            out[name] = fn(router.post, src)
        except Exception as e:                          # noqa: BLE001
            out[name] = "error: %s" % type(e).__name__
    return out
