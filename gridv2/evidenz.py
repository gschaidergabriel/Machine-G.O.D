#!/usr/bin/env python3
"""gridv2/evidenz.py -- GRIDV2c: belastbare Evidenz fuer GridV2X v2xd bei wenig echten Daten (Paket mgd72-gridv2c). Vorab registriert (Hash in
docs/72h/GRIDV2.md Abschnitt GRIDV2c VOR den Laeufen). NUR LESEN auf echten Daten (live_snapshot.tsv), schreibt nur evidenz_results*.json / evidenz_report*.txt.

usage: evidenz.py hash                   (Hash dieser Datei = Registrierung)
       evidenz.py run [real|inject|stress|all]   (EV_SMOKE=1: winziger Rauchtest, andere Ausgabedateien, KEINE Evidenz)
Teile:
 (1) real   : gepaarter stationaerer Block-Bootstrap (Politis&Romano 1994) fuer dS = S_a/S_b auf den 5001 echten Zeilen (live_metric, Hash 4e16492e0fcbb832
              eingefroren), Blocklaengen 16/32/64/128/256 (Primaer: 64), Ereignis-Cluster (Einzelverkettung ueber Zeitabstand), exakter McNemar je Cluster.
 (2) inject : semisynthetische Injektion realer Ereignisformen (Amplitude/Dauer/Rueckkehr) in reale ereignisfreie Rauschsegmente; Entwicklung = 1. Haelfte,
              Test = 2. Haelfte (Formen UND Rauschen zeitlich strikt getrennt); vorab festgelegte Seeds. Gewertet wird mit der eingefrorenen Live-Metrik.
 (3) stress : synthetische Pflicht-Stresstests (Drift, Lastsprung perm/transient, Gleichtakt 2/5/10, dt-Jitter +-10/30/50 % + Aussetzer, Rueckkehr 1..12 Schritte,
              Ueberlagerung, Varianzspruenge, Heavy Tails, Dauerrauschen, Cold Start), inkl. zeitbasierter Variante v2xd_t (ret_time_s=720 s).
Varianten: base, v2x, v2xd (= v2xd, unveraendert!) und v2xd_t (nur Option). KEINE Parameteraenderung an v2xd. Mehrfachtest-Korrektur Holm je Familie.
Alle Ergebnisse werden berichtet (WIN/NULL/HARM), auch negative."""
import bisect, hashlib, json, math, os, random, sys, time
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import engines
import live_metric as lm

SMOKE = bool(os.environ.get("EV_SMOKE"))
# ------------------------------------------------------------------ VORAB REGISTRIERT (nicht nach Ansicht der Ergebnisse aendern)
PRE = dict(
    engines=["base", "v2x", "v2xd", "v2xd_t"],
    ret_time_s=720.0,                      # 4 x 180 s (Median-dt der echten Zeilen 181.5 s)
    live_metric_hash="4e16492e0fcbb832",
    bs_seed=20261213, B=2000,
    block_lengths=[16, 32, 64, 128, 256], primary_L=64,
    real_comparisons=[["v2xd", "base"], ["v2xd", "v2x"], ["v2x", "base"]],
    cluster_gaps_s=[60, 300, 900, 3600], primary_cluster_gap_s=900, cluster_fa_after_rows=12,
    mcnemar_alpha=0.05, mcnemar_power=0.8,
    inject_dev_seeds=list(range(7001, 7021)), inject_test_seeds=list(range(8001, 8041)), inject_T=1500, inject_dt_cap_mult=3.0,
    inject_comparisons=[["v2xd", "base"], ["v2xd", "v2x"], ["v2xd_t", "v2xd"]],
    stress_seeds=list(range(5001, 5041)), stress_T=2000, dt0=180.0,
    stress_comparisons=[["v2xd", "base"], ["v2xd", "v2x"], ["v2xd_t", "v2xd"]],
    alpha=0.05,
)
if SMOKE:
    PRE = dict(PRE, B=60, inject_dev_seeds=[7001], inject_test_seeds=[8001, 8002], inject_T=400, stress_seeds=[5001, 5002], stress_T=500, block_lengths=[16, 64])
NC = 10
OUT = os.path.join(HERE, "evidenz_results%s.json" % ("_smoke" if SMOKE else ""))
REP = os.path.join(HERE, "evidenz_report%s.txt" % ("_smoke" if SMOKE else ""))
LINES = []


