#!/usr/bin/env python3
"""mgd_fasgwt_selfmodel: DRAFT (not wired in, nothing is switched over). How the FAS-GWT represents "me" = Claude Code + FranKenstein + MGD as ONE entity.
The entity is not narrated, it is MEASURED: each body (host session, MGD guest) delivers a small snapshot of counts/hashes/states (never content): hooks, rules hash, memory db id,
organs, routes, befinden. From the two snapshots this module derives (1) a FAS interpreter state (test status = parity gaps exist), (2) typed evidence for the workspace
(conflict where bodies differ, stable where they agree, failure where an organ is down), (3) a self report in the style of fas/selfmodel.py: every OBSERVED claim has a probe that is
recomputed from the snapshot, unknowns are named, experience is UNMEASURABLE (no claim either way). Stdlib only."""
import hashlib, json, os, re

FACETS = ("hooks", "rules_hash", "memory_db", "routes", "voice", "skills")   # compared host vs guest; equal = the two bodies act as one
ORGANS = ("epq", "amygdala", "acc", "okulus", "gwt", "eea", "immune", "cdaemon", "hippocampus", "accumbens")


def collect_local(settings_path=None, rules_path=None, memory_db=None, organs=None, routes=None, voice=None, skills=None, befinden=None):
    """one body's snapshot from local facts: counts and hashes only. Missing input = None (UNKNOWN, never guessed)."""
    hooks = None
    if settings_path and os.path.isfile(settings_path):
        try:
            h = json.load(open(settings_path)).get("hooks") or {}
            hooks = sum(len(g.get("hooks") or []) for groups in h.values() for g in groups)
        except Exception:
            hooks = None
    rules = None
    if rules_path and os.path.isfile(rules_path):
        txt = re.sub(r"\s+", " ", open(rules_path, errors="replace").read()).strip()
        rules = hashlib.sha256(txt.encode()).hexdigest()[:16]
    return {"hooks": hooks, "rules_hash": rules, "memory_db": memory_db, "routes": routes, "voice": voice, "skills": skills, "organs": dict(organs or {}), "befinden": befinden}


def _val(x):
    return json.dumps(x, sort_keys=True) if x is not None else None


def facets(snap):
    """per facet: 'same' | 'differs' | 'unknown' (one side missing). Pure."""
    h, g = snap.get("host") or {}, snap.get("guest") or {}
    out = {}
    for f in FACETS:
        a, b = _val(h.get(f)), _val(g.get(f))
        out[f] = "unknown" if a is None or b is None else ("same" if a == b else "differs")
    return out


def organs_down(snap):
    """organs reported not ok on either body, sorted 'body:organ'"""
    bad = []
    for body in ("host", "guest"):
        for name, st in sorted(((snap.get(body) or {}).get("organs") or {}).items()):
            if str(st).lower() not in ("ok", "aktiv", "active", "shadow", "gruen", "up"):
                bad.append("%s:%s" % (body, name))
    return bad


def organs_missing(snap):
    """organs the host has that the guest lacks"""
    h, g = (snap.get("host") or {}).get("organs") or {}, (snap.get("guest") or {}).get("organs") or {}
    return sorted(set(h) - set(g))


def unity(snap):
    """0..1: share of KNOWN facets that agree (unknown facets are not counted as agreement) and the number of unknown ones"""
    fc = facets(snap)
    known = [v for v in fc.values() if v != "unknown"]
    return {"score": round(sum(1 for v in known if v == "same") / len(known), 4) if known else None, "unknown": sum(1 for v in fc.values() if v == "unknown"), "facets": fc}


def entity_state(snap, revision="w-1"):
    """FAS interpreter state for the entity: fail while the bodies differ or an organ is down, pass when every known facet agrees, unknown without data"""
    u = unity(snap)
    gaps = [f for f, v in u["facets"].items() if v == "differs"] + organs_down(snap)
    status = "unknown" if u["score"] is None else ("fail" if gaps else "pass")
    mem = {"memory": "shared"} if u["facets"].get("memory_db") == "same" else {}
    return {"revision": revision, "verified": ["w-0"], "test": {"id": "entity-" + hashlib.sha1(json.dumps(snap, sort_keys=True, default=str).encode()).hexdigest()[:12], "revision": revision, "status": status},
            "heard": None, "memory": mem, "failures": [], "outbox": []}


def entity_signal(snap):
    """one typed signal for FasGwt.signal(): severity = share of gaps; value 'bad' when the bodies differ"""
    u = unity(snap)
    gaps = [f for f, v in u["facets"].items() if v == "differs"] + organs_down(snap) + ["missing:" + o for o in organs_missing(snap)]
    sev = 0.0 if u["score"] is None else min(1.0, len(gaps) / 6.0)
    return dict(kind="selbst.zustand", key="entity", text="entity gaps: " + ",".join(gaps) if gaps else "entity bodies agree", severity=sev, value="bad" if gaps else "ok", sig=0.3 + 0.6 * sev)


PROBES = {
    "bodies_present": lambda s: sorted(b for b in ("host", "guest") if s.get(b)),
    "facet_states": lambda s: facets(s),
    "unity_score": lambda s: unity(s)["score"],
    "unknown_facets": lambda s: unity(s)["unknown"],
    "organs_down": lambda s: organs_down(s),
    "organs_missing_in_guest": lambda s: organs_missing(s),
    "world_status": lambda s: entity_state(s)["test"]["status"],
}


def self_report(snap, answers_equal=None):
    claims = [{"id": k, "status": "OBSERVED", "probe": k, "value": fn(snap)} for k, fn in PROBES.items()]
    claims.append({"id": "same_answers", "status": "OBSERVED" if answers_equal is not None else "UNKNOWN", "probe": None, "value": answers_equal,
                   "why": "" if answers_equal is not None else "needs the identical-question test (docs/72h/EINS-WERDEN.md); not measurable from a snapshot"})
    claims.append({"id": "host_reads_this_model", "status": "UNKNOWN", "probe": None, "value": None, "why": "this module cannot see what the host session does with it"})
    claims.append({"id": "experience", "status": "UNMEASURABLE", "probe": None, "value": None, "why": "no probe decides it; no claim either way"})
    return claims


def verify(report, snap):
    """recompute every OBSERVED probe claim from the snapshot; return the ids that no longer match (forged or stale)"""
    return [c["id"] for c in report if c.get("status") == "OBSERVED" and c.get("probe") in PROBES and PROBES[c["probe"]](snap) != c.get("value")]
