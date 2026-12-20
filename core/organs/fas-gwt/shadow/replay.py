"""Replay/benchmark for the lens (synthetic regimes, shadow only). Frozen protocol: weights + coupling are fitted on TRAIN seeds, then evaluated
on disjoint HELD-OUT seeds; protocol.json is written before the held-out run and must not change after it.
usage: python -m shadow.replay [--n 50]"""
import json, math, os, random, statistics, sys
from . import lens, metrics

K, L, N_EV = 5, 4, 256          # candidates (0 = WAIT), layers, events per episode
HERE = os.path.dirname(os.path.abspath(__file__))
CONF = {"structured": [.8, .6, .95, .9], "noisy_tv": [.8, .6, .95, .9], "monopoly": [.2, .15, .95, .99]}


def peak(k, s):
    return [s if i == k else (1 - s) / (K - 1) for i in range(K)]


def gen(regime, seed):
    rnd = random.Random(seed); cstar = rnd.randint(1, K - 1); ev = []
    for _ in range(N_EV):
        if regime == "noisy_tv" or (regime != "noisy_tv" and rnd.random() > .975):
            cstar = rnd.randint(1, K - 1)
        info = regime != "noisy_tv"
        t0 = cstar if (info and rnd.random() < .7) else rnd.randint(1, K - 1)
        t1 = cstar if (info and rnd.random() < .5) else rnd.randint(1, K - 1)
        tops = [t0, t1, rnd.randint(1, K - 1), 1]
        ps = [peak(t, s) for t, s in zip(tops, (.6, .5, .8, .8))]
        ev.append((cstar, ps, CONF[regime], tops))
    return ev


def lg(p, c):
    return math.log2(max(p[c], 1e-3))


def fit(train_seeds):
    """Learn (a) coupling M_j[r][c] = P(c*=r | layer j top=c) and (b) weights on a coarse simplex grid. Frozen afterwards."""
    cnt = [[[1e-3] * K for _ in range(K)] for _ in range(L)]
    eps = [(r, s) for r in CONF for s in train_seeds]
    data = [(r, gen(r, s)) for r, s in eps]
    for _, ev in data:
        for cstar, _, _, tops in ev:
            for j in range(L):
                cnt[j][cstar][tops[j]] += 1
    M = [[[cnt[j][r][c] / sum(cnt[j][rr][c] for rr in range(K)) for c in range(K)] for r in range(K)] for j in range(L)]
    grid = [[a / 4, b / 4, c / 4, (4 - a - b - c) / 4] for a in range(5) for b in range(5 - a) for c in range(5 - a - b)]
    best, bw, bb = -1e9, None, 1.
    sub = [(r, ev[::4]) for r, ev in data]
    for beta in (1., 1.5, 2., 3., 4.):
        for w in grid:
            sc = statistics.mean(lg(lens.step(ps, cs, w, M, beta=beta)["q"], cstar) for _, ev in sub for cstar, ps, cs, _ in ev)
            if sc > best:
                best, bw, bb = sc, w, beta
    return {"weights": bw, "beta": bb, "M": M, "train_score": best, "train_seeds": list(train_seeds)}


def vote(tops):
    c = [0.05] * K
    for t in tops: c[t] += 1
    return lens._norm(c)


def boot(d, B=2000):
    r = random.Random(7); n = len(d); b = sorted(sum(r.choice(d) for _ in range(n)) / n for _ in range(B))
    return statistics.mean(d), b[int(.025 * B)], b[int(.975 * B)]


