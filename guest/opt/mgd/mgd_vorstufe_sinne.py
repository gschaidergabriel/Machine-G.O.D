#!/usr/bin/env python3
"""mgd_vorstufe_sinne: the senses of the thinking pre-stage (port of the host's vorraum/vorstufe_sinne.py; Immortal 2026-11-26 "GRID and EntityOS directly integrated").
  - hyperposition(cands): the EntityOS world readout over the retrieval candidates: subjects on which several candidates hold DIFFERENT values, so contested readings are visible before
    anything is chosen. Mechanical (no model), same rule as EntityOS' HyperpositionProjector fallback (specific words of >= 8 letters shared by 2..3 entries with different values),
    same noise filter. The projector never chooses truth and never grants effect authority.
  - default_organs(): what the host got from the Titan organ compile and the state line, here from the guest's own organs: Okulus organ states, the router's latest signals
    (immune, omnipool, EPQ, cdaemon, Okulus, ...) and the GWT mode, read from the local GUI server (two short GETs). Only inside the guest (/opt/mgd/mgd-gui.py exists); elsewhere ('', '').
The GRID cell competition of the host (ten cells over the task) does not exist in the guest: its place is the router (SIGNALE) and these organ states. Stdlib only, never raises, no network beyond 127.0.0.1."""
import json, os, re, urllib.request

MAX_HYPER, MIN_WORD, MAX_ENTRIES = 3, 8, 3
_UMLAUT = (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"))
_ALLERWELT = frozenset(("dass", "diese", "dieser", "dieses", "einem", "einen", "einer", "eines", "haben", "heisst", "immer", "nicht", "oder", "seine", "sich", "sind", "ueber", "unter",
                        "wenn", "werden", "wird", "wurde", "seinem", "ihrem"))
GENERIC = {"delivered", "finished", "complete", "completed", "running", "returned", "response", "content", "message", "assistant", "session", "because", "changed", "between", "without",
           "through", "results", "function", "anything", "everything", "aktiviert", "deaktiviert", "eingefroren", "gestartet", "gestoppt", "erledigt", "bestanden", "gesendet", "geprueft",
           "enabled", "disabled", "frozen", "started", "stopped", "passed", "failed", "merged", "pushed", "active", "inactive"}
HOSTS = {"localhost", "laptop", "minipc"} | {h.strip().lower() for h in os.environ.get("MGD_HOSTNAMES", "").split(",") if h.strip()}   # your own machine names: MGD_HOSTNAMES=a,b


def _noise(w):
    """ids, hashes, timestamps, status words, machine names and German participles are no subject"""
    return (w in GENERIC or w in HOSTS or bool(re.fullmatch(r"[0-9a-f-]{8,}", w)) or sum(ch.isdigit() for ch in w) > len(w) / 2
            or bool(re.fullmatch(r"(?:de)?[a-z]+iert|ge[a-z]+(?:t|en)", w)))


def _words(text):
    t = str(text or "").lower()
    for a, b in _UMLAUT:
        t = t.replace(a, b)
    return {w for w in re.findall(r"[a-z0-9_-]{%d,}" % MIN_WORD, t) if w not in _ALLERWELT and not _noise(w)}


def hyperposition(cands):
    """[{'id','text'}] -> [{'subject','readings':[ids],'uncertainty'}] (at most MAX_HYPER, deterministic)"""
    try:
        seen = {}
        for c in cands:
            for w in sorted(_words(c.get("text"))):
                seen.setdefault(w, []).append(c)
        out, used = [], set()
        for w in sorted(seen):
            es = seen[w]
            ids = tuple(sorted(c["id"] for c in es))
            if not (2 <= len(es) <= MAX_ENTRIES) or len({c.get("text") for c in es}) < 2 or ids in used:
                continue
            used.add(ids)
            out.append({"subject": w, "readings": list(ids), "uncertainty": round(min(1.0, (len(ids) - 1) / max(1, len(ids))), 2)})
        out.sort(key=lambda h: (-len(h["readings"]), h["subject"]))
        return out[:MAX_HYPER]
    except Exception:                                   # noqa: BLE001
        return []


def entityos(task, cands, needle=None):
    return {"hyperposition": hyperposition(cands), "effect_gate": bool((needle or {}).get("effect"))}


def render(e):
    lines = []
    for h in (e or {}).get("hyperposition") or []:
        lines.append("contested '%s': %d different readings %s (uncertainty %s), none is chosen" % (h["subject"], len(h["readings"]), ",".join(h["readings"]), h["uncertainty"]))
    if (e or {}).get("effect_gate"):
        lines.append("effect gate: this task likely changes something; an effect needs evidence afterwards")
    return "; ".join(lines)


# ---- the guest's own organs ------------------------------------------------------------------
def _get(base, path, timeout):
    with urllib.request.urlopen(base + path, timeout=timeout) as r:
        return json.loads(r.read().decode())


def default_organs(base=None, timeout=2.0, guest=None):
    """-> (organs, state) as short texts for the Vorstufe's ORGANS/STATE; ('', '') outside the guest or when the GUI does not answer"""
    guest = os.path.exists("/opt/mgd/mgd-gui.py") if guest is None else guest
    if not guest:
        return "", ""
    base = base or os.environ.get("MGD_GUI_URL", "http://127.0.0.1:8851")
    organs, state = [], []
    try:
        ok = _get(base, "/api/gwt/okulus", timeout)
        organs.append("okulus: " + ", ".join("%s=%s" % (k, v.get("status")) for k, v in sorted((ok.get("organs") or {}).items()) if v.get("status") not in (None, "neu"))[:240])
        e = ok.get("entlastung") or {}
        state.append("okulus gate=%s seen=%s thought=%s habituated=%s" % ("on" if ok.get("gate_on") else "off", e.get("gesehen"), e.get("gedacht"), e.get("gewoehnt")))
    except Exception:                                   # noqa: BLE001
        pass
    try:
        items = _get(base, "/api/gwt/inbox?consumer=gui&since=0", timeout).get("items") or []
        for it in items[-6:]:
            organs.append("%s/%s: %s" % (it.get("system"), str(it.get("kind", "")).split(".")[-1], str(it.get("text", ""))[:90]))
    except Exception:                                   # noqa: BLE001
        pass
    try:
        state.append("gwt mode=%s" % _get(base, "/api/gwt/status", timeout).get("mode"))
    except Exception:                                   # noqa: BLE001
        pass
    return "; ".join(organs)[:600], "; ".join(state)[:300]
