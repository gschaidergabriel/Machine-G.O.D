#!/usr/bin/env python3
"""gridv2/live_metric.py -- GRIDV2b: Live-taugliche Metrik auf ECHTEN Daten (Definition in docs/72h/GRIDV2.md, Abschnitt GRIDV2b; Hash eingefroren
VOR dem Testen von Varianten). Datenbasis: live_snapshot.tsv (Kopie von f3_grid_v2_log, 5001 Zeilen, + Wirkungs-Label ntool = Anzahl Werkzeugaufrufe
des Zuges aus f3_grid_wirkung). Reihenfolge = echte globale Reihenfolge (alle Sessions teilen EINEN Engine-Zustand, wie live).

Ereignis (aus den Signalen selbst, objektiv): Zeile t ist ein ONSET der Zelle c, wenn x_t[c]-x_{t-1}[c] >= THR[c] (G10: 0.1, alle anderen 0.3). Bei mehreren
Zellen zaehlt die mit dem groessten Verhaeltnis rise/THR. Ein DOWN-Ereignis ist der Abfall <= -THR[c] derselben Zelle.
Treffer (TP): Gewinner == c in Zeile t0 oder t0+1 (erster Alarm zaehlt; weitere Alarme derselben Zelle im Fenster = neutral).
Neutral (weder TP noch FA): Alarm der Zelle c in der DOWN-Zeile von c (Pulsende) und ein weiterer Alarm in t0+1 nach einem Treffer in t0.
Alles andere mit Gewinner = Fehlalarm (FA). Sensitivitaet 'strict': Down-Alarme zaehlen als FA.
Kennzahlen: Recall R=TP/Ereignisse, Praezision P=TP/(TP+FA), Flicker X = direkte Zellwechsel A->B + Stottern A,-,A je 100 Zeilen,
Err=(1-R)+(1-P)+X/(1+X), S=1/max(Err,1e-3); ausserdem Alarme je 100 Zeilen, FA je 100 Zeilen, Abstain-Praezision = Anteil der Abstain-Zeilen ohne Onset in der Zeile.
Sekundaer (nicht gating): Wirkungs-Lift P(ntool>=3 | Alarm) - P(ntool>=3 | Abstain) auf Nicht-Probe-Zeilen mit Label (Wilson-CI)."""
import hashlib, inspect, json, math, os, random, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
THR = {i: 0.3 for i in range(10)}
THR[9] = 0.1
SNAP = os.path.join(HERE, "live_snapshot.tsv")


def load(path=SNAP):
    rows = []
    for k, l in enumerate(open(path)):
        if k == 0:
            continue
        p = l.rstrip("\n").split("\t")
        s = json.loads(p[7])
        rows.append(dict(id=int(p[0]), ts=float(p[1]), ses=p[2], main=p[3], x=[float(s.get("G%d" % (i + 1), 0.0)) for i in range(10)],
                         ntool=int(p[8]) if p[8] != "" else None))
    return rows


def events(rows):
    """-> list of (t0, cell, kind) kind 'up'|'down'; one up event per row max."""
    ev = []
    prev = [0.0] * 10
    for t, r in enumerate(rows):
        x = r["x"]
        best, bi = 0.0, -1
        for i in range(10):
            ch = x[i] - prev[i]
            if ch >= THR[i] and ch / THR[i] > best:
                best, bi = ch / THR[i], i
        if bi >= 0:
            ev.append((t, bi, "up"))
        for i in range(10):
            if x[i] - prev[i] <= -THR[i]:
                ev.append((t, i, "down"))
        prev = x
    return ev


def run_winners(rows, factory):
    e = factory()
    out = []
    for r in rows:
        w = e.step(r["x"])
        out.append(w if isinstance(w, int) else -1)
    return out


