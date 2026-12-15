#!/usr/bin/env python3
"""thal2 replay: validates the thalamus-gate calibration profile on recorded live signals (metrics frozen in METRIKEN-thal2.md).
usage: thal2_replay.py [--signals signals.jsonl] [--calm] [--dense] [--grid] [--profile file.json] [--native]  -> JSON on stdout"""
import json, os, random, re, statistics, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "guest", "opt", "mgd"))
import mgd_thalamus_gate as T
import mgd_gwt_router as R
R_ALERT = re.compile(r"dringend|notfall|mahnung|frist|phishing|betrug|einbruch|rauch|feuer|wasserschaden|unauthorized|hacked|gestohlen|leak", re.I)
R_CLEAR = re.compile(r"wieder verbunden|recovered|\bok\b|clear|healthy", re.I)
PROT = ("immune.unit_down", "kanal.ausfall", "amygdala.alarm")
STATE = ("immune.unit_down", "kanal.ausfall", "omni.backend", "kanal.zustand", "connector.changed")
IN = ("immune.unit_down", "omni.backend", "connector.changed", "epq.mood", "retina.percept", "vorstufe.package", "cdaemon.workspace", "cdaemon.reflection", "okulus.urteil", "kanal.zustand", "kanal.ausfall", "okulus.inhalt",
      "amygdala.alarm", "amygdala.prio", "acc.conflict", "vorraum.vorbereitung")
CYC = 60.0 if "--dense" in sys.argv else 900.0      # poll cycle of the state sources (live: bursts per hook call, dense = 60 s)


class Dummy:
    def post(self, *a, **k):
        return {"accepted": True}


def build(path):
    real, seen = [], set()
    for l in open(path):
        r = json.loads(l)
        k = (r["id"], r["seq"])
        if r["kind"] in IN and k not in seen:
            seen.add(k)
            real.append(dict(t=r["t"], kind=r["kind"], key=r["key"], text=r["text"], sev=r["sev"], value=None, syn=False))
    real.sort(key=lambda r: r["t"])
    t0, t1 = real[0]["t"], real[-1]["t"]
    rows = list(real)
    for r in rows:
        if r["kind"] == "epq.mood":
            m = re.match(r"EPQ mood: (.*?)\. ", r["text"])
            r["value"] = m.group(1) if m else r["text"]
    # pre-router repeats anchored to the live counters: epq.mood every 60 s with the last mood, 4 services healthy every 15 min, omni.backend up every 15 min
    moods = [r for r in real if r["kind"] == "epq.mood"]
    t, last = t0, None
    mi = 0
    while t < t1:
        while mi < len(moods) and moods[mi]["t"] <= t:
            last = moods[mi]; mi += 1
        if last:
            rows.append(dict(t=t, kind="epq.mood", key="mood", text=last["text"], sev=0.5, value=last["value"], syn=True))
        t += 60.0
    rng = random.Random(20261212)
    dienste = ["mgd-net.service", "mgd-data.service", "mgd-relay.service", "mgd-gui.service"]
    incidents = {t0 + (t1 - t0) * 0.25: ("mgd-relay.service", "orange"), t0 + (t1 - t0) * 0.55: ("mgd-gui.service", "rot"), t0 + (t1 - t0) * 0.80: ("mgd-net.service", "orange")}
    state = {d: "gruen" for d in dienste}
    txt = {"gruen": "%s is healthy", "orange": "%s is restarting", "rot": "%s is down"}
    sevs = {"gruen": 0.0, "orange": 0.6, "rot": 0.9}
    omni_down = (t0 + (t1 - t0) * 0.40, t0 + (t1 - t0) * 0.40 + 240)
    t = t0 + 30
    while t < t1:
        for ts, (d, st) in incidents.items():
            if ts <= t < ts + 900:
                state[d] = st
            elif t >= ts + 900 and state[d] == st:
                state[d] = "gruen"
        for d in dienste:
            rows.append(dict(t=t, kind="immune.unit_down", key=d, text=txt[state[d]] % d, sev=sevs[state[d]], value=state[d], syn=True))
        up = not (omni_down[0] <= t < omni_down[1])
        rows.append(dict(t=t + 1, kind="omni.backend", key="backend", text="omnipool backend up" if up else "omnipool backend down: model calls will fail", sev=0.2 if up else 0.8, value="up" if up else "down", syn=True))
        for c in ("whatsapp", "mail", "phone"):
            on = not ((c == "whatsapp" and t0 + (t1 - t0) * 0.30 <= t < t0 + (t1 - t0) * 0.30 + 1500) or (c == "mail" and t0 + (t1 - t0) * 0.70 <= t < t0 + (t1 - t0) * 0.70 + 1500))
            rows.append(dict(t=t + 2, kind="connector.changed", key=c, text="connector %s switched %s" % (c, "on" if on else "off"), sev=0.2, value="on" if on else "off", syn=True))
        t += CYC + (rng.uniform(-60, 60) if CYC > 300 else rng.uniform(-5, 5))
    # incident rows come per cycle (15 min) in this model, so add the 60 s resolution only around incidents: repeat of the non-green state every 60 s for 900 s
    for ts, (d, st) in incidents.items():
        for i in range(1, 15):
            rows.append(dict(t=ts + i * 60 + 5, kind="immune.unit_down", key=d, text=txt[st] % d, sev=sevs[st], value=st, syn=True))
        rows.append(dict(t=ts + 905, kind="immune.unit_down", key=d, text=txt["gruen"] % d, sev=0.0, value="gruen", syn=True))
    if "--calm" in sys.argv:      # live-like day: mood moves ~7/h (live counter 28 passes in 4 h) -> keep every 5th real mood change, the repeats keep the then-current value
        keep, n = [], 0
        for r in rows:
            if r["kind"] == "epq.mood" and not r["syn"]:
                n += 1
                if n % 5:
                    continue
            keep.append(r)
        rows = keep
    rows.sort(key=lambda r: r["t"])
    return rows


