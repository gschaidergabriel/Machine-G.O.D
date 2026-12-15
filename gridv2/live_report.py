#!/usr/bin/env python3
"""gridv2/live_report.py -- GRIDV2b: Basis / v2x / v2xd auf den echten Daten mit Konfidenzintervallen (Block-Bootstrap), strict-Sensitivitaet, gepaarter Differenz, Wirkungs-Lift."""
import os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engines, live_metric as lm

rows = lm.load()
half = len(rows) // 2
NAMES = ["base", "v2x", "v2xd"]
Ws = {n: lm.run_winners(rows, lambda n=n: engines.make(n)) for n in NAMES}
print("METRIC_HASH_LIVE", lm.metric_hash(), "rows", len(rows), "events", len(lm.score(rows, Ws["base"])["events"] if False else [1]) and lm.score(rows, Ws["base"])["events"])
for lab, lo, hi in (("ALL", 0, len(rows)), ("TUNE", 0, half), ("HOLDOUT", half, len(rows))):
    print("==", lab, "rows", hi - lo)
    for n in NAMES:
        s = lm.score(rows, Ws[n], lo, hi)
        st = lm.score(rows, Ws[n], lo, hi, strict=True)
        ci = lm.block_bootstrap_S(rows, Ws[n], lo, hi)
        ll = lm.label_lift(rows, Ws[n], lo, hi)
        print("%-5s S=%6.2f CI[%5.1f,%5.1f] R=%.3f (%d/%d) P=%.3f FA=%d X=%.2f alarms/h=%.2f | strict S=%.2f FA=%d | lift(ntool>=3) alarm %.2f (n=%d) abst %.2f (n=%d)" % (
            n, s["S"], ci[0], ci[1], s["R"], s["tp"], s["events"], s["P"], s["fa"], s["X"], s["alarms_per_hour"], st["S"], st["fa"], ll["p_alarm"], ll["alarm_n"], ll["p_abst"], ll["abst_n"]))
# gepaarter Bootstrap der S-Differenz (Bloecke gemeinsam gezogen)
def paired(a, b, lo, hi, nb=24, B=1000, seed=11):
    rng = random.Random(seed)
    edges = [lo + (hi - lo) * k // nb for k in range(nb + 1)]
    pa = [lm.score(rows, Ws[a], edges[k], edges[k + 1]) for k in range(nb)]
    pb = [lm.score(rows, Ws[b], edges[k], edges[k + 1]) for k in range(nb)]
    def agg(ps, idx):
        tp = sum(ps[i]["tp"] for i in idx); fa = sum(ps[i]["fa"] for i in idx); ev = sum(ps[i]["events"] for i in idx)
        tr = sum(ps[i]["X"] * (ps[i]["rows"] - 1) / 100.0 for i in idx); nn = sum(ps[i]["rows"] - 1 for i in idx)
        R = tp / max(1, ev); P = tp / (tp + fa) if tp + fa else 0.0; X = 100.0 * tr / max(1, nn)
        return 1.0 / max((1 - R) + (1 - P) + X / (1 + X), 1e-3)
    d = []
    for _ in range(B):
        idx = [rng.randrange(nb) for _ in range(nb)]
        d.append(agg(pb, idx) / agg(pa, idx))
    d.sort()
    return d[int(.025 * B)], d[B // 2], d[int(.975 * B)], sum(1 for x in d if x > 1) / B
for a, b in (("base", "v2x"), ("base", "v2xd"), ("v2x", "v2xd")):
    for lab, lo, hi in (("ALL", 0, len(rows)), ("HOLDOUT", half, len(rows))):
        lo_, med, hi_, pgt = paired(a, b, lo, hi)
        print("S(%s)/S(%s) %s: median %.2f CI95 [%.2f, %.2f]  P(ratio>1)=%.2f" % (b, a, lab, med, lo_, hi_, pgt))
