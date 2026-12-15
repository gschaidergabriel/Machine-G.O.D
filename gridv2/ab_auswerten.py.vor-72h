#!/usr/bin/env python3
"""gridv2/ab_auswerten.py -- Auswertung der A/B-Lane mg72_grid_v2x_log (GridV2X neben der Hauptlane) + vorab registrierte Entscheidungsregel
'Hauptlane active' (GRIDV2.md, Abschnitt GRIDV2b). NUR LESEN. Schaltet nichts.

usage: ab_auswerten.py [--tsv FILE] [--since TS] [--min-hours 24] [--no-bench] [--json OUT]
       ab_auswerten.py selftest        (synthetische Lane aus live_snapshot.tsv, prueft die Auswertung selbst)
Datenquelle: Bruecke `python3 ~/entityos-mgd/sync/mgd_dbclient.py sql` (Tabelle mg72_grid_v2x_log; Sitzung 'mgd72test' wird ausgeschlossen) oder --tsv
(Spalten wie SELECT id,ts,session,v2_winner,abstain,max_score,thresh,signals,main_winner,main_abstain,step_us).

Ausgabe: (1) Uebereinstimmung Lane<->Hauptlane (Kreuztabelle, Jaccard der Alarmzeilen, Wilson-CI), (2) Abstain-Raten, Alarme/Stunde, Flicker,
(3) Live-Metrik (live_metric.py, Hash eingefroren) fuer Lane UND Hauptlane auf den Lane-Zeilen + gepaarter Block-Bootstrap des S-Verhaeltnisses,
(4) Offline-Replay der Varianten base/v2x/v2xd auf denselben Signalen (frischer Zustand, wie die Lane gestartet ist), (5) step_us p50/p99 der Lane
sowie Python- gegen Rust-Bibliothek (Mikrobench), (6) Entscheidung."""
import json, math, os, random, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "guest", "opt", "mgd"))
import engines
import live_metric as lm

DBCLIENT = os.path.expanduser("~/entityos-mgd/sync/mgd_dbclient.py")
COLS = "id,ts,session,v2_winner,abstain,max_score,thresh,signals,main_winner,main_abstain,step_us"
CELLS = ["G%d" % i for i in range(1, 11)]

# ---- VORAB REGISTRIERTE ENTSCHEIDUNGSREGEL (nicht nach Ansicht der Daten aendern; Aenderung nur mit Eintrag in GRIDV2.md) ----
RULE = dict(
    min_hours=24.0,          # D0: Lane-Daten mindestens 24 h Spanne ...
    min_rows=300,            # ... und >= 300 Zeilen ...
    min_events=25,           # ... und >= 25 Onset-Ereignisse (live_metric.events) in den Lane-Zeilen
    max_p99_us=1000.0,       # D1: Schrittzeit p99 der Lane <= 1 ms (Hook-Budget; SQLite dominiert ohnehin)
    min_recall_delta=0.0,    # D2a: Recall_lane >= Recall_haupt + 0.0
    max_prec_drop=0.05,      # D2b: Praezision_lane >= Praezision_haupt - 0.05
    min_ratio_prob=0.90,     # D2c: S_lane/S_haupt > 1 in >= 90 % der gepaarten Block-Bootstrap-Ziehungen UND Punktwert >= 1.0
    alarm_rate_band=(0.5, 1.5),   # D3: Alarme/Stunde der Lane zwischen 0.5x und 1.5x der Hauptlane (kein GWT-Fluten, kein Verstummen)
    max_abstain_gap=0.10,    # D4: |Abstain-Anteil Lane - Haupt| <= 0.10
)


def fetch(args):
    if "--tsv" in args:
        lines = open(args[args.index("--tsv") + 1]).read().splitlines()
    else:
        sql = "select %s from mg72_grid_v2x_log where session != 'mgd72test' order by id" % COLS
        lines = subprocess.run([sys.executable, DBCLIENT, "sql", sql], capture_output=True, text=True, timeout=120).stdout.splitlines()
    since = float(args[args.index("--since") + 1]) if "--since" in args else 0.0
    rows = []
    for l in lines:
        p = l.split("\t")
        if len(p) < 11 or not p[0].isdigit():
            continue
        if p[2] == "mgd72test" or float(p[1]) < since:
            continue
        sig = json.loads(p[7]) if p[7] else {}
        rows.append(dict(id=int(p[0]), ts=float(p[1]), ses=p[2], x=[float(sig.get("G%d" % (i + 1), 0.0)) for i in range(10)],
                         ab=CELLS.index(p[3]) if p[3] in CELLS else -1, main=CELLS.index(p[8]) if p[8] in CELLS else -1,
                         main_known=p[9] != "", us=float(p[10]) if p[10] != "" else None, ntool=None))
    return rows


