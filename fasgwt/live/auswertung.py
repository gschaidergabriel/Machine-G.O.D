#!/usr/bin/env python3
"""Live evaluation of the FAS-GWT shadow (13.12.2026) on live-data.json (frozen extract of mg72_gwt_vergleich + f3_grid_v2_log). Seeds: bootstrap 7, permutation 11."""
import json, os, random, statistics, collections
H = os.path.dirname(os.path.abspath(__file__))
D = json.load(open(os.path.join(H, "live-data.json")))
R = D["rows"]; cols = "ts art signal_id kind alt_gewinner alt_konzept fas_gewinner fas_konzept uebereinstimmung latenz_alt_us latenz_fas_us fas_verzoegerung_s fas_score alt_n fas_n".split()
R = [dict(zip(cols, r)) for r in R]
rnd = random.Random(7)
def pc(xs, q): xs = sorted(xs); return xs[min(len(xs)-1, int(q*len(xs)))] if xs else None
def ci(xs, f, B=1000):
    if len(xs) < 5: return [None, None]
    v = sorted(f([rnd.choice(xs) for _ in xs]) for _ in range(B)); return [v[25], v[974]]
out = {"rows": len(R), "hours": (R[-1]["ts"] - R[0]["ts"]) / 3600}
by = collections.defaultdict(list)
for r in R: by[r["art"]].append(r)
out["counts"] = {k: len(v) for k, v in by.items()}
def lat(art, col):
    xs = [r[col] for r in by[art] if r[col] is not None]
    return {"n": len(xs), "p50": pc(xs, .5), "p50_ci": ci(xs, lambda s: pc(s, .5)), "p99": pc(xs, .99)}
out["latency_us"] = {"post_alt": lat("post", "latenz_alt_us"), "post_fas": lat("post", "latenz_fas_us"), "cycle_alt": lat("cycle", "latenz_alt_us"), "cycle_fas": lat("cycle", "latenz_fas_us")}
d = [r["fas_verzoegerung_s"] for r in by["fas_broadcast"] if r["fas_verzoegerung_s"] is not None]
out["ignition_delay_s"] = {"n": len(d), "p50": pc(d, .5), "p50_ci": ci(d, lambda s: pc(s, .5)), "p95": pc(d, .95), "max": max(d) if d else None}
seq = [r["fas_konzept"] for r in by["fas_broadcast"]]
fl = lambda s: sum(a != b for a, b in zip(s, s[1:])) / max(1, len(s) - 1)
pairs = list(zip(seq, seq[1:]))
out["flicker"] = {"value": fl(seq), "ci": ci(pairs, lambda p: sum(a != b for a, b in p) / len(p)), "monopoly": max(collections.Counter(seq).values()) / len(seq), "concepts": dict(collections.Counter(seq)), "G4_pass": fl(seq) <= .5 and max(collections.Counter(seq).values()) / len(seq) <= .8}
# repeated same-id broadcasts (does FAS re-fire on the same signal?)
ids = [r["signal_id"] for r in by["fas_broadcast"]]
out["rebroadcast_same_signal_share"] = 1 - len(set(ids)) / len(ids)
out["top_signals"] = collections.Counter(ids).most_common(6)
posts = len(by["post"]); out["fas_broadcasts_per_100_accepted_posts"] = 100 * len(by["fas_broadcast"]) / posts
cyc = by["cycle"]
out["cycles"] = {"n": len(cyc), "alt_decided": sum(1 for r in cyc if r["alt_gewinner"]), "fas_decided": sum(1 for r in cyc if r["fas_konzept"]), "both": sum(1 for r in cyc if r["uebereinstimmung"] is not None), "agree": sum(r["uebereinstimmung"] or 0 for r in cyc)}
# lead test (bins 300 s): outcome y = next active bin has an accepted veto-class post (amygdala.alarm, kanal.ausfall, immune.unit_down, omni.backend)
BIN = 300.0
VETO = {"amygdala.alarm", "kanal.ausfall", "immune.unit_down", "omni.backend"}
act = sorted({int(r["ts"] // BIN) for r in R} | {int(f[0] // BIN) for f in D["frames"]})
y = {int(r["ts"] // BIN) for r in by["post"] if r["kind"] in VETO}
bins = {"FAS_allein": {int(r["ts"] // BIN) for r in by["fas_broadcast"]}, "alt_GWT": {int(r["ts"] // BIN) for r in cyc if r["alt_gewinner"]},
        "GRID_allein": {int(f[0] // BIN) for f in D["frames"] if not f[1]}, "signal_persistenz": set(y)}
def prf(b):
    tp = fp = fn = tn = 0
    for i in range(len(act) - 1):
        p, t = act[i] in b, act[i+1] in y
        tp += p and t; fp += p and not t; fn += (not p) and t; tn += (not p) and (not t)
    pr = tp / (tp + fp) if tp + fp else None; base = (tp + fn) / (tp + fp + fn + tn)
    g = random.Random(11); bl = [a in b for a in act[:-1]]; ys = [act[i+1] in y for i in range(len(bl))]
    obs = pr or 0; ge = 0
    for _ in range(300):
        s = bl[:]; g.shuffle(s); pos = sum(s); ge += (sum(1 for a, t in zip(s, ys) if a and t) / pos if pos else 0) >= obs
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": pr, "recall": tp / (tp + fn) if tp + fn else None, "base_rate": base, "lift": pr / base if pr is not None and base else None, "b_rate": (tp + fp) / (tp + fp + fn + tn), "perm_p": (ge + 1) / 301}
out["lead_test"] = {"active_bins": len(act), "outcome_bins": len([a for a in act if a in y]), "note": "outcome = next active bin has an accepted veto-class post; GRID frames live: %d, non-abstain %d" % (len(D["frames"]), sum(1 for f in D["frames"] if not f[1])), "conditions": {k: prf(v) for k, v in bins.items()}}
# chronological halves: stability of flicker / rate
half = R[0]["ts"] + (R[-1]["ts"] - R[0]["ts"]) / 2
for nm, f in (("A", lambda t: t < half), ("B", lambda t: t >= half)):
    s = [r["fas_konzept"] for r in by["fas_broadcast"] if f(r["ts"])]
    out["half_" + nm] = {"broadcasts": len(s), "posts": sum(1 for r in by["post"] if f(r["ts"])), "flicker": fl(s), "concepts": dict(collections.Counter(s))}
json.dump(out, open(os.path.join(H, "auswertung.json"), "w"), indent=1, sort_keys=True)
print(json.dumps(out, indent=1, sort_keys=True))
