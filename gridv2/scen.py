"""gridv2/scen.py -- seeded synthetic scenario generator + metrics for GRIDv2 (frozen metric, see docs/72h/GRIDV2.md).
Only random.Random(seed) + gauss; deterministic. Stream element = list of 10 floats or None (autonomous tick)."""
import math
import random

NC = 10
PROFILES = {
    # name: (sigma_lo, sigma_hi, level_lo, level_hi, amp_lo, amp_hi, amp_min_sigma, active_cells)
    "A": (0.005, 0.05, 0.15, 0.70, 0.12, 0.50, 6.0, list(range(10))),
    "B": (0.02, 0.10, 0.15, 0.70, 0.15, 0.50, 4.0, list(range(10))),
    "C": (None, None, None, None, None, None, None, [5, 9]),  # sparse, mirrors f3_grid_v2_log: G6 bursts, G10 tiny
}
NIL_RATE = 0.02


def _clamp(x):
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x


def gen_stream(seed, T, profile="A", events=True):
    """-> (xs, evs). evs: list of dict(kind, cell, t0, dur) with kind in pulse|persist|decoy."""
    rng = random.Random(seed * 1009 + ord(profile))
    p = PROFILES[profile]
    act = p[7]
    level, sig = [0.0] * NC, [0.0] * NC
    for i in act:
        if profile == "C":
            level[i] = 0.0 if i == 5 else 0.01
            sig[i] = 0.0 if i == 5 else 0.004
        else:
            level[i] = rng.uniform(p[2], p[3])
            sig[i] = math.exp(rng.uniform(math.log(p[0]), math.log(p[1])))
    evs = []
    if events:
        t = 45
        while t < T - 25:
            r = rng.random()
            kind = "pulse" if r < 0.55 else "persist" if r < 0.70 else "decoy"
            cell = rng.choice(act)
            if profile == "C":
                if kind == "decoy":
                    cell = 9
                else:
                    cell = 5
            dur = rng.randint(3, 12) if kind == "pulse" else rng.randint(1, 3) if kind == "decoy" else 10 ** 9
            if profile == "C":
                amp = rng.uniform(0.02, 0.05) if kind == "decoy" else 1.0
            elif kind == "decoy":
                amp = min(rng.uniform(1.5, 3.2) * sig[cell], 0.08)
            else:
                amp = max(rng.uniform(p[4], p[5]), p[6] * sig[cell])
            up = rng.random() < 0.8
            evs.append(dict(kind=kind, cell=cell, t0=t, dur=dur, amp=amp, up=up))
            t += rng.randint(25, 60)
    # build stream
    drift = [0.0] * NC
    cur = list(level)
    byt = {}
    for e in evs:
        byt.setdefault(e["t0"], []).append(e)
    active = []
    xs = []
    for t in range(T):
        for e in byt.get(t, []):
            c = e["cell"]
            up = e["up"]
            if cur[c] + e["amp"] > 1.0:
                up = False
            if cur[c] - e["amp"] < 0.0:
                up = True
            e["up"] = up
            e["delta"] = e["amp"] if up else -e["amp"]
            if e["kind"] == "persist":
                cur[c] += e["delta"]
                e["delta"] = 0.0  # level already moved
            active.append(e)
        x = [0.0] * NC
        for i in act:
            if profile != "C":
                drift[i] += rng.gauss(0.0, 0.0015)
                drift[i] *= 0.995
            v = cur[i] + drift[i] + (rng.gauss(0.0, sig[i]) if sig[i] > 0 else 0.0)
            x[i] = v
        for e in list(active):
            if e["kind"] == "persist":
                continue
            if t < e["t0"] + e["dur"]:
                x[e["cell"]] += e["delta"]
            else:
                active.remove(e)
        x = [_clamp(v) for v in x]
        if rng.random() < NIL_RATE:
            xs.append(None)
        else:
            xs.append(x)
    return xs, evs


def score_run(winners, scores, evs, T):
    """winners[t] = idx or -1; scores[t] = list or None. -> dict of counts."""
    onset = {}
    offset = {}
    n_ev = 0
    for e in evs:
        if e["kind"] in ("pulse", "persist"):
            n_ev += 1
            for k in range(3):
                onset.setdefault(e["t0"] + k, []).append(id_(e))
            if e["kind"] == "pulse":
                for k in range(3):
                    offset.setdefault(e["t0"] + e["dur"] + k, []).append(e["cell"])
    hit = set()
    tp = fa = fn_steps = abstain_steps = top3 = 0
    top3set = set()
    for t in range(T):
        w = winners[t]
        obs = scores[t] is not None
        if not obs:
            continue
        ons = onset.get(t, [])
        if w < 0:
            abstain_steps += 1
            if any(i not in hit for i, c in ((x, y) for x, y in _pairs(ons, evs))):
                fn_steps += 1
        else:
            ok = False
            for i, c in _pairs(ons, evs):
                if c == w:
                    ok = True
                    if i not in hit:
                        hit.add(i)
                        tp += 1
                    break
            if not ok and w in offset.get(t, []):
                ok = True
            if not ok:
                fa += 1
        s = scores[t]
        if s is not None and ons:
            order = sorted(range(NC), key=lambda j: -s[j])[:3]
            for i, c in _pairs(ons, evs):
                if c in order:
                    top3set.add(i)
    return dict(events=n_ev, tp=tp, fa=fa, top3=len(top3set), abstain=abstain_steps, fn_steps=fn_steps)


def id_(e):
    return id(e)


def _pairs(ons, evs):
    m = {id(e): e["cell"] for e in evs}
    return [(i, m[i]) for i in ons]


def flicker(winners, scores):
    prev = None
    tr = n = al = 0
    for w, s in zip(winners, scores):
        if s is None:
            continue
        n += 1
        if w >= 0:
            al += 1
        if prev is not None and w != prev:
            tr += 1
        prev = w
    return dict(trans=tr, steps=n, alarms=al)