def label(rows):
    last, out = {}, []
    for r in rows:
        k = (r["kind"], r["key"])
        p = last.get(k)
        same = p is not None and p == r["text"]
        hard = r["kind"] in PROT and r["sev"] >= 0.6 and not R_CLEAR.search(r["text"])
        trans = r["kind"] in STATE and p is not None and not same
        must = (r["kind"] in PROT and r["sev"] >= 0.5) or r["sev"] >= 0.8 or bool(R_ALERT.search(r["text"])) or trans
        alert = hard or bool(R_ALERT.search(r["text"])) or (r["kind"] in ("immune.unit_down", "omni.backend", "kanal.ausfall") and r["sev"] >= 0.6)
        lab = "must" if must else ("redundant" if same else "changed")
        out.append((lab, alert))
        last[k] = r["text"]
    return out


def run(rows, labs, profile, per_source=True, native=False, split=None):
    now = [0.0]
    g = T.Gate(Dummy(), clock=lambda: now[0], flags_dir="/nonexistent-thal2", per_source=per_source, native=native, profile=profile)
    st = {h: {"must": [0, 0], "changed": [0, 0], "redundant": [0, 0], "alert": [0, 0], "n": 0, "drop": 0} for h in ("A", "B")}
    relay_t, gaps, lat, gains, dropped_since = {}, {"A": 0, "B": 0}, [], [], {}
    for i, (r, (lab, alert)) in enumerate(zip(rows, labs)):
        now[0] = r["t"]
        half = "A" if r["t"] < split else "B"
        t0 = time.perf_counter()
        d = g.decide(r["kind"], r["key"], r["text"], r["sev"], r["value"], r["t"])
        lat.append((time.perf_counter() - t0) * 1e6)
        gains.append(round(d["gain"], 12))
        s = st[half]
        s["n"] += 1
        s[lab][0] += 1
        s[lab][1] += (not d["relay"])
        s["drop"] += (not d["relay"])
        if alert:
            s["alert"][0] += 1
            s["alert"][1] += (not d["relay"])
        k = (r["kind"], r["key"])
        ttl = R.KINDS.get(r["kind"], {}).get("ttl")
        if d["relay"]:
            if k in relay_t and ttl and r["t"] - relay_t[k] > ttl and dropped_since.get(k):      # stale only if the gate dropped something inside the gap
                gaps[half] += 1
            relay_t[k] = r["t"]
            dropped_since[k] = 0
        else:
            dropped_since[k] = dropped_since.get(k, 0) + 1
    out = {}
    for h, s in st.items():
        out[h] = {"n": s["n"], "quote": round(s["drop"] / max(1, s["n"]), 3), "must": s["must"], "loss_must": s["must"][1], "alert": s["alert"], "alert_recall": round(1 - s["alert"][1] / max(1, s["alert"][0]), 3),
                  "loss_changed": round(s["changed"][1] / max(1, s["changed"][0]), 4), "changed": s["changed"], "drop_redundant": round(s["redundant"][1] / max(1, s["redundant"][0]), 3), "redundant": s["redundant"], "stale_gaps": gaps[h]}
    out["latency_us"] = {"p50": round(statistics.median(lat), 1), "p99": round(sorted(lat)[int(len(lat) * 0.99)], 1)}
    out["by_reason"] = dict(g.by_reason) if g.by_reason else {}
    return out, gains


