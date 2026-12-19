#!/usr/bin/env python3
"""4-condition comparison GRID alone / FAS-GWT alone / coupled / coupled with shuffled time series, equal observation budget, REAL stored signals, fixed seeds.
Preregistered in prereg.json (frozen before the first run). Usage:  python3 fasgwt/vergleich.py [--out result.json] [--no-duo]
Reads replay-data.json.gz (frozen extract of unified.db), runs mgd_fasgwt in throw-away temp dirs, writes only result.json. Needs no DB, no network."""
import gzip, json, math, os, random, statistics, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "guest", "opt", "mgd"))
import mgd_fasgwt as F

P = json.load(open(os.path.join(HERE, "prereg.json")))
SEEDS = P["seeds"]
N_OBS, BIN = 2500, 300.0
CELL_CONCEPT = {"G1": "novelty", "G2": "uncertain", "G3": "context", "G4": "novelty", "G5": "conflict", "G6": "test", "G7": "hypothesis", "G8": "memory", "G9": "novelty", "G10": "context"}
clamp = lambda x, lo, hi: lo if x < lo else hi if x > hi else x


SMOKE = os.environ.get("FASGWT_SMOKE") == "1"      # code-path check on a 600-row slice, never a result


def load():
    d = json.load(gzip.open(os.path.join(HERE, "replay-data.json.gz")))
    if SMOKE:
        d["frames"], d["turns"] = d["frames"][:600], d["turns"][:600]
    return d


def pct(vals):
    """within-turn percentile (average rank for ties) of each value, 0..1"""
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    out, i = [0.0] * len(vals), 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        for k in range(i, j + 1):
            out[order[k]] = (i + j) / 2 / max(1, len(vals) - 1)
        i = j + 1
    return out


def turn_items(idx, turn):
    c = turn["c"]
    pe, pn, ps = pct([x[4] for x in c]), pct([x[5] for x in c]), pct([x[3] for x in c])    # relevanz, neuheit, salienz
    items = []
    for j, x in enumerate(c):
        if x[1] == "e":
            concept = "observation"
        else:
            best = max((pe[j], 2), (pn[j], 1), (ps[j], 0))          # ties -> evidence first, then novelty, then context
            concept = ("context", "novelty", "evidence")[best[1]]
        items.append(dict(kind="turn.cand", key="%d:%s" % (idx, x[0]), id_="t%d:%s" % (idx, x[0]), concept=concept, sig=clamp(x[6], 0.01, 1.0), severity=0.0))
    return items


def frame_item(fr, content):
    _id, ts, legacy, v2, abstain, score, thresh = content
    thresh = thresh or 1e-9
    concept = "quiet" if abstain else CELL_CONCEPT.get(v2, "quiet")
    sev = 0.0 if abstain else clamp((score - thresh) / (2 * thresh), 0.0, 1.0)
    return dict(kind="grid.frame", key=str(fr[0]), id_="f%d" % fr[0], concept=concept, sig=clamp(score / (2 * thresh), 0.01, 1.0), severity=sev)


def run_fas(obs):
    """obs: [(ts, kind, items)] sorted by ts -> broadcasts [{t, concept, signals, delay_s}], observe latencies, cycle latencies, errors"""
    out, us_obs, us_cyc = [], [], []
    with tempfile.TemporaryDirectory() as d:
        f = F.FasGwt(d, clock=lambda: 0.0, mode="shadow")
        for ts, _k, items in obs:
            c = f.cycle(now=ts)
            us_cyc.append(c["us"])
            out += c["broadcasts"]
            r = f.signal_batch(items, t=ts)
            us_obs.append(r["us"])
        c = f.cycle(now=obs[-1][0] + 60)
        out += c["broadcasts"]
        errors = f.counts["errors"] + (1 if f.last_error else 0)
        n_obs = f.counts["observed"]
    return {"broadcasts": out, "us_obs": us_obs, "us_cyc": us_cyc, "errors": errors, "observed": n_obs}