def score(rows, W, lo=0, hi=None, strict=False):
    """Score winners W (cell index or -1) on rows[lo:hi] (events/alarms inside the slice; engine already warm)."""
    hi = len(rows) if hi is None else hi
    ev = events(rows)
    ups = [(t, c) for t, c, k in ev if k == "up" and lo <= t < hi]
    downs = {(t, c) for t, c, k in ev if k == "down" and lo <= t < hi}
    credited = set()
    tp = 0
    ok_rows = set()
    for t0, c in ups:
        for t in (t0, t0 + 1):
            if t < hi and W[t] == c:
                if t0 not in credited:
                    credited.add(t0); tp += 1
                ok_rows.add(t)
    neutral = set(ok_rows)
    if not strict:
        for t, c in downs:
            if W[t] == c:
                neutral.add(t)
    alarms = [t for t in range(lo, hi) if W[t] >= 0]
    fa = sum(1 for t in alarms if t not in neutral)
    n = hi - lo
    R = tp / max(1, len(ups))
    P = tp / (tp + fa) if (tp + fa) else 0.0
    # Flicker X (Korrektur 1 vor allen Variantenlaeufen): direkter Zellwechsel A->B ohne Abstain dazwischen + Stottern A,-,A (Abstand 1 Zeile) je 100 Zeilen;
    # jeder legitime Alarm kostet 2 Wechsel (->Gewinner, ->Abstain) und darf nicht bestraft werden (Basis: X/(1+X)=0.82 verdeckte alles).
    trans = sum(1 for t in range(lo + 1, hi) if W[t] >= 0 and W[t - 1] >= 0 and W[t] != W[t - 1])
    trans += sum(1 for t in range(lo + 2, hi) if W[t] >= 0 and W[t - 1] < 0 and W[t - 2] == W[t] and t not in neutral)  # Korrektur 2 (nach 1. Sweep): Stottern nur wenn der Alarm kein Treffer/neutral ist; legitime Doppelereignisse (1,0,1) duerfen nicht als Flicker bestraft werden
    X = 100.0 * trans / max(1, n - 1)
    err = (1 - R) + (1 - P) + X / (1 + X)
    onset_rows = {t for t, c in ups}
    abst = [t for t in range(lo, hi) if W[t] < 0]
    ap = 1 - sum(1 for t in abst if t in onset_rows) / max(1, len(abst))
    span_h = max(1e-9, (rows[hi - 1]["ts"] - rows[lo]["ts"]) / 3600.0)
    return dict(rows=n, events=len(ups), tp=tp, fa=fa, alarms=len(alarms), R=R, P=P, X=X, S=1.0 / max(err, 1e-3), err=err,
                alarms_per100=100.0 * len(alarms) / n, fa_per100=100.0 * fa / n, alarms_per_hour=len(alarms) / span_h, abstain_prec=ap)


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - h) / d, (c + h) / d)


def label_lift(rows, W, lo=0, hi=None, thr=3):
    hi = len(rows) if hi is None else hi
    a = [0, 0]
    b = [0, 0]
    for t in range(lo, hi):
        r = rows[t]
        if r["ntool"] is None or r["ses"] == "chatgpt-immun-probe":
            continue
        tgt = a if W[t] >= 0 else b
        tgt[0] += 1
        tgt[1] += r["ntool"] >= thr
    return dict(alarm_n=a[0], alarm_heavy=a[1], abst_n=b[0], abst_heavy=b[1],
                p_alarm=a[1] / max(1, a[0]), p_abst=b[1] / max(1, b[0]), ci_alarm=wilson(a[1], a[0]), ci_abst=wilson(b[1], b[0]))


def block_bootstrap_S(rows, W, lo, hi, nb=24, B=400, seed=7):
    """95%-CI fuer S: nb gleich lange Zeitbloecke, Bloecke mit Zuruecklegen ziehen, Zaehler poolen."""
    rng = random.Random(seed)
    edges = [lo + (hi - lo) * k // nb for k in range(nb + 1)]
    parts = [score(rows, W, edges[k], edges[k + 1]) for k in range(nb)]
    Ss = []
    for _ in range(B):
        tp = fa = ev = tr = nn = 0
        for _k in range(nb):
            p = parts[rng.randrange(nb)]
            tp += p["tp"]; fa += p["fa"]; ev += p["events"]; tr += p["X"] * (p["rows"] - 1) / 100.0; nn += p["rows"] - 1
        R = tp / max(1, ev)
        P = tp / (tp + fa) if tp + fa else 0.0
        X = 100.0 * tr / max(1, nn)
        Ss.append(1.0 / max((1 - R) + (1 - P) + X / (1 + X), 1e-3))
    Ss.sort()
    return (Ss[int(0.025 * B)], Ss[int(0.975 * B)])


def metric_hash():
    h = hashlib.sha256()
    for f in (load, events, run_winners, score, wilson, label_lift):
        h.update(inspect.getsource(f).encode())
    h.update(json.dumps(THR, sort_keys=True).encode())
    h.update(open(SNAP, "rb").read())
    return h.hexdigest()[:16]


if __name__ == "__main__":
    import engines
    if len(sys.argv) > 1 and sys.argv[1] == "hash":
        print(metric_hash())
        sys.exit()
    rows = load()
    half = len(rows) // 2
    names = sys.argv[1].split(",") if len(sys.argv) > 1 else ["base", "v2x"]
    for nme in names:
        W = run_winners(rows, lambda n=nme: engines.make(n))
        for lab, lo, hi in (("all", 0, len(rows)), ("tune(1st half)", 0, half), ("holdout(2nd half)", half, len(rows))):
            s = score(rows, W, lo, hi)
            print(nme, lab, json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in s.items()}))