def feasible(o):
    return o["loss_must"] == 0 and o["alert_recall"] == 1.0 and o["loss_changed"] <= 0.01


def main():
    path = sys.argv[sys.argv.index("--signals") + 1] if "--signals" in sys.argv else "/var/tmp/amythal-data/signals.jsonl"
    rows = build(path)
    labs = label(rows)
    split = (rows[0]["t"] + rows[-1]["t"]) / 2
    info = {"rows": len(rows), "real": sum(1 for r in rows if not r["syn"]), "synthetic": sum(1 for r in rows if r["syn"]), "hours": round((rows[-1]["t"] - rows[0]["t"]) / 3600, 2), "classes": {c: sum(1 for l, _ in labs if l == c) for c in ("must", "changed", "redundant")}}
    nat = "--native" in sys.argv
    if "--grid" in sys.argv:
        res = []
        kinds_t = ["immune.unit_down", "kanal.ausfall", "omni.backend", "kanal.zustand", "connector.changed"]
        for trans in (False, True):
            for hb_mood in (0, 450):
                for hb_state in (0,):
                    for vm in (False, True):
                        prof = {"name": "grid", "transition_kinds": kinds_t if trans else [], "heartbeat_s": {"epq.mood": hb_mood, "immune.unit_down": hb_state, "omni.backend": hb_state, "kanal.zustand": hb_state, "connector.changed": hb_state},
                                "veto_min_sev": {"omni.backend": 0.5} if vm else {}}
                        o, _ = run(rows, labs, prof, native=nat, split=split)
                        res.append({"cfg": {"trans": trans, "hb_mood": hb_mood, "hb_state": hb_state, "veto_omni": vm}, "A": o["A"], "B": o["B"]})
        base, _ = run(rows, labs, None, native=nat, split=split)
        feas = [r for r in res if feasible(r["A"])]
        feas.sort(key=lambda r: -r["A"]["drop_redundant"])
        print(json.dumps({"info": info, "baseline": base, "n_cfg": len(res), "n_feasible_A": len(feas), "best_A": feas[:5], "all_B_of_best": feas[0]["B"] if feas else None}, indent=1))
        return
    prof = None
    if "--profile" in sys.argv:
        prof = json.load(open(sys.argv[sys.argv.index("--profile") + 1]))
    o, gains = run(rows, labs, prof, native=nat, split=split)
    print(json.dumps({"info": info, "profile": (prof or {}).get("name"), "result": o}, indent=1))
    if "--gains" in sys.argv:
        json.dump(gains, open(sys.argv[sys.argv.index("--gains") + 1], "w"))


if __name__ == "__main__":
    main()