def pctile(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else None


def build(data):
    frames, turns = data["frames"], data["turns"]
    rnd = random.Random(SEEDS["shuffle"])
    fr2 = [fr for i, fr in enumerate(frames) if i % 2 == 0][:N_OBS]
    c1 = fr2
    t2 = [(t["ts"], "turn", turn_items(i, t)) for i, t in enumerate(turns) if i % 2 == 0]
    tc = [(t["ts"], "turn", turn_items(i, t)) for i, t in enumerate(turns) if i % 4 == 0]
    fc = [fr for i, fr in enumerate(frames) if i % 4 == 0][:N_OBS // 2]
    c3 = sorted(tc + [(fr[1], "frame", [frame_item(fr, fr)]) for fr in fc], key=lambda o: o[0])
    perm = list(fc)
    rnd.shuffle(perm)
    c4 = sorted(tc + [(fr[1], "frame", [frame_item(fr, perm[k])]) for k, fr in enumerate(fc)], key=lambda o: o[0])
    return c1, t2, c3, c4


def bins_of(data):
    ts = sorted({int(t["ts"] // BIN) for t in data["turns"]} | {int(f[1] // BIN) for f in data["frames"]})
    salient = {int(f[1] // BIN) for f in data["frames"] if not f[4]}
    return ts, salient


def confusion(b_set, active, salient):
    tp = fp = fn = tn = 0
    for i in range(len(active) - 1):
        b, y = active[i] in b_set, active[i + 1] in salient
        tp += b and y; fp += b and not y; fn += (not b) and y; tn += (not b) and (not y)
    return tp, fp, fn, tn


def prf(tp, fp, fn, tn):
    pr = tp / (tp + fp) if tp + fp else None
    rc = tp / (tp + fn) if tp + fn else None
    base = (tp + fn) / (tp + fp + fn + tn)
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": pr, "recall": rc, "f1": (2 * pr * rc / (pr + rc)) if pr and rc else (0.0 if pr is not None and rc is not None else None),
            "base_rate": base, "lift": (pr / base) if pr is not None and base else None, "b_rate": (tp + fp) / (tp + fp + fn + tn)}


def block_boot(active, salient, b_sets, B=1000, block=20, seed=7):
    """paired block bootstrap over (b_t, y_{t+1}) series: CI for lift of each condition and precision difference of the first vs the last given condition"""
    n = len(active) - 1
    ys = [active[i + 1] in salient for i in range(n)]
    bs = [[active[i] in s for i in range(n)] for s in b_sets]
    rnd = random.Random(seed)
    res = [[] for _ in b_sets]
    diff = []
    nb = max(1, n // block)
    for _ in range(B):
        idx = []
        for _k in range(nb):
            s = rnd.randrange(0, max(1, n - block))
            idx += range(s, min(n, s + block))
        base = sum(ys[i] for i in idx) / len(idx)
        precs = []
        for k, b in enumerate(bs):
            tp = sum(1 for i in idx if b[i] and ys[i]); pos = sum(1 for i in idx if b[i])
            pr = tp / pos if pos else None
            precs.append(pr)
            if pr is not None and base:
                res[k].append(pr / base)
        if precs[0] is not None and precs[-1] is not None:
            diff.append(precs[0] - precs[-1])
    ci = lambda xs: [pctile(xs, .025), pctile(xs, .975)] if xs else [None, None]
    return [ci(r) for r in res], ci(diff)


def perm_p(active, salient, b_set, n=200, seed=11):
    rnd = random.Random(seed)
    bl = [a in b_set for a in active[:-1]]
    ys = [active[i + 1] in salient for i in range(len(bl))]
    def prec(b):
        pos = sum(b)
        return sum(1 for x, y in zip(b, ys) if x and y) / pos if pos else 0.0
    obs, ge = prec(bl), 0
    for _ in range(n):
        s = bl[:]
        rnd.shuffle(s)
        ge += prec(s) >= obs
    return (ge + 1) / (n + 1)


def quality(bcasts, turns, labels):
    """Q1..Q4 for broadcasts whose winner article comes from a turn"""
    pcts, sel_hit, lab_win, coverage = [], [], [], 0
    lab_all = []
    for t in turns:
        for x in t["c"]:
            if x[0] in labels:
                lab_all.append(labels[x[0]][1] / labels[x[0]][0])
    base_sel = statistics.mean(sum(x[8] for x in t["c"]) / len(t["c"]) for t in turns)
    n_turn = 0
    for b in bcasts:
        w = next((s for s in b["signals"] if s.startswith("t")), None)
        if not w:
            continue
        n_turn += 1
        idx, short = w[1:].split(":")
        t = turns[int(idx)]
        n = len(t["c"])
        j = next(k for k, x in enumerate(t["c"]) if x[0] == short)
        pcts.append(1 - j / (n - 1) if n > 1 else 1.0)
        sel_hit.append(t["c"][j][8])
        if short in labels:
            lab_win.append(labels[short][1] / labels[short][0])
    rnd = random.Random(SEEDS["bootstrap"])
    def ci(xs):
        if not xs:
            return [None, None]
        m = sorted(statistics.mean(rnd.choice(xs) for _ in xs) for _ in range(400))
        return [m[10], m[389]]
    seq = [b["concept"] for b in bcasts]
    flick = sum(1 for a, b in zip(seq, seq[1:]) if a != b) / max(1, len(seq) - 1) if len(seq) > 1 else None
    mono = max((seq.count(c) for c in set(seq)), default=0) / len(seq) if seq else None
    return {"n_broadcasts": len(bcasts), "n_turn_winners": n_turn,
            "q1_percentile_mean": statistics.mean(pcts) if pcts else None, "q1_ci": ci(pcts),
            "q2_u_winners": statistics.mean(lab_win) if lab_win else None, "q2_labelled_winners": len(lab_win), "q2_u_all_labelled": statistics.mean(lab_all) if lab_all else None,
            "q2_coverage": len(lab_win) / n_turn if n_turn else None,
            "q3_flicker": flick, "q3_monopoly": mono, "q3_concepts": {c: seq.count(c) for c in sorted(set(seq))},
            "q4_winner_in_old_selected": statistics.mean(sel_hit) if sel_hit else None, "q4_old_selected_share_of_candidates": base_sel}


def delays(bc):
    d = [b["delay_s"] for b in bc if b.get("delay_s") is not None]
    return {"p50": pctile(d, .5), "p95": pctile(d, .95), "n": len(d)}


def duo_latency(n=1500, seed=5):
    """the live adapter path: same typed signals into the REAL router (old GWT) and FAS-GWT; microseconds per post and per cycle on both sides (synthetic seeded stream, latency only)"""
    sys.path.insert(0, os.path.join(HERE, "..", "guest", "opt", "mgd"))
    import mgd_gwt as G, mgd_gwt_router as R, mgd_fasgwt_adapter as A
    rnd, T = random.Random(seed), [1000.0]
    kinds = ["retina.percept", "okulus.urteil", "acc.conflict", "epq.mood", "amygdala.prio", "amygdala.alarm", "immune.unit_down", "omni.backend", "kanal.zustand", "cdaemon.workspace"]
    with tempfile.TemporaryDirectory() as d:
        s = G.Store(os.path.join(d, "t.db")); s.set_mode("shadow")
        r = R.Router(s, clock=lambda: T[0])
        duo = A.Duo(r, F.FasGwt(os.path.join(d, "fas"), clock=lambda: T[0]), os.path.join(d, "t.db"), clock=lambda: T[0])
        post_alt, post_fas, cyc_alt, cyc_fas = [], [], [], []
        orig_sig, orig_cyc = duo.fas.signal, duo.fas.cycle
        def sig(*a, **k):
            x = orig_sig(*a, **k); post_fas.append(x["us"]); return x
        def cyc(*a, **k):
            x = orig_cyc(*a, **k); cyc_fas.append(x["us"]); return x
        duo.fas.signal, duo.fas.cycle = sig, cyc
        accepted = 0
        for i in range(n):
            T[0] += rnd.uniform(1, 40)
            kind = rnd.choice(kinds)
            system = R.KINDS[kind]["system"]
            t0 = time.perf_counter_ns()
            res = r.post(system, kind, "k%d" % rnd.randint(0, 30), "signal %d" % i, rnd.random(), "v%d" % rnd.randint(0, 3))
            post_alt.append((time.perf_counter_ns() - t0) // 1000)
            if res.get("accepted"):
                accepted += 1
                duo.fas.signal(kind, "k", "", 0.5, "v", sig=res["sig"], t=T[0])
            if i % 5 == 4:
                t0 = time.perf_counter_ns()
                r.cycle("was ist los", [])
                cyc_alt.append((time.perf_counter_ns() - t0) // 1000)
                duo.fas.cycle(now=T[0])
        q = lambda xs: {"p50": pctile(xs, .5), "p99": pctile(xs, .99), "n": len(xs)}
        return {"signals": n, "accepted": accepted, "post_alt_us": q(post_alt), "post_fas_us": q(post_fas), "cycle_alt_us": q(cyc_alt), "cycle_fas_us": q(cyc_fas)}


def main(a):
    data = load()
    frames, turns, labels = data["frames"], data["turns"], data["labels"]
    active, salient = bins_of(data)
    c1_frames, c2_obs, c3_obs, c4_obs = build(data)
    res = {"prereg": P["name"], "n_obs": N_OBS, "active_bins": len(active), "salient_bins": len([b for b in active if b in salient]), "conditions": {}}
    b_sets, names = {}, {}
    b1 = {int(fr[1] // BIN) for fr in c1_frames if not fr[4]}
    res["conditions"]["C1_grid_alone"] = {"observations": len(c1_frames), "muster": prf(*confusion(b1, active, salient)), "perm_p": perm_p(active, salient, b1)}
    b_sets["C1_grid_alone"] = b1
    for name, obs in (("C2_fas_alone", c2_obs), ("C3_coupled", c3_obs), ("C4_coupled_shuffled", c4_obs)):
        assert SMOKE or len(obs) == N_OBS, (name, len(obs))
        r = run_fas(obs)
        bs = {int(b["t"] // BIN) for b in r["broadcasts"]}
        b_sets[name] = bs
        res["conditions"][name] = {"observations": len(obs), "observed": r["observed"], "errors": r["errors"], "broadcasts": len(r["broadcasts"]), "broadcasts_per_100_obs": 100 * len(r["broadcasts"]) / len(obs),
                                    "muster": prf(*confusion(bs, active, salient)), "perm_p": perm_p(active, salient, bs),
                                    "muster_without_quiet": prf(*confusion({int(b["t"] // BIN) for b in r["broadcasts"] if b["concept"] != "quiet"}, active, salient)),
                                    "latency_observe_us": {"p50": pctile(r["us_obs"], .5), "p99": pctile(r["us_obs"], .99)}, "latency_cycle_us": {"p50": pctile(r["us_cyc"], .5), "p99": pctile(r["us_cyc"], .99)},
                                    "ignition_delay_s": delays(r["broadcasts"]), "quality": quality(r["broadcasts"], turns, labels)}
    order = ["C3_coupled", "C2_fas_alone", "C1_grid_alone", "C4_coupled_shuffled"]
    cis, diff = block_boot(active, salient, [b_sets[k] for k in order])
    for k, ci in zip(order, cis):
        res["conditions"][k]["muster"]["lift_ci"] = ci
    res["paired_precision_diff_C3_minus_C4_ci"] = diff
    if "--no-duo" not in a:
        res["duo_latency"] = duo_latency(300 if SMOKE else 1500)
    c3, c2 = res["conditions"]["C3_coupled"], res["conditions"]["C2_fas_alone"]
    g = {}
    g["G1"] = bool(c3["muster"]["lift_ci"][0] is not None and c3["muster"]["lift_ci"][0] > 1 and c3["perm_p"] < .05 and diff[0] is not None and diff[0] > 0)
    g["G2"] = bool(all((x["quality"]["q1_ci"][0] or 0) > .55 for x in (c2, c3)))
    g["G3"] = max(x["latency_observe_us"]["p99"] for x in (c2, c3, res["conditions"]["C4_coupled_shuffled"])) < 50000
    g["G4"] = bool(c3["quality"]["q3_flicker"] is not None and c3["quality"]["q3_flicker"] <= .5 and (c3["quality"]["q3_monopoly"] or 0) <= .8)
    g["G5"] = all(res["conditions"][k]["errors"] == 0 for k in ("C2_fas_alone", "C3_coupled", "C4_coupled_shuffled"))
    res["gates"], res["verdict"] = g, ("FAS_PROMOTION_REVIEW_OK" if all(g.values()) else "KEEP_OLD_GWT_FAS_STAYS_SHADOW")
    out = a[a.index("--out") + 1] if "--out" in a else os.path.join(HERE, "result.json")
    json.dump(res, open(out, "w"), indent=1, sort_keys=True)
    print(json.dumps({"verdict": res["verdict"], "gates": g, "out": out}))


if __name__ == "__main__":
    main(sys.argv[1:])