def say(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    LINES.append(s)


# ------------------------------------------------------------------ allgemeine Helfer
def run_engine(name, xs, ts=None):
    """xs: Liste 10er-Vektoren (oder None), ts: Zeiten in s (oder None). -> Gewinnerliste (Zelle oder -1)."""
    e = engines.make(name)
    out = []
    for k, x in enumerate(xs):
        if x is None:
            e.step(None)
            out.append(-1)
        else:
            w = e.step(x, None if ts is None else ts[k])
            out.append(w if isinstance(w, int) else -1)
    return out


def holm(ps):
    """Holm-Bonferroni; ps Liste -> angepasste p (gleiche Reihenfolge)."""
    n = len(ps)
    order = sorted(range(n), key=lambda i: ps[i])
    adj = [0.0] * n
    run = 0.0
    for r, i in enumerate(order):
        run = max(run, min(1.0, (n - r) * ps[i]))
        adj[i] = run
    return adj


def pct(v, q):
    v = sorted(v)
    if not v:
        return None
    k = (len(v) - 1) * q
    f = int(math.floor(k))
    c = min(f + 1, len(v) - 1)
    return v[f] + (v[c] - v[f]) * (k - f)


def two_sided_p(delta_samples, point):
    d = np.asarray(delta_samples)
    B = len(d)
    lo = (np.sum(d <= 0) + 1) / (B + 1)
    hi = (np.sum(d >= 0) + 1) / (B + 1)
    return float(min(1.0, 2 * min(lo, hi)))


def verdict(adj_p, diff, better_is_higher):
    if adj_p < PRE["alpha"] and diff != 0:
        good = (diff > 0) == better_is_higher
        return "WIN" if good else "HARM"
    return "NULL"


# ------------------------------------------------------------------ Zerlegung der Live-Metrik in Zeilenbeitraege (fuer Block-Bootstrap)
def decomp(rows, W):
    """Pro Zeile: ev (Onset), tp (Treffer bei t0), fa, tr (Flicker) -- exakt die Logik von live_metric.score (wird geprueft)."""
    n = len(rows)
    ev = lm.events(rows)
    ups = [(t, c) for t, c, k in ev if k == "up"]
    downs = {(t, c) for t, c, k in ev if k == "down"}
    credited, ok_rows = set(), set()
    evr = np.zeros(n); tpr = np.zeros(n); far = np.zeros(n); trr = np.zeros(n)
    for t0, c in ups:
        evr[t0] += 1
        for t in (t0, t0 + 1):
            if t < n and W[t] == c:
                if t0 not in credited:
                    credited.add(t0); tpr[t0] += 1
                ok_rows.add(t)
    neutral = set(ok_rows)
    for t, c in downs:
        if W[t] == c:
            neutral.add(t)
    for t in range(n):
        if W[t] >= 0 and t not in neutral:
            far[t] = 1
    for t in range(1, n):
        if W[t] >= 0 and W[t - 1] >= 0 and W[t] != W[t - 1]:
            trr[t] += 1
    for t in range(2, n):
        if W[t] >= 0 and W[t - 1] < 0 and W[t - 2] == W[t] and t not in neutral:
            trr[t] += 1
    return dict(ev=evr, tp=tpr, fa=far, tr=trr, ups=ups)


def S_from_sums(ev, tp, fa, tr, n):
    R = tp / np.maximum(1, ev)
    den = tp + fa
    P = np.where(den > 0, tp / np.maximum(den, 1), 0.0)
    X = 100.0 * tr / max(1, n - 1)
    err = (1 - R) + (1 - P) + X / (1 + X)
    return 1.0 / np.maximum(err, 1e-3), err, R, P


def sb_index_chunks(n, L, B, rng, chunk=250):
    """Stationaerer Bootstrap (Politis&Romano): B Resamples der Laenge n; Blocklaenge ~ Geometrisch(1/L); zirkulaer."""
    done = 0
    while done < B:
        b = min(chunk, B - done)
        new = rng.random((b, n)) < (1.0 / L)
        new[:, 0] = True
        starts = rng.integers(0, n, (b, n))
        grp = np.cumsum(new, axis=1) - 1
        pos = np.arange(n)[None, :]
        gstart = np.maximum.accumulate(np.where(new, pos, 0), axis=1)
        sval = np.take_along_axis(np.where(new, starts, 0), gstart, axis=1)
        yield (sval + (pos - gstart)) % n
        done += b


def mcnemar_exact(b, c):
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * p)


def n_required(psi, delta, alpha=0.05, power=0.8):
    """Gepaarte Binaerzielgroesse (McNemar, Approximation Connor 1987): Paare fuer Effekt delta (= P(b)-P(c)) bei Diskordanzanteil psi."""
    if delta <= 0:
        return None
    from statistics import NormalDist
    z = NormalDist().inv_cdf
    za, zb = z(1 - alpha / 2), z(power)
    return int(math.ceil(((za * math.sqrt(psi) + zb * math.sqrt(max(psi - delta * delta, 0.0))) / delta) ** 2))