def wilson(k, n, z=1.96):
    return lm.wilson(k, n, z)


def agreement(rows):
    a = [r["ab"] for r in rows]
    m = [r["main"] for r in rows]
    n = len(rows)
    both_abs = sum(1 for x, y in zip(a, m) if x < 0 and y < 0)
    same = sum(1 for x, y in zip(a, m) if x >= 0 and x == y)
    diff = sum(1 for x, y in zip(a, m) if x >= 0 and y >= 0 and x != y)
    only_ab = sum(1 for x, y in zip(a, m) if x >= 0 and y < 0)
    only_main = sum(1 for x, y in zip(a, m) if x < 0 and y >= 0)
    agree = both_abs + same
    union = same + diff + only_ab + only_main
    return dict(n=n, both_abstain=both_abs, same_winner=same, different_winner=diff, only_lane=only_ab, only_main=only_main,
                agree_rate=agree / max(1, n), agree_ci=wilson(agree, n), jaccard_alarm_rows=(same / union) if union else None,
                abstain_lane=sum(1 for x in a if x < 0) / max(1, n), abstain_main=sum(1 for y in m if y < 0) / max(1, n))


def paired_ratio(rows, Wa, Wb, nb=None, B=1000, seed=11):
    """S(Wa)/S(Wb), Bloecke gemeinsam gezogen; (median, lo, hi, P(ratio>1))."""
    n = len(rows)
    nb = nb or max(4, min(24, n // 20))
    rng = random.Random(seed)
    edges = [n * k // nb for k in range(nb + 1)]
    pa = [lm.score(rows, Wa, edges[k], edges[k + 1]) for k in range(nb)]
    pb = [lm.score(rows, Wb, edges[k], edges[k + 1]) for k in range(nb)]

    def agg(ps, idx):
        tp = sum(ps[i]["tp"] for i in idx); fa = sum(ps[i]["fa"] for i in idx); ev = sum(ps[i]["events"] for i in idx)
        tr = sum(ps[i]["X"] * (ps[i]["rows"] - 1) / 100.0 for i in idx); nn = sum(ps[i]["rows"] - 1 for i in idx)
        R = tp / max(1, ev); P = tp / (tp + fa) if tp + fa else 0.0; X = 100.0 * tr / max(1, nn)
        return 1.0 / max((1 - R) + (1 - P) + X / (1 + X), 1e-3)
    d = []
    for _ in range(B):
        idx = [rng.randrange(nb) for _ in range(nb)]
        d.append(agg(pa, idx) / agg(pb, idx))
    d.sort()
    return dict(median=d[B // 2], lo=d[int(.025 * B)], hi=d[int(.975 * B)], p_gt1=sum(1 for v in d if v > 1) / B)


def pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, int(q * len(v)))] if v else None


def microbench(n=100000):
    out = {}
    try:
        import mgd_grid_v2 as G
        import time
        xs = [{"G6": 1.0 if i % 7 == 0 else 0.0, "G10": 0.004 + 0.001 * (i % 5)} for i in range(1000)]
        for be in ("python", "rust"):
            try:
                g = G.GridV2X(backend=be)
            except RuntimeError:
                out[be] = None
                continue
            ts = []
            pc = time.perf_counter_ns
            for k in range(n):
                t0 = pc(); g.step(xs[k % 1000]); ts.append(pc() - t0)
            out[be] = dict(p50_us=pct(ts, .5) / 1000, p99_us=pct(ts, .99) / 1000, n=n)
    except Exception as e:  # noqa
        out["error"] = repr(e)
    return out


def evaluate(rows, args):
    res = {"rule": RULE}
    n = len(rows)
    res["n_rows"] = n
    if n < 2:
        res["decision"] = "INSUFFICIENT_DATA"
        res["reasons"] = ["nur %d Zeilen" % n]
        return res
    hours = (rows[-1]["ts"] - rows[0]["ts"]) / 3600.0
    res["span_hours"] = hours
    res["agreement"] = agreement(rows)
    Wl = [r["ab"] for r in rows]
    Wm = [r["main"] for r in rows]
    ev = lm.events(rows)
    n_ev = sum(1 for e in ev if e[2] == "up")
    res["onset_events"] = n_ev
    res["lane"] = lm.score(rows, Wl)
    res["main"] = lm.score(rows, Wm)
    if n >= 80:
        res["paired_S_lane_over_main"] = paired_ratio(rows, Wl, Wm)
        res["variants_replay"] = {}
        Ws = {}
        for v in ("base", "v2x", "v2xd"):
            Ws[v] = lm.run_winners(rows, lambda v=v: engines.make(v))
            res["variants_replay"][v] = lm.score(rows, Ws[v])
        res["paired_S_v2xd_over_v2x"] = paired_ratio(rows, Ws["v2xd"], Ws["v2x"])
        res["paired_S_v2xd_over_base"] = paired_ratio(rows, Ws["v2xd"], Ws["base"])
    us = [r["us"] for r in rows if r["us"] is not None]
    res["step_us_lane"] = dict(n=len(us), p50=pct(us, .5), p99=pct(us, .99), max=max(us) if us else None)
    if "--no-bench" not in args:
        res["microbench_python_vs_rust"] = microbench()
    # ---- Entscheidung ----
    R = RULE
    reasons, fail = [], []
    d0 = hours >= R["min_hours"] and n >= R["min_rows"] and n_ev >= R["min_events"]
    if not d0:
        reasons.append("D0 Datenmenge: %.1f h (min %.0f), %d Zeilen (min %d), %d Ereignisse (min %d)" % (hours, R["min_hours"], n, R["min_rows"], n_ev, R["min_events"]))
        res["decision"] = "INSUFFICIENT_DATA"
        res["reasons"] = reasons
        return res
    p99 = res["step_us_lane"]["p99"]
    if p99 is None or p99 > R["max_p99_us"]:
        fail.append("D1 p99 Schrittzeit %s us > %.0f" % (p99, R["max_p99_us"]))
    L, M = res["lane"], res["main"]
    if L["R"] < M["R"] + R["min_recall_delta"]:
        fail.append("D2a Recall Lane %.3f < Haupt %.3f" % (L["R"], M["R"]))
    if L["P"] < M["P"] - R["max_prec_drop"]:
        fail.append("D2b Praezision Lane %.3f < Haupt %.3f - %.2f" % (L["P"], M["P"], R["max_prec_drop"]))
    pr = res["paired_S_lane_over_main"]
    if not (L["S"] >= M["S"] and pr["p_gt1"] >= R["min_ratio_prob"]):
        fail.append("D2c S Lane %.2f vs Haupt %.2f, P(Verhaeltnis>1)=%.2f (min %.2f)" % (L["S"], M["S"], pr["p_gt1"], R["min_ratio_prob"]))
    ratio = L["alarms_per_hour"] / max(1e-9, M["alarms_per_hour"])
    lo_b, hi_b = R["alarm_rate_band"]
    if not (lo_b <= ratio <= hi_b):
        fail.append("D3 Alarme/h Lane/Haupt = %.2f ausserhalb [%.1f, %.1f]" % (ratio, lo_b, hi_b))
    gap = abs(res["agreement"]["abstain_lane"] - res["agreement"]["abstain_main"])
    if gap > R["max_abstain_gap"]:
        fail.append("D4 Abstain-Anteile weichen um %.3f ab (max %.2f)" % (gap, R["max_abstain_gap"]))
    pv = res.get("paired_S_v2xd_over_v2x")
    res["engine_hint"] = "v2xd" if pv and pv["p_gt1"] >= R["min_ratio_prob"] and res["variants_replay"]["v2xd"]["S"] >= res["variants_replay"]["v2x"]["S"] else "v2x"
    if fail:
        res["decision"] = "KEEP_SHADOW"
        res["reasons"] = fail
    else:
        res["decision"] = "ACTIVATE_CANDIDATE"
        res["reasons"] = ["D0..D4 erfuellt; Aufsicht entscheidet (Reihenfolge: x-Lane, dann Hauptlane; Rueckweg umschalten.py rollback)"]
    return res


def show(res):
    print("== A/B-Lane Auswertung (Metrik-Hash live_metric: %s)" % lm.metric_hash())
    print("Zeilen: %d  Spanne: %s h  Onset-Ereignisse: %s" % (res["n_rows"], "%.1f" % res["span_hours"] if "span_hours" in res else "-", res.get("onset_events", "-")))
    if "agreement" in res:
        a = res["agreement"]
        print("Uebereinstimmung Lane=Haupt: %.3f (CI %.3f-%.3f) | beide Abstain %d, gleicher Gewinner %d, anderer Gewinner %d, nur Lane %d, nur Haupt %d | Jaccard Alarmzeilen %s" % (
            a["agree_rate"], a["agree_ci"][0], a["agree_ci"][1], a["both_abstain"], a["same_winner"], a["different_winner"], a["only_lane"], a["only_main"],
            "%.3f" % a["jaccard_alarm_rows"] if a["jaccard_alarm_rows"] is not None else "-"))
        print("Abstain-Anteil: Lane %.3f, Haupt %.3f" % (a["abstain_lane"], a["abstain_main"]))
    for k in ("lane", "main"):
        if k in res:
            s = res[k]
            print("%-5s S=%.2f R=%.3f P=%.3f FA=%d Flicker/100=%.2f Alarme/h=%.2f Alarme/100Zeilen=%.2f" % (k, s["S"], s["R"], s["P"], s["fa"], s["X"], s["alarms_per_hour"], s["alarms_per100"]))
    for k in ("paired_S_lane_over_main", "paired_S_v2xd_over_v2x", "paired_S_v2xd_over_base"):
        if k in res:
            p = res[k]
            print("%s: Median %.2f CI95 [%.2f, %.2f] P(>1)=%.2f" % (k, p["median"], p["lo"], p["hi"], p["p_gt1"]))
    for v, s in res.get("variants_replay", {}).items():
        print("replay %-5s S=%.2f R=%.3f P=%.3f FA=%d Alarme/h=%.2f" % (v, s["S"], s["R"], s["P"], s["fa"], s["alarms_per_hour"]))
    u = res.get("step_us_lane")
    if u:
        print("step_us Lane: n=%d p50=%s p99=%s max=%s" % (u["n"], u["p50"], u["p99"], u["max"]))
    if "microbench_python_vs_rust" in res:
        print("Mikrobench (Gast-Modul, 100k Schritte): %s" % json.dumps(res["microbench_python_vs_rust"]))
    print("ENTSCHEIDUNG: %s%s" % (res["decision"], "  (Engine-Hinweis: %s)" % res["engine_hint"] if "engine_hint" in res else ""))
    for r in res["reasons"]:
        print("  - " + r)


def selftest():
    """Lane = v2x auf live_snapshot.tsv (gleiche Signale), 'Haupt' = alte Hauptlane-Gewinner aus der Snapshot-Spalte. Prueft Pfade + Regel (unabhaengig von Datenlage)."""
    import tempfile
    snap = lm.load()
    rawl = [l.rstrip("\n").split("\t") for l in open(lm.SNAP)][1:]
    e = engines.make("v2x")
    lines = []
    lane_variant = os.environ.get("AB_SELFTEST_LANE", "v2x")  # 'v2xd' -> prueft den Pfad ACTIVATE_CANDIDATE gegen die alte Hauptlane
    e = engines.make(lane_variant)
    for r, raw in zip(snap, rawl):
        w = e.step(r["x"])
        sig = json.dumps({"G%d" % (i + 1): v for i, v in enumerate(r["x"]) if v})
        lines.append("\t".join([raw[0], raw[1], raw[2], CELLS[w] if w >= 0 else "", str(int(w < 0)), "0", "5", sig, raw[3], str(int(raw[3] == "")), "40.0"]))
    f = tempfile.NamedTemporaryFile("w", suffix=".tsv", delete=False)
    f.write("\n".join(lines)); f.close()
    res = evaluate(fetch(["--tsv", f.name]), ["--no-bench"])
    show(res)
    assert res["n_rows"] == 4999 and res["decision"] in ("KEEP_SHADOW", "ACTIVATE_CANDIDATE"), res["decision"]
    if lane_variant == "v2x":
        assert res["decision"] == "KEEP_SHADOW"
    else:
        assert res["decision"] == "ACTIVATE_CANDIDATE", res["decision"]
    # zu wenig Daten
    small = evaluate(fetch(["--tsv", f.name, "--since", str(snap[-60]["ts"])]), ["--no-bench"])
    assert small["decision"] == "INSUFFICIENT_DATA", small["decision"]
    os.unlink(f.name)
    print("selftest PASS")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["selftest"]:
        selftest()
        sys.exit(0)
    rows = fetch(a)
    res = evaluate(rows, a)
    show(res)
    if "--json" in a:
        json.dump(res, open(a[a.index("--json") + 1], "w"), indent=1, default=str)