def run_episode(proto, regime, seed):
    ev, w, M = gen(regime, seed), proto["weights"], proto["M"]
    ctrl, foc, ys, scores, res, wait_streak, hits = lens.Controller(), [], [], {"lens": [], "lens_raw": [], "flat": []}, 0., 0, []
    cal = lens.Calibrator(L, K)
    for j in range(L): scores[f"layer{j}"] = []
    scores["uniform"], scores["majority"] = [], []
    live = invalid = 0
    for t, (cstar, ps, cs, tops) in enumerate(ev):
        r = lens.step(ps, cal.apply(cs), w, M, beta=proto["beta"])  # no evidence passed: the lens may never resolve by itself
        scores["lens_raw"].append(lg(lens.step(ps, cs, w, M, beta=proto["beta"])["q"], cstar)); scores["flat"].append(lg([1 / K] * K, cstar))
        cal.update(tops, cstar)
        res = max(res, r["residual"]); live += r["live_writes"]; invalid += r["status"] == "RESOLVED"
        scores["lens"].append(lg(r["q"], cstar))
        for j in range(L): scores[f"layer{j}"].append(lg(ps[j], cstar))
        scores["uniform"].append(lg(lens.pool(ps, [1.] * L, [1 / L] * L, proto["beta"]), cstar)); scores["majority"].append(lg(vote(tops), cstar))
        lg_ = ctrl.logits(r["q"]); f = max(range(K), key=lg_.__getitem__)
        elig = max(r["q"][1:]) > .2; util = max(r["q"][1:]) > .25
        ctrl.observe(f, elig, util, metrics.classify(foc[-256:], ys[-256:])["kind"] if (t + 1) % 32 == 0 else "mixed")
        wait_streak = wait_streak + 1 if (f == 0 and elig) else 0
        hits.append(int(f == cstar)); foc.append(f); ys.append(int(f == cstar))
        ctrl_wait = max(ctrl.wait_streak, 0)
    mono = max(metrics.Counter(foc).values()) / len(foc) if hasattr(metrics, "Counter") else max(__import__("collections").Counter(foc).values()) / len(foc)
    return {"scores": {k: statistics.mean(v) for k, v in scores.items()}, "mono": mono, "residual": res, "live": live, "invalid": invalid,
            "gain": metrics.predictive_gain(foc, ys) or 0., "wait_streak": wait_streak, "hits": hits}


def switch_lag(hits, every=40):
    """Mean events after a regime change until a rolling 8-hit-rate recovers to half of its pre-change level (cap 64); crude, descriptive."""
    return 0 if len(hits) < 80 else min(64, next((i for i in range(8, 64) if sum(hits[40 + i - 8:40 + i]) / 8 >= .5 * max(.01, sum(hits[8:40]) / 32)), 64))


def main(n=50):
    proto = fit(range(min(n, 12)))
    json.dump(proto, open(os.path.join(HERE, "protocol.json"), "w"))  # frozen BEFORE the held-out run
    held = range(10_000, 10_000 + n); out = {"n": n, "weights": proto["weights"], "beta": proto["beta"], "regimes": {}}
    R = {r: [run_episode(proto, r, s) for s in held] for r in CONF}
    for r, eps in R.items():
        out["regimes"][r] = {"mono": statistics.mean(e["mono"] for e in eps), "gain": boot([e["gain"] for e in eps]),
                             "wait_streak_max": max(e["wait_streak"] for e in eps), "score_lens": statistics.mean(e["scores"]["lens"] for e in eps)}
        out["regimes"][r]["paired_vs"] = {b: boot([e["scores"]["lens"] - e["scores"][b] for e in eps]) for b in eps[0]["scores"] if b != "lens"}
    allep = [e for eps in R.values() for e in eps]
    g = {"monopoly_share<=.8": out["regimes"]["monopoly"]["mono"] <= .8,
         "tv_gain_ci_hi<=.01": out["regimes"]["noisy_tv"]["gain"][2] <= .01,
         "switch_lag<=32": statistics.mean(switch_lag(e["hits"]) for e in R["structured"]) <= 32,
         "eligible_wait_streak<=3": max(e["wait_streak"] for e in allep) <= 3,
         "residual<1e-6": max(e["residual"] for e in allep) < 1e-6,
         "noisy_tv lens >= flat - .05 bits": out["regimes"]["noisy_tv"]["paired_vs"]["flat"][1] >= -.05,
         "invalid_collapses==0": sum(e["invalid"] for e in allep) == 0,
         "live_writes==0": sum(e["live"] for e in allep) == 0,
         "paired_gain_ci_lo>.02 (structured, every baseline)": all(v[1] > .02 for v in out["regimes"]["structured"]["paired_vs"].values())}
    out["gates"], out["promote"] = g, all(g.values())
    json.dump(out, open(os.path.join(HERE, "result.json"), "w"), indent=1)
    print(json.dumps({"gates": g, "promote": out["promote"], "structured_paired_vs": {k: [round(x, 3) for x in v] for k, v in out["regimes"]["structured"]["paired_vs"].items()}}, indent=1))


if __name__ == "__main__":
    main(int(sys.argv[sys.argv.index("--n") + 1]) if "--n" in sys.argv else 50)