# ------------------------------------------------------------------ (1) echte Daten
def part_real():
    say("=" * 100)
    say("TEIL 1: echte Daten -- gepaarter stationaerer Block-Bootstrap, Cluster, McNemar")
    assert lm.metric_hash() == PRE["live_metric_hash"], "live_metric Hash geaendert"
    rows = lm.load()
    n = len(rows)
    ts = [r["ts"] for r in rows]
    xs = [r["x"] for r in rows]
    Ws = {nm: run_engine(nm, xs, ts if nm == "v2xd_t" else None) for nm in PRE["engines"]}
    dec = {nm: decomp(rows, Ws[nm]) for nm in Ws}
    res = dict(n=n, engines={})
    for nm in Ws:
        d = dec[nm]
        full = lm.score(rows, Ws[nm])
        S, err, R, P = S_from_sums(d["ev"].sum(), d["tp"].sum(), d["fa"].sum(), d["tr"].sum(), n)
        assert abs(float(S) - full["S"]) < 1e-9 * max(1, full["S"]), (nm, S, full["S"])  # Zerlegung == eingefrorene Metrik
        res["engines"][nm] = dict(S=full["S"], R=full["R"], P=full["P"], tp=full["tp"], fa=full["fa"], events=full["events"], alarms=full["alarms"])
        say("%-7s S=%.3f R=%.3f (%d/%d) P=%.3f FA=%d alarme=%d   [Zerlegung == live_metric.score: OK]" % (nm, full["S"], full["R"], full["tp"], full["events"], full["P"], full["fa"], full["alarms"]))
    # ---- Bootstrap
    rng = np.random.default_rng(PRE["bs_seed"])
    arrs = {nm: np.stack([dec[nm]["ev"], dec[nm]["tp"], dec[nm]["fa"], dec[nm]["tr"]]) for nm in Ws}   # (4,n)
    res["bootstrap"] = {}
    prim_ps = {}
    for L in PRE["block_lengths"]:
        samp = {nm: [] for nm in Ws}
        for idx in sb_index_chunks(n, L, PRE["B"], rng):
            for nm in Ws:
                a = arrs[nm]
                sums = [a[k][idx].sum(axis=1) for k in range(4)]
                samp[nm].append(np.stack(S_from_sums(sums[0], sums[1], sums[2], sums[3], n)[:2]))   # (2,b): S, err
        samp = {nm: np.concatenate(v, axis=1) for nm, v in samp.items()}
        res["bootstrap"][L] = {}
        for a_, b_ in PRE["real_comparisons"]:
            lr = np.log(samp[a_][0] / samp[b_][0])
            de = samp[a_][1] - samp[b_][1]
            p = two_sided_p(lr, 0.0)
            point = dict(logratio=float(math.log(res["engines"][a_]["S"] / res["engines"][b_]["S"])))
            r = dict(ratio_point=math.exp(point["logratio"]), ratio_median=float(np.exp(np.median(lr))), ratio_ci95=[float(np.exp(np.quantile(lr, .025))), float(np.exp(np.quantile(lr, .975)))],
                     p_better=float(np.mean(lr > 0)), dErr_point=res["engines"][a_]["S"] and (1 / res["engines"][a_]["S"] - 1 / res["engines"][b_]["S"]),
                     dErr_ci95=[float(np.quantile(de, .025)), float(np.quantile(de, .975))], p_two_sided=p)
            res["bootstrap"][L]["%s/%s" % (a_, b_)] = r
            if L == PRE["primary_L"]:
                prim_ps["%s/%s" % (a_, b_)] = p
    adj = dict(zip(prim_ps, holm(list(prim_ps.values()))))
    say("")
    say("Block-Bootstrap S_a/S_b (B=%d, stationaer, geometrische Blocklaenge L; zweiseitiges p auf log-Verhaeltnis; Holm ueber %d Vergleiche bei L=%d)" % (PRE["B"], len(prim_ps), PRE["primary_L"]))
    say("%-12s %5s %9s %9s  %-18s %8s %9s  %s" % ("Vergleich", "L", "Punkt", "Median", "CI95", "P(a>b)", "dErr CI95", "p / Holm-p (nur Primaer-L)"))
    for L in PRE["block_lengths"]:
        for k, r in res["bootstrap"][L].items():
            tail = ""
            if L == PRE["primary_L"]:
                tail = "p=%.4f  Holm-p=%.4f  -> %s" % (r["p_two_sided"], adj[k], verdict(adj[k], r["ratio_point"] - 1, True))
                r["holm_p"] = adj[k]
            say("%-12s %5d %9.2f %9.2f  [%6.2f,%8.2f]  %8.3f [%6.3f,%6.3f]  %s" % (k, L, r["ratio_point"], r["ratio_median"], r["ratio_ci95"][0], r["ratio_ci95"][1], r["p_better"], r["dErr_ci95"][0], r["dErr_ci95"][1], tail))
    # ---- Cluster
    ups = dec["base"]["ups"]
    say("")
    say("Ereignis-Cluster (Onsets; Einzelverkettung: Abstand zum VORHERIGEN Onset <= Schwelle in s => gleicher Cluster)")
    res["clusters"] = {}
    for g in PRE["cluster_gaps_s"]:
        cl = [[ups[0][0]]]
        for (t_prev, _), (t, _c) in zip(ups, ups[1:]):
            if ts[t] - ts[t_prev] <= g:
                cl[-1].append(t)
            else:
                cl.append([t])
        sizes = [len(c) for c in cl]
        res["clusters"][g] = dict(n_onsets=len(ups), n_clusters=len(cl), max_size=max(sizes), singletons=sum(1 for s in sizes if s == 1))
        say("  Luecke %5d s: %3d Onsets -> %3d unabhaengige Cluster (Einzelereignisse %d, groesster Cluster %d)" % (g, len(ups), len(cl), res["clusters"][g]["singletons"], max(sizes)))
    g = PRE["primary_cluster_gap_s"]
    cl = [[ups[0][0]]]
    for (t_prev, _), (t, _c) in zip(ups, ups[1:]):
        (cl[-1].append(t) if ts[t] - ts[t_prev] <= g else cl.append([t]))
    out = {}
    for nm in Ws:
        d = dec[nm]
        hit, clean = [], []
        for c in cl:
            all_hit = all(d["tp"][t] > 0 for t in c)
            lo, hi = c[0] - 1, c[-1] + PRE["cluster_fa_after_rows"]
            fa_in = bool(d["fa"][max(lo, 0):hi + 1].sum() > 0)
            hit.append(all_hit)
            clean.append(all_hit and not fa_in)
        out[nm] = dict(hit=hit, clean=clean)
    res["cluster_primary"] = dict(gap_s=g, n_clusters=len(cl), engines={nm: dict(hit_all=int(sum(o["hit"])), clean=int(sum(o["clean"]))) for nm, o in out.items()})
    say("")
    say("Cluster-Ebene (Primaerluecke %d s, %d Cluster): 'treffer' = ALLE Onsets des Clusters getroffen; 'sauber' = treffer UND kein Fehlalarm im Fenster [Beginn-1, Ende+%d Zeilen]" % (g, len(cl), PRE["cluster_fa_after_rows"]))
    for nm in Ws:
        say("  %-7s treffer %3d/%d  sauber %3d/%d" % (nm, sum(out[nm]["hit"]), len(cl), sum(out[nm]["clean"]), len(cl)))
    pm = []
    res["mcnemar"] = {}
    for key in ("hit", "clean"):
        for a_, b_ in PRE["real_comparisons"]:
            ba = sum(1 for x, y in zip(out[a_][key], out[b_][key]) if x and not y)
            ca = sum(1 for x, y in zip(out[a_][key], out[b_][key]) if y and not x)
            p = mcnemar_exact(ba, ca)
            N = len(cl)
            psi, delta = (ba + ca) / N, (ba - ca) / N
            nreq = n_required(psi, delta, PRE["mcnemar_alpha"] / 2, PRE["mcnemar_power"])
            res["mcnemar"]["%s:%s/%s" % (key, a_, b_)] = dict(a_only=ba, b_only=ca, p=p, psi=psi, delta=delta, n_required_clusters=nreq)
            pm.append((key, a_, b_, ba, ca, p, psi, delta, nreq))
    adjm = holm([x[5] for x in pm])
    say("  McNemar exakt (gepaart je Cluster; Holm ueber %d Tests); n_req = benoetigte Cluster fuer 80%% Power bei alpha 0.05/2 (Connor-Naeherung mit dem beobachteten Diskordanzanteil/Effekt)" % len(pm))
    for x, ap in zip(pm, adjm):
        res["mcnemar"]["%s:%s/%s" % (x[0], x[1], x[2])]["holm_p"] = ap
        say("   %-5s %-6s gegen %-6s: nur a %2d, nur b %2d, diskordant %.2f, Effekt %+.3f, p=%.4f Holm-p=%.4f, n_req=%s -> %s" % (x[0], x[1], x[2], x[3], x[4], x[6], x[7], x[5], ap, x[8], verdict(ap, x[3] - x[4], True)))
    return res


