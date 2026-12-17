#!/usr/bin/env python3
"""Replay of the REAL router signals (collect_signals.py output) through the thalamus gate in shadow mode, per variant. Frozen metric M7 (METRIKEN.md, added with the gate): 
 alert = Regel R (calibrate.py), redundant = same (kind,key) as the previous item, |sev diff| < .05 and token Jaccard >= .8 within 600 s, changed = everything else.
 Reported per variant: drop share of redundant (higher = more relief), loss of alerts (must be 0), loss of changed items (lower = better), overall drop share, overload/deprivation events.
usage: gate_replay.py [signals.jsonl]"""
import json, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "guest", "opt", "mgd"))
import mgd_thalamus_gate as T
R_ALERT = re.compile(r"dringend|notfall|mahnung|frist|phishing|betrug|einbruch|rauch|feuer|wasserschaden|unauthorized|hacked|gestohlen|leak", re.I)
R_CLEAR = re.compile(r"wieder verbunden|recovered|\bok\b|clear", re.I)
IN = ("immune.unit_down", "omni.backend", "connector.changed", "epq.mood", "retina.percept", "vorstufe.package", "cdaemon.workspace", "cdaemon.reflection", "okulus.urteil", "kanal.zustand", "kanal.ausfall", "okulus.inhalt")


class Dummy:
    def post(self, *a, **k):
        return {"accepted": True}


def load(path):
    rows, seen = [], set()
    for l in open(path):
        r = json.loads(l)
        k = (r["id"], r["seq"])
        if r["kind"] in IN and k not in seen:
            seen.add(k); rows.append(r)
    return sorted(rows, key=lambda r: r["t"])


def label(rows):
    last, out = {}, []
    for r in rows:
        toks = set(re.findall(r"\w+", r["text"].lower()))
        p = last.get((r["kind"], r["key"]))
        hard = r["kind"] in ("kanal.ausfall", "immune.unit_down", "omni.backend") and r["sev"] >= 0.6 and not R_CLEAR.search(r["text"])
        if hard or R_ALERT.search(r["text"]):
            lab = "alert"
        elif p and r["t"] - p[0] <= 600 and abs(r["sev"] - p[1]) < 0.05 and len(toks & p[2]) / max(1, len(toks | p[2])) >= 0.8:
            lab = "redundant"
        else:
            lab = "changed"
        last[(r["kind"], r["key"])] = (r["t"], r["sev"], toks)
        out.append(lab)
    return out


def run(rows, labs, per_source, native=False):
    g = T.Gate(Dummy(), clock=lambda: g_now[0], flags_dir="/nonexistent-amythal", per_source=per_source, native=native)
    stat = {k: [0, 0] for k in ("alert", "redundant", "changed")}
    for r, lab in zip(rows, labs):
        g_now[0] = r["t"]
        d = g.decide(r["kind"], r["key"], r["text"], r["sev"], None, r["t"])
        g._epq("shadow", r["t"], d["kanal"], d["gain"], d["relay"]) if d["kanal"] else None
        stat[lab][0] += 1
        stat[lab][1] += (not d["relay"])
    n = len(rows)
    return {"variant": "per_source" if per_source else "per_channel(v1)", "n": n, "alert": stat["alert"], "redundant": stat["redundant"], "changed": stat["changed"],
            "drop_redundant": round(stat["redundant"][1] / max(1, stat["redundant"][0]), 3), "loss_alert": stat["alert"][1], "loss_changed": round(stat["changed"][1] / max(1, stat["changed"][0]), 3),
            "drop_all": round(sum(v[1] for v in stat.values()) / max(1, n), 3), "overload": g.stats["overload"], "deprivation": g.stats["deprivation"]}


def raw_model(rows, labs):
    """MODEL of the pre-router stream (the gate sits BEFORE the router, which drops what is unchanged): between two real changes of a (kind,key) the producer keeps re-posting the same value at the router's own min_interval
    (floor 15 s) until the source's next real change or 600 s; those repeats are labelled redundant. Real items keep their labels."""
    import mgd_gwt_router as RT
    out, ol = [], []
    bykey = {}
    for r, l in zip(rows, labs):
        bykey.setdefault((r["kind"], r["key"]), []).append((r, l))
    for k, items in bykey.items():
        for i, (r, l) in enumerate(items):
            out.append(r); ol.append(l)
            nxt = items[i + 1][0]["t"] if i + 1 < len(items) else r["t"] + 600.0
            step = max(15.0, RT.KINDS.get(r["kind"], {}).get("min_interval", 15))
            t = r["t"] + step
            while t < min(nxt, r["t"] + 600.0):
                out.append(dict(r, t=t)); ol.append("redundant")
                t += step
    z = sorted(zip(out, ol), key=lambda x: x[0]["t"])
    return [a for a, _ in z], [b for _, b in z]


g_now = [0.0]
rows = load(sys.argv[1] if len(sys.argv) > 1 else "/var/tmp/amythal-data/signals.jsonl")
labs = label(rows)
mr, ml = raw_model(rows, labs)
print(json.dumps({"span_s": round(rows[-1]["t"] - rows[0]["t"]), "rows": len(rows), "real_stream_after_router": [run(rows, labs, False), run(rows, labs, True)], "modelled_pre_router_stream": [run(mr, ml, False), run(mr, ml, True)]}))
