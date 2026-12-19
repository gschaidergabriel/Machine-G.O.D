#!/usr/bin/env python3
"""gridv2/evidenz_nachtrag.py -- GRIDV2c NACHTRAG (post hoc, NACH Sicht der Hauptlaeufe von evidenz.py; so in GRIDV2.md gekennzeichnet).
Anlass: (A1) Die registrierte Bootstrap-Aufloesung B=2000 hat einen Boden p_min = 1/2001 = 0.0005; Holm ueber 231 Stresstests ergibt dann Holm-p >= 0.23: JEDES Stress-
Verdikt ist per Konstruktion NULL (das Verfahren kann nichts erkennen) -> Wiederholung der Tests aus den gespeicherten Seed-Zaehlern mit B=20000 (unveraenderte Daten/Seeds).
(A2) Die zeitbasierte Variante bei exakt 4 x dt0 liegt auf der Fenstergrenze (Gleitkommarundung) -> Diagnose mit 4.5 Schritten = 810 s.
(A3) Diagnose: Schrittfenster ret_win 8/12 (nur als VORSCHLAG; keine Aenderung an v2xd; braeuchte neuen Holdout).
(A4) Bewertungs-Sensitivitaet: Pulsende-Alarme in t1..t1+2 neutral statt nur t1 (live_metric zaehlt nur die Abfallzeile).
Rein deskriptiv fuer A2-A4 (kein Signifikanztest, keine Auswahl)."""
import bisect, hashlib, json, math, os, sys, time
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import engines
import evidenz as ev
import live_metric as lm

engines.reg("v2xd_t810", **dict(engines.FINAL, ret_win=4, ret_time_s=810.0))
engines.reg("v2xd_r8", **dict(engines.FINAL, ret_win=8))
engines.reg("v2xd_r12", **dict(engines.FINAL, ret_win=12))
EXTRA = ["base", "v2x", "v2xd", "v2xd_t", "v2xd_t810", "v2xd_r8", "v2xd_r12"]
B2 = 20000
LINES = []


