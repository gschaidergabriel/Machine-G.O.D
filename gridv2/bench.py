#!/usr/bin/env python3
"""gridv2/bench.py -- reproducible GRIDv2 benchmark (metric frozen in docs/72h/GRIDV2.md).
usage: bench.py quality [variant,...] [--seeds 1-20] [--profiles A,B,C]   |  bench.py parity_base  |  bench.py log [variant]
       bench.py latency [variant]"""
import argparse, json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engines, scen

T_EV, T_NOISE = 3000, 2000


def run_engine(eng_factory, xs):
    e = eng_factory()
    W, S = [], []
    for x in xs:
        w = e.step(x)
        W.append(w)
        S.append(None if x is None else list(e.scores))
    return W, S


def evaluate(eng_factory, seeds, profile):
    tot = dict(events=0, tp=0, fa=0, top3=0, abstain=0, fn_steps=0, trans=0, nsteps=0, alarms=0)
    for sd in seeds:
        xs, evs = scen.gen_stream(sd, T_EV, profile, True)
        W, S = run_engine(eng_factory, xs)
        r = scen.score_run(W, S, evs, T_EV)
        for k in r:
            tot[k] += r[k]
        xs, _ = scen.gen_stream(sd, T_NOISE, profile, False)
        W, S = run_engine(eng_factory, xs)
        f = scen.flicker(W, S)
        tot["trans"] += f["trans"]; tot["nsteps"] += f["steps"]; tot["alarms"] += f["alarms"]
    return summarize(tot)


def summarize(t):
    recall = t["tp"] / max(1, t["events"])
    prec = t["tp"] / (t["tp"] + t["fa"]) if (t["tp"] + t["fa"]) else 0.0
    X = 100.0 * t["trans"] / max(1, t["nsteps"])           # winner transitions per 100 noise-only steps
    flick_cost = X / (1.0 + X)
    err = (1 - recall) + (1 - prec) + flick_cost
    return dict(S=1.0 / max(err, 1e-3), recall=recall, prec=prec, flicker_per100=X, noise_alarms_per100=100.0 * t["alarms"] / max(1, t["nsteps"]),
                top3=t["top3"] / max(1, t["events"]), abstain_prec=1 - t["fn_steps"] / max(1, t["abstain"]), events=t["events"], fa=t["fa"], err=err)


def parse_seeds(s):
    out = []
    for part in s.split("+"):
        if "-" in part:
            a, b = part.split("-"); out += list(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd")
    ap.add_argument("variants", nargs="?", default="base")
    ap.add_argument("--seeds", default="1-20")
    ap.add_argument("--profiles", default="A,B,C")
    a = ap.parse_args()
    if a.cmd == "quality":
        seeds = parse_seeds(a.seeds)
        res = {}
        for v in a.variants.split(","):
            res[v] = {p: evaluate(lambda v=v: engines.make(v), seeds, p) for p in a.profiles.split(",")}
        print(json.dumps(res, indent=1))
    elif a.cmd == "hash":
        print(metric_hash())
    elif a.cmd == "parity_base":
        parity_base()
    elif a.cmd == "log":
        log_replay(a.variants)
    elif a.cmd == "latency":
        latency(a.variants)


def metric_hash():
    import hashlib, inspect
    h = hashlib.sha256()
    h.update(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "scen.py"), "rb").read())
    for f in (run_engine, evaluate, summarize):
        h.update(inspect.getsource(f).encode())
    h.update(("%d,%d" % (T_EV, T_NOISE)).encode())
    return h.hexdigest()[:16]


def parity_base():
    sys.path.insert(0, os.path.expanduser("~/frank-grid"))
    from grid_v2 import GridV2Engine, CELLS
    bad = n = 0
    for sd in range(1, 6):
        for prof in "ABC":
            xs, _ = scen.gen_stream(sd, 1500, prof, True)
            ref, mine = GridV2Engine(), engines.make("base")
            for x in xs:
                o = ref.step(None if x is None else {CELLS[i]: x[i] for i in range(10)})
                w = mine.step(x)
                n += 1
                if (CELLS[w] if w >= 0 else "") != o["winner"] or (x is not None and abs(mine.max_score - o["max_score"]) > 0 and o["observed"] and o["score"] and mine.max_score != o["max_score"]):
                    bad += 1
    print("parity_base steps=%d mismatches=%d %s" % (n, bad, "PASS" if bad == 0 else "FAIL"))


def log_rows():
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logdump.tsv")
    return [l.rstrip("\n").split("\t") for l in open(p)]


def log_replay(variant):
    rows = log_rows()
    e = engines.make(variant)
    prev = [0.0] * 10
    n_ev = tp = fa = alarms = trans = 0
    last = -2
    nev_w = 0
    pend = []  # remaining onset window per event: (cell, steps_left, hit)
    outs = []
    for r in rows:
        s = json.loads(r[7]); x = [s.get("G%d" % (i + 1), 0.0) for i in range(10)]
        ch = [x[i] - prev[i] for i in range(10)]
        top = max(range(10), key=lambda i: abs(ch[i]))
        evt = ch[top] >= 0.3
        offt = ch[top] <= -0.3
        w = e.step(x)
        if evt:
            n_ev += 1; pend.append([top, 3, False])
        ok = False
        if w >= 0:
            alarms += 1
            for p in pend:
                if p[0] == w and not p[2]:
                    p[2] = True; tp += 1; ok = True; break
                elif p[0] == w:
                    ok = True
            if not ok and offt and top == w:
                ok = True
            if not ok:
                fa += 1
        for p in pend:
            p[1] -= 1
        pend = [p for p in pend if p[1] > 0 or (p[1] <= 0 and False)]
        if last != -2 and w != last:
            trans += 1
        last = w; prev = x
    recall = tp / max(1, n_ev); prec = tp / max(1, tp + fa)
    X = 100.0 * trans / len(rows)
    err = (1 - recall) + (1 - prec) + X / (1 + X)
    print(json.dumps(dict(variant=variant, rows=len(rows), onset_events=n_ev, tp=tp, fa=fa, alarms=alarms, recall=recall, prec=prec, flicker_per100=X, S=1 / err)))


def latency(variant, n=200000):
    xs, _ = scen.gen_stream(1, 3000, "A", True)
    e = engines.make(variant)
    ts = []
    pc = time.perf_counter_ns
    for k in range(n):
        x = xs[k % len(xs)]
        t0 = pc(); e.step(x); ts.append(pc() - t0)
    ts.sort()
    print(json.dumps(dict(variant=variant, impl="python", n=n, p50_us=ts[n // 2] / 1000, p99_us=ts[int(n * 0.99)] / 1000, p999_us=ts[int(n * 0.999)] / 1000)))


if __name__ == "__main__":
    main()