# ------------------------------------------------------------------ (2) semisynthetische Injektion
def shapes_and_noise(rows, lo, hi):
    ev = [(t, c, k) for t, c, k in lm.events(rows) if lo <= t < hi]
    ups = [(t, c) for t, c, k in ev if k == "up"]
    shapes = []
    for t0, c in ups:
        if t0 < 1:
            continue
        base = rows[t0 - 1]["x"][c]
        amp = rows[t0]["x"][c] - base
        traj, k = [], 0
        while t0 + k < len(rows) and k < 30:
            d = rows[t0 + k]["x"][c] - base
            traj.append(d)
            if k >= 1 and d < 0.5 * amp:
                break
            k += 1
        shapes.append(dict(cell=c, amp=amp, traj=traj, dur=len(traj) - 1, t0=t0))
    bad = set()
    for t, c, k in lm.events(rows):
        for j in range(t - 3, t + 4):
            bad.add(j)
    pool = [t for t in range(lo, hi) if t not in bad and rows[t]["x"][5] == 0.0 and t + 1 < len(rows)]
    runs, cur = [], []
    for t in pool:
        if cur and t == cur[-1] + 1:
            cur.append(t)
        else:
            if cur:
                runs.append(cur)
            cur = [t]
    if cur:
        runs.append(cur)
    gaps = [b[0] - a[0] for a, b in zip(ups, ups[1:])]
    return shapes, runs, gaps


def build_inject_stream(seed, T, shapes, runs, gaps, dt_cap, rows):
    rng = random.Random("inject-%d" % seed)
    allrows = [t for r in runs for t in r]
    xs, dts = [], []
    while len(xs) < T:
        r = rng.choice(runs) if rng.random() < 0.5 else None     # Haelfte der Bloecke gleichverteilt ueber Laeufe, Haelfte gewichtet nach Laenge
        if r is None:
            t = rng.choice(allrows)
            r = next(rr for rr in runs if rr[0] <= t <= rr[-1])
            start = r.index(t)
        else:
            start = rng.randrange(len(r))
        L = max(1, int(rng.expovariate(1 / 30.0)))
        for t in r[start:start + L]:
            xs.append(list(rows[t]["x"]))
            dts.append(min(rows[t + 1]["ts"] - rows[t]["ts"], dt_cap))
            if len(xs) >= T:
                break
    ts, t = [], 0.0
    for d in dts:
        ts.append(t)
        t += d
    t = int(rng.choice(gaps[:50]) if gaps else 20) // 2 + 5
    inj = []
    while t < T - 2:
        sh = rng.choice(shapes)
        c = sh["cell"]
        for k, d in enumerate(sh["traj"]):
            if t + k < T:
                xs[t + k][c] = max(0.0, min(1.0, xs[t + k][c] + d))
        inj.append((t, c, sh["dur"]))
        t += max(1, rng.choice(gaps))
    return xs, ts, inj