def say(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    LINES.append(s)


def a1():
    say("=" * 100)
    say("A1: Stress-Tests aus den gespeicherten Seed-Zaehlern mit B=%d (Holm ueber alle Tests); Daten/Seeds unveraendert" % B2)
    d = json.load(open(os.path.join(HERE, "evidenz_results.json")))["stress"]["scen"]
    rng = np.random.default_rng(ev.PRE["bs_seed"] + 3)
    tests = []
    for name, v in d.items():
        per = v["per"]
        ns = len(per["base"])
        idx = rng.integers(0, ns, (B2, ns))
        arr = {nm: {k: np.array([s[k] for s in per[nm]], float) for k in ("ev", "tp", "fa", "steps")} for nm in per}
        for a_, b_ in ev.PRE["stress_comparisons"]:
            A, Bb = arr[a_], arr[b_]
            mets = []
            if A["ev"].sum() > 0:
                Ra = A["tp"][idx].sum(1) / np.maximum(1, A["ev"][idx].sum(1)); Rb = Bb["tp"][idx].sum(1) / np.maximum(1, Bb["ev"][idx].sum(1))
                mets.append(("recall", Ra - Rb, A["tp"].sum() / A["ev"].sum() - Bb["tp"].sum() / Bb["ev"].sum(), True))
            Fa = 1000.0 * A["fa"][idx].sum(1) / A["steps"][idx].sum(1); Fb = 1000.0 * Bb["fa"][idx].sum(1) / Bb["steps"][idx].sum(1)
            mets.append(("fa_per_1k", Fa - Fb, 1000.0 * A["fa"].sum() / A["steps"].sum() - 1000.0 * Bb["fa"].sum() / Bb["steps"].sum(), False))
            for met, dd, pt, high in mets:
                pv = 1.0 if np.all(dd == 0) else ev.two_sided_p(dd, 0.0)
                tests.append(dict(scen=name, cmp="%s/%s" % (a_, b_), metric=met, point=float(pt), ci95=[float(np.quantile(dd, .025)), float(np.quantile(dd, .975))], p=pv, better_high=high))
    adj = ev.holm([t["p"] for t in tests])
    for t, ap in zip(tests, adj):
        t["holm_p"] = ap
        t["verdict"] = ev.verdict(ap, t["point"], t["better_high"])
    cnt = {}
    for t in tests:
        cnt[(t["cmp"], t["metric"], t["verdict"])] = cnt.get((t["cmp"], t["metric"], t["verdict"]), 0) + 1
    say("%d Tests, kleinster moeglicher Holm-p = %.3f. Zaehlung (Vergleich, Metrik, Verdikt):" % (len(tests), len(tests) / (B2 + 1)))
    for k, v in sorted(cnt.items()):
        say("   %-14s %-10s %-5s %3d" % (k[0], k[1], k[2], v))
    say("Einzeln: alle HARM (v2xd gegen base / v2x, Recall oder Fehlalarme) und alle Recall-Verdikte von v2xd gegen v2x:")
    for t in tests:
        if t["cmp"] in ("v2xd/base", "v2xd/v2x") and (t["verdict"] == "HARM" or (t["cmp"] == "v2xd/v2x" and t["metric"] == "recall" and t["verdict"] != "NULL")):
            say("   %-22s %-14s %-9s Punkt %+8.3f CI95 [%+8.3f,%+8.3f] Holm-p=%.4f -> %s" % (t["scen"], t["cmp"], t["metric"], t["point"], t["ci95"][0], t["ci95"][1], t["holm_p"], t["verdict"]))
    say("v2xd_t/v2xd (zeitbasiert gegen Schritte) HARM-Szenarien: " + ", ".join("%s(%s)" % (t["scen"], t["metric"]) for t in tests if t["cmp"] == "v2xd_t/v2xd" and t["verdict"] == "HARM"))
    say("v2xd_t/v2xd WIN-Szenarien: " + ", ".join("%s(%s)" % (t["scen"], t["metric"]) for t in tests if t["cmp"] == "v2xd_t/v2xd" and t["verdict"] == "WIN"))
    return tests


def score_truth_w(ts, W, truth, wend):
    n = len(ts)
    ok, neutral = set(), set()
    nev = tp = 0
    for e in truth:
        t0 = bisect.bisect_left(ts, e["t_on"])
        if t0 + 1 >= n:
            continue
        nev += 1
        hit = False
        for t in (t0, t0 + 1):
            if W[t] in e["cells"]:
                ok.add(t); hit = True
        tp += hit
        if e["t_off"] is not None:
            t1 = bisect.bisect_left(ts, e["t_off"])
            for t in range(t1, t1 + wend + 1):
                if t < n and W[t] in e["cells"]:
                    neutral.add(t)
    fa = sum(1 for t in range(n) if W[t] >= 0 and t not in ok and t not in neutral)
    return nev, tp, fa, n


def a234():
    say("")
    say("=" * 100)
    say("A2-A4: deskriptive Diagnose (Seeds 5001-5040 wie Hauptlauf). Je Szenario R / FA je 1000 Schritte; FA mit registrierter Neutral-Regel (nur Zeile t1) / mit Neutral-Fenster t1..t1+2")
    say("Spalten: " + " | ".join(EXTRA))
    out = {}
    specs = ev.stress_specs()
    pick = ["noise_ref_events", "step_transient", "common_5", "jitter_10", "jitter_50", "jitter30_drop20", "overlap_gap1", "varjump_x3_events", "heavy_t3_events", "cold_events"] + ["return_%02d" % d for d in range(1, 13)]
    for sp in specs:
        if sp["name"] not in pick:
            continue
        acc = {nm: [0, 0, 0, 0, 0] for nm in EXTRA}
        for sd in ev.PRE["stress_seeds"]:
            xs, ts, truth = ev.gen_stress(sp, sd)
            for nm in EXTRA:
                W = ev.run_engine(nm, xs, ts if nm.startswith("v2xd_t") else None)
                nev, tp, fa0, n = score_truth_w(ts, W, truth, 0)
                fa2 = score_truth_w(ts, W, truth, 2)[2]
                a = acc[nm]
                a[0] += nev; a[1] += tp; a[2] += fa0; a[3] += fa2; a[4] += n
        out[sp["name"]] = acc
        say("  %-18s " % sp["name"] + " | ".join("R%.2f FA%5.1f/%5.1f" % (a[1] / max(1, a[0]), 1000.0 * a[2] / a[4], 1000.0 * a[3] / a[4]) for a in (acc[nm] for nm in EXTRA)))
    rows = lm.load()
    ts = [r["ts"] for r in rows]
    xs = [r["x"] for r in rows]
    say("")
    say("Echte Zeilen (5001) deskriptiv: S / R / FA")
    for nm in EXTRA:
        W = ev.run_engine(nm, xs, ts if nm.startswith("v2xd_t") else None)
        s = lm.score(rows, W)
        say("  %-10s S=%7.2f R=%.3f (%d/%d) FA=%d" % (nm, s["S"], s["R"], s["tp"], s["events"], s["fa"]))
    half = len(rows) // 2
    dt_all = sorted(rows[i + 1]["ts"] - rows[i]["ts"] for i in range(len(rows) - 1))
    shapes, runs, gaps = ev.shapes_and_noise(rows, half, len(rows))
    say("Injektion TEST (40 Seeds) deskriptiv: gepoolte S / R / FA")
    tot = {nm: dict(events=0, tp=0, fa=0, trans=0.0, rows=0) for nm in EXTRA}
    for sd in ev.PRE["inject_test_seeds"]:
        xs2, ts2, inj = ev.build_inject_stream(sd, ev.PRE["inject_T"], shapes, runs, gaps, 3 * dt_all[len(dt_all) // 2], rows)
        prow = [dict(x=x, ts=t, ses="inj", ntool=None, id=i) for i, (x, t) in enumerate(zip(xs2, ts2))]
        for nm in EXTRA:
            W = ev.run_engine(nm, xs2, ts2 if nm.startswith("v2xd_t") else None)
            s = lm.score(prow, W)
            for k in ("events", "tp", "fa", "rows"):
                tot[nm][k] += s[k]
            tot[nm]["trans"] += s["X"] * (s["rows"] - 1) / 100.0
    for nm in EXTRA:
        t = tot[nm]
        S = ev.S_from_sums(t["events"], t["tp"], t["fa"], t["trans"], t["rows"])[0]
        say("  %-10s S=%7.2f R=%.4f (%d/%d) FA=%d" % (nm, S, t["tp"] / t["events"], t["tp"], t["events"], t["fa"]))
    return out


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "hash":
        print(hashlib.sha256(open(os.path.abspath(__file__), "rb").read()).hexdigest()[:16])
        sys.exit()
    t0 = time.time()
    r1 = a1()
    r2 = a234()
    say("Gesamtzeit %.0f s" % (time.time() - t0))
    json.dump(dict(a1=r1, a234=r2), open(os.path.join(HERE, "evidenz_nachtrag_results.json"), "w"), indent=1)
    open(os.path.join(HERE, "evidenz_nachtrag_report.txt"), "w").write("\n".join(LINES) + "\n")