def part_inject():
    say("")
    say("=" * 100)
    say("TEIL 2: semisynthetische Injektion realer Ereignisformen in reale ereignisfreie Rauschsegmente")
    rows = lm.load()
    n = len(rows)
    half = n // 2
    dt_all = sorted(rows[i + 1]["ts"] - rows[i]["ts"] for i in range(n - 1))
    dt_cap = PRE["inject_dt_cap_mult"] * dt_all[len(dt_all) // 2]
    parts = {"dev": (0, half, PRE["inject_dev_seeds"]), "test": (half, n, PRE["inject_test_seeds"])}
    res = {}
    for name, (lo, hi, seeds) in parts.items():
        shapes, runs, gaps = shapes_and_noise(rows, lo, hi)
        say("")
        say("--- %s: Zeilen %d..%d | %d reale Formen (Dauer Median %s, Amplitude Median %.2f, Zelle G6: %d, G10: %d) | %d ereignisfreie Rauschzeilen in %d Laeufen | %d reale Luecken (Median %s Zeilen) | %d Seeds"
            % (name, lo, hi, len(shapes), sorted(s["dur"] for s in shapes)[len(shapes) // 2], sorted(s["amp"] for s in shapes)[len(shapes) // 2], sum(1 for s in shapes if s["cell"] == 5),
               sum(1 for s in shapes if s["cell"] == 9), sum(len(r) for r in runs), len(runs), len(gaps), sorted(gaps)[len(gaps) // 2], len(seeds)))
        per = {nm: [] for nm in PRE["engines"]}
        lat = {nm: [] for nm in PRE["engines"]}
        late = {nm: 0 for nm in PRE["engines"]}
        for sd in seeds:
            xs, ts, inj = build_inject_stream(sd, PRE["inject_T"], shapes, runs, gaps, dt_cap, rows)
            prow = [dict(x=x, ts=t, ses="inj", ntool=None, id=i) for i, (x, t) in enumerate(zip(xs, ts))]
            ups = [(t, c) for t, c, k in lm.events(prow) if k == "up"]
            for nm in PRE["engines"]:
                W = run_engine(nm, xs, ts if nm == "v2xd_t" else None)
                s = lm.score(prow, W)
                s["trans"] = s["X"] * (s["rows"] - 1) / 100.0
                s["span_h"] = (ts[-1] - ts[0]) / 3600.0
                per[nm].append(s)
                for t0, c in ups:
                    d = None
                    for t in (t0, t0 + 1):
                        if t < len(W) and W[t] == c:
                            d = ts[t] - ts[t0]
                            break
                    if d is not None:
                        lat[nm].append(d)
                    elif any(t < len(W) and W[t] == c for t in range(t0 + 2, t0 + 6)):
                        late[nm] += 1
        res[name] = dict(per=per, lat=lat)
        pooled = {}
        for nm in per:
            tot = {k: sum(s[k] for s in per[nm]) for k in ("events", "tp", "fa", "trans", "rows", "span_h", "alarms")}
            S, err, R, P = S_from_sums(tot["events"], tot["tp"], tot["fa"], tot["trans"], tot["rows"])
            pooled[nm] = dict(S=float(S), R=float(R), P=float(P), fa=tot["fa"], tp=tot["tp"], ev=tot["events"], fa_h=tot["fa"] / tot["span_h"], alarms_h=tot["alarms"] / tot["span_h"],
                              lat_p50=pct(lat[nm], .5), lat_p95=pct(lat[nm], .95), late=late[nm])
            say("  %-7s S=%7.2f R=%.3f (%d/%d) P=%.3f FA=%d (%.2f/h) alarme/h=%.2f latenz p50/p95=%s/%s s, spaete Treffer (t0+2..5, nicht gewertet)=%d"
                % (nm, pooled[nm]["S"], pooled[nm]["R"], tot["tp"], tot["events"], pooled[nm]["P"], tot["fa"], pooled[nm]["fa_h"], pooled[nm]["alarms_h"], pooled[nm]["lat_p50"], pooled[nm]["lat_p95"], late[nm]))
        res[name]["pooled"] = pooled
    # gepaarter Seed-Bootstrap auf TEST (Primaer); dev nur zur Sichtung
    rng = np.random.default_rng(PRE["bs_seed"] + 1)
    res["tests"] = {}
    for name in ("test", "dev"):
        per = res[name]["per"]
        ns = len(next(iter(per.values())))
        B = PRE["B"]
        idx = rng.integers(0, ns, (B, ns))
        arr = {nm: {k: np.array([s[k] for s in per[nm]], float) for k in ("events", "tp", "fa", "trans", "rows", "span_h")} for nm in per}
        tests = []
        for a_, b_ in PRE["inject_comparisons"]:
            def stat(nm):
                A = arr[nm]
                sm = {k: A[k][idx].sum(axis=1) for k in A}
                S, err, R, P = S_from_sums(sm["events"], sm["tp"], sm["fa"], sm["trans"], int(A["rows"][0]) * ns)
                return S, R, sm["fa"] / sm["span_h"]
            Sa, Ra, Fa = stat(a_)
            Sb, Rb, Fb = stat(b_)
            pa, pb_ = res[name]["pooled"][a_], res[name]["pooled"][b_]
            for met, da, pa_pt, better_high in (("S_ratio", np.log(Sa / Sb), math.log(pa["S"] / pb_["S"]), True), ("recall", Ra - Rb, pa["R"] - pb_["R"], True), ("fa_per_h", Fa - Fb, pa["fa_h"] - pb_["fa_h"], False)):
                pv = two_sided_p(da, 0.0)
                tests.append(dict(cmp="%s/%s" % (a_, b_), metric=met, point=pa_pt, ci95=[float(np.quantile(da, .025)), float(np.quantile(da, .975))], p=pv, better_high=better_high))
        adj = holm([t["p"] for t in tests])
        for t, ap in zip(tests, adj):
            t["holm_p"] = ap
            t["verdict"] = verdict(ap, t["point"], t["better_high"])
        res["tests"][name] = tests
        say("")
        say("--- Gepaarter Seed-Bootstrap (%s%s; Holm ueber %d Tests; S_ratio als log-Verhaeltnis, Punkt in Klammer = exp)" % (name, " = PRIMAER/konfirmatorisch" if name == "test" else " = nur Entwicklung (v2xd-Parameter stammen aus der 1. Haelfte: nicht unabhaengig)", len(tests)))
        for t in tests:
            pt = math.exp(t["point"]) if t["metric"] == "S_ratio" else t["point"]
            ci = [math.exp(x) for x in t["ci95"]] if t["metric"] == "S_ratio" else t["ci95"]
            say("  %-14s %-8s Punkt %9.3f CI95 [%8.3f,%8.3f] p=%.4f Holm-p=%.4f -> %s" % (t["cmp"], t["metric"], pt, ci[0], ci[1], t["p"], t["holm_p"], t["verdict"]))
    # Rohdaten kompakt: nur pooled
    return dict(dev=dict(pooled=res["dev"]["pooled"]), test=dict(pooled=res["test"]["pooled"]), tests=res["tests"])


# ------------------------------------------------------------------ (3) Stresstests
def gen_stress(spec, seed):
    """-> xs (Liste 10er-Vektoren), ts (Zeit s), evs (Wahrheit: dict(cells, t_on, t_off)). Zeitbasiert: Ereignisdauer in Sekunden."""
    rng = random.Random("%s-%d" % (spec["name"], seed))
    T, dt0 = spec["T"], PRE["dt0"]
    sig_lo, sig_hi = spec.get("sigma", (0.01, 0.05))
    level = [rng.uniform(0.15, 0.7) for _ in range(NC)]
    sig = [math.exp(rng.uniform(math.log(sig_lo), math.log(sig_hi))) for _ in range(NC)]
    dsl = spec.get("drift", 0.0)
    dsign = [rng.choice((-1, 1)) for _ in range(NC)]
    kind = spec.get("events")
    evs = []
    if kind:
        t = spec.get("first", 60)
        while t < T - 40:
            if kind in ("pulse", "step", "step_tr", "ret", "common"):
                k = spec.get("k", 1)
                cells = rng.sample(range(NC), k)
                dur = spec["dur"] if kind == "ret" else rng.randint(5, 30) if kind == "step_tr" else rng.randint(*spec.get("dur_rng", (3, 12)))
                if kind == "step":
                    dur = None
                amp = max(rng.uniform(0.2, 0.5), 6 * max(sig[c] for c in cells))
                evs.append(dict(cells=cells, step=t, dur=dur, amp=amp, up=rng.random() < 0.8))
            elif kind == "overlap":
                a, b = rng.sample(range(NC), 2)
                if spec.get("same_cell"):
                    b = a
                amp = max(rng.uniform(0.2, 0.5), 6 * max(sig[a], sig[b]))
                d1 = rng.randint(6, 12)
                evs.append(dict(cells=[a], step=t, dur=d1, amp=amp, up=True))
                evs.append(dict(cells=[b], step=t + spec["gap"], dur=rng.randint(6, 12), amp=max(rng.uniform(0.2, 0.5), 6 * sig[b]), up=True))
            t += rng.randint(40, 80)
    jit, drop = spec.get("jitter", 0.0), spec.get("drop", 0.0)
    vj = spec.get("varjump")  # (factor, length_steps, every)
    heavy = spec.get("heavy")
    xs, ts, truth = [], [], []
    t_act = 0.0
    k_idx = []
    for k in range(T):
        t_act += dt0 * (1 + (rng.uniform(-jit, jit) if jit else 0.0)) if k else 0.0
        keep = not (drop and k > 0 and rng.random() < drop)
        sg_mult = 1.0
        if vj and (k // vj[2]) % 2 == 1 and (k % vj[2]) < vj[1]:
            sg_mult = vj[0]
        v = []
        for i in range(NC):
            if heavy:
                z = rng.gauss(0, 1) / math.sqrt(rng.gammavariate(heavy / 2.0, 2.0 / heavy))  # Student-t(df=heavy)
                z *= math.sqrt((heavy - 2.0) / heavy)    # auf Varianz 1 normiert
            else:
                z = rng.gauss(0, 1)
            val = level[i] + z * sig[i] * sg_mult
            if dsl:
                val += dsign[i] * dsl * k + (0.5 * dsl * 400 * math.sin(k / 80.0 + i) if spec.get("drift_sin") else 0.0)
            v.append(val)
        for e in evs:
            t_on = e["step"] * dt0
            t_off = None if e["dur"] is None else t_on + e["dur"] * dt0
            if t_act >= t_on and (t_off is None or t_act < t_off):
                for c in e["cells"]:
                    up = e["up"] if level[c] + e["amp"] <= 1.0 else False
                    if level[c] - e["amp"] < 0:
                        up = True
                    v[c] += e["amp"] if up else -e["amp"]
        if keep:
            xs.append([0.0 if y < 0 else 1.0 if y > 1 else y for y in v])
            ts.append(t_act)
    truth = [dict(cells=set(e["cells"]), t_on=e["step"] * dt0, t_off=None if e["dur"] is None else (e["step"] + e["dur"]) * dt0) for e in evs]
    return xs, ts, truth


def score_truth(ts, W, truth):
    n = len(ts)
    ok, neutral, lat = set(), set(), []
    nev = tp = 0
    for e in truth:
        t0 = bisect.bisect_left(ts, e["t_on"])
        if t0 + 1 >= n:
            continue
        nev += 1
        hit = False
        for t in (t0, t0 + 1):
            if W[t] in e["cells"]:
                ok.add(t)
                if not hit:
                    hit = True
                    lat.append(ts[t] - e["t_on"])
        tp += hit
        if e["t_off"] is not None:
            t1 = bisect.bisect_left(ts, e["t_off"])
            if t1 < n and W[t1] in e["cells"]:
                neutral.add(t1)
    alarms = [t for t in range(n) if W[t] >= 0]
    fa = sum(1 for t in alarms if t not in ok and t not in neutral)
    return dict(ev=nev, tp=tp, fa=fa, alarms=len(alarms), steps=n, lat=lat)


def stress_specs():
    T = PRE["stress_T"]
    S = []

    def add(name, **kw):
        S.append(dict(name=name, T=kw.pop("T", T), **kw))
    add("noise_ref")
    add("noise_ref_events", events="pulse")
    for d, nm in ((2e-4, "2e-4"), (5e-4, "5e-4"), (1e-3, "1e-3")):
        add("drift_lin_" + nm, drift=d)
    add("drift_lin_5e-4_events", drift=5e-4, events="pulse")
    add("drift_sin", drift=2e-4, drift_sin=True)
    add("step_perm", events="step", first=100)
    add("step_transient", events="step_tr")
    for k in (2, 5, 10):
        add("common_%d" % k, events="common", k=k)
    for j in (0.1, 0.3, 0.5):
        add("jitter_%d" % round(j * 100), events="pulse", jitter=j)
    add("jitter30_drop5", events="pulse", jitter=0.3, drop=0.05)
    add("jitter30_drop20", events="pulse", jitter=0.3, drop=0.20)
    add("jitter50_drop20", events="pulse", jitter=0.5, drop=0.20)
    for d in range(1, 13):
        add("return_%02d" % d, events="ret", dur=d)
    for g in (0, 1, 2, 3):
        add("overlap_gap%d" % g, events="overlap", gap=g)
    add("overlap_samecell_gap2", events="overlap", gap=2, same_cell=True)
    add("varjump_x3", varjump=(3.0, 200, 400))
    add("varjump_x10", varjump=(10.0, 200, 400))
    add("varjump_x3_events", varjump=(3.0, 200, 400), events="pulse")
    add("heavy_t3", heavy=3.0)
    add("heavy_t25", heavy=2.5)
    add("heavy_t3_events", heavy=3.0, events="pulse")
    add("dauer_sigma0.1", T=(20000 if not SMOKE else 800), sigma=(0.1, 0.1), seeds=5)
    add("cold_noise60", T=60)
    add("cold_events", T=150, events="pulse", first=5)
    return S


def part_stress():
    say("")
    say("=" * 100)
    say("TEIL 3: synthetische Pflicht-Stresstests (Seeds %d..%d, T=%d, dt0=%d s; Wahrheit = Ereigniszeiten in Sekunden; Trefferfenster Zeile t0..t0+1 wie live)" % (PRE["stress_seeds"][0], PRE["stress_seeds"][-1], PRE["stress_T"], PRE["dt0"]))
    specs = stress_specs()
    if SMOKE:
        specs = specs[:3] + specs[18:20] + specs[-2:]
    res = {}
    rng = np.random.default_rng(PRE["bs_seed"] + 2)
    allt = []
    t_start = time.time()
    for sp in specs:
        seeds = PRE["stress_seeds"][:sp.get("seeds", len(PRE["stress_seeds"]))]
        per = {nm: [] for nm in PRE["engines"]}
        for sd in seeds:
            xs, ts, truth = gen_stress(sp, sd)
            for nm in PRE["engines"]:
                W = run_engine(nm, xs, ts if nm == "v2xd_t" else None)
                per[nm].append(score_truth(ts, W, truth))
        r = dict(per={nm: [dict(ev=s["ev"], tp=s["tp"], fa=s["fa"], steps=s["steps"], alarms=s["alarms"]) for s in v] for nm, v in per.items()}, lat={nm: [x for s in v for x in s["lat"]] for nm, v in per.items()})
        res[sp["name"]] = r
        line = []
        for nm in PRE["engines"]:
            ev = sum(s["ev"] for s in per[nm]); tp = sum(s["tp"] for s in per[nm]); fa = sum(s["fa"] for s in per[nm]); st = sum(s["steps"] for s in per[nm])
            line.append("%s %s FA/1k=%.2f" % (nm, ("R=%.2f(%d/%d)" % (tp / ev, tp, ev)) if ev else "R=-", 1000.0 * fa / st))
        say("  %-22s %s" % (sp["name"], " | ".join(line)))
    say("  (Rechenzeit Teil 3: %.0f s)" % (time.time() - t_start))
    # Tests
    B = PRE["B"]
    tests = []
    for sp in specs:
        per = res[sp["name"]]["per"]
        ns = len(per["base"])
        idx = rng.integers(0, ns, (B, ns))
        arr = {nm: {k: np.array([s[k] for s in per[nm]], float) for k in ("ev", "tp", "fa", "steps")} for nm in per}
        for a_, b_ in PRE["stress_comparisons"]:
            A, Bb = arr[a_], arr[b_]
            mets = []
            if A["ev"].sum() > 0:
                Ra = A["tp"][idx].sum(1) / np.maximum(1, A["ev"][idx].sum(1)); Rb = Bb["tp"][idx].sum(1) / np.maximum(1, Bb["ev"][idx].sum(1))
                mets.append(("recall", Ra - Rb, A["tp"].sum() / A["ev"].sum() - Bb["tp"].sum() / Bb["ev"].sum(), True))
            Fa = 1000.0 * A["fa"][idx].sum(1) / A["steps"][idx].sum(1); Fb = 1000.0 * Bb["fa"][idx].sum(1) / Bb["steps"][idx].sum(1)
            mets.append(("fa_per_1k", Fa - Fb, 1000.0 * A["fa"].sum() / A["steps"].sum() - 1000.0 * Bb["fa"].sum() / Bb["steps"].sum(), False))
            for met, dd, pt, high in mets:
                pv = 1.0 if (np.all(dd == 0)) else two_sided_p(dd, 0.0)
                tests.append(dict(scen=sp["name"], cmp="%s/%s" % (a_, b_), metric=met, point=float(pt), ci95=[float(np.quantile(dd, .025)), float(np.quantile(dd, .975))], p=pv, better_high=high))
    adj = holm([t["p"] for t in tests])
    for t, ap in zip(tests, adj):
        t["holm_p"] = ap
        t["verdict"] = verdict(ap, t["point"], t["better_high"])
    say("")
    say("Gepaarte Seed-Bootstrap-Tests (B=%d, Holm ueber ALLE %d Tests dieser Familie). Nur Zeilen mit Verdikt WIN/HARM oder Rohwert p<0.05 sind einzeln gelistet; Rest = NULL (vollstaendig im JSON)." % (B, len(tests)))
    for t in tests:
        if t["verdict"] != "NULL" or t["p"] < 0.05:
            say("  %-22s %-14s %-9s Punkt %+9.3f CI95 [%+8.3f,%+8.3f] p=%.4f Holm-p=%.4f -> %s" % (t["scen"], t["cmp"], t["metric"], t["point"], t["ci95"][0], t["ci95"][1], t["p"], t["holm_p"], t["verdict"]))
    cnt = {}
    for t in tests:
        key = (t["cmp"], t["verdict"])
        cnt[key] = cnt.get(key, 0) + 1
    say("  Zaehlung (Vergleich, Verdikt): " + ", ".join("%s %s=%d" % (k[0], k[1], v) for k, v in sorted(cnt.items())))
    # Latenz-Tabelle
    say("")
    say("Latenz (Sekunden bis zum ersten richtigen Alarm, nur Treffer), p50/p95 ueber alle Seeds, ausgewaehlte Szenarien:")
    for nm_s in ("noise_ref_events", "jitter_50", "jitter30_drop20", "common_5", "overlap_gap1", "step_perm", "heavy_t3_events", "cold_events"):
        if nm_s in res:
            say("  %-18s %s" % (nm_s, " | ".join("%s %s/%s" % (nm, pct(res[nm_s]["lat"][nm], .5), pct(res[nm_s]["lat"][nm], .95)) for nm in PRE["engines"])))
    return dict(scen={k: dict(per=v["per"]) for k, v in res.items()}, tests=tests)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "hash":
        print(hashlib.sha256(open(os.path.abspath(__file__), "rb").read()).hexdigest()[:16])
        return
    which = sys.argv[2] if len(sys.argv) > 2 else "all"
    out = dict(pre=PRE, evidenz_hash=hashlib.sha256(open(os.path.abspath(__file__), "rb").read()).hexdigest()[:16], smoke=SMOKE)
    say("evidenz.py Hash %s | live_metric Hash %s | synthetischer Bench-Hash siehe bench.py hash | %s" % (out["evidenz_hash"], lm.metric_hash(), "RAUCHTEST (keine Evidenz)" if SMOKE else "VOLLLAUF"))
    t0 = time.time()
    if which in ("real", "all"):
        out["real"] = part_real()
    if which in ("inject", "all"):
        out["inject"] = part_inject()
    if which in ("stress", "all"):
        out["stress"] = part_stress()
    say("\nGesamtzeit %.0f s" % (time.time() - t0))
    json.dump(out, open(OUT.replace(".json", "_%s.json" % which) if which != "all" else OUT, "w"), default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o), indent=1)
    open(REP.replace(".txt", "_%s.txt" % which) if which != "all" else REP, "w").write("\n".join(LINES) + "\n")


if __name__ == "__main__":
    main()
