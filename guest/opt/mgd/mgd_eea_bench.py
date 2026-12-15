#!/usr/bin/env python3
"""Synthetic A-G experiment harness of the FRANKENSTEIN EEA v1.0 spec (11.11): A periodic | B event-triggered | C event + affect | D full (hyperposition + reentry)
| E full with shuffled affect | F full without reentry | G matched random ignition. Paired, seeded trials, matched ignition budgets, bootstrap CIs, nulls reported.
The world is synthetic and built so that its affect/memory cues carry information: this tests the HARNESS and the gates, it is NOT evidence that the architecture helps.
Tests: test_mgd_eea_bench.py."""
import math, random
from mgd_eea_gate import IgnitionGate
from mgd_eea_math import q_step

CONDITIONS = ("A", "B", "C", "D", "E", "F", "G")
WIN = 6                                   # an ignition at t is a hit if an opportunity starts in [t, t + WIN)
PAIRS = (("B", "A"), ("C", "B"), ("D", "C"), ("C", "E"), ("D", "F"), ("D", "G"))


def world(rng, steps):
    """opportunities (clustered) and three cue streams that rise in the 4 steps before one: prediction error (weak), affect (strong), memory (medium)"""
    opp, t = [], 20
    while t < steps - WIN:
        if rng.random() < 0.025:
            opp.append(t)
            t += 12 + (rng.randint(0, 6) if rng.random() < 0.5 else 25)
        t += 1
    pre = {}
    for o in opp:
        for k in range(1, 5):
            pre[o - k] = 1
    cue = lambda amp, sd: [(amp if i in pre else 0.0) + rng.gauss(0.0, sd) for i in range(steps)]
    return {"opp": opp, "info": cue(0.8, 0.5), "aff": cue(1.3, 0.5), "mem": cue(1.0, 0.5), "steps": steps}


def score(fires, opp):
    hits = [t for t in fires if any(t <= o < t + WIN for o in opp)]
    covered = [o for o in opp if any(t <= o < t + WIN for t in fires)]
    p = len(hits) / len(fires) if fires else 0.0
    r = len(covered) / len(opp) if opp else 0.0
    return 2 * p * r / (p + r) if p + r else 0.0


def event_run(w, budget, use_aff, use_mem, reentry, aff):
    now = [0.0]
    g = IgnitionGate(clock=lambda: now[0], theta_on=1.0, theta_off=0.5, refractory_s=8.0, max_depth=3, budget_tokens=budget * 1000)
    q, fires = 0.0, []
    for t in range(w["steps"]):
        now[0] = float(t)
        f = max(0.0, w["info"][t]) + (max(0.0, aff[t]) if use_aff else 0.0) + (max(0.0, w["mem"][t]) if use_mem else 0.0)
        q = q_step(q, 1.0, 0.5, f * 0.5, 0.0, 0.0, 0.0)
        d = g.decide(q, [{"type": "PREDICTION_ERROR", "src": "internal"}], 1.0, [0.1], tokens_used=len(fires) * 1000)
        if d["ignite"]:
            fires.append(t)
            if reentry and any(t <= o < t + WIN for o in w["opp"]):
                q += 1.2                   # WORKSPACE_REENTRY: a broadcast that landed raises the pressure to follow up
    return fires


def trial(rng, steps, budget):
    w = world(rng, steps)
    shuf = w["aff"][:]
    rng.shuffle(shuf)
    fires = {"A": list(range(0, steps, max(1, steps // budget)))[:budget]}
    fires["B"] = event_run(w, budget, False, False, False, w["aff"])
    fires["C"] = event_run(w, budget, True, False, False, w["aff"])
    fires["D"] = event_run(w, budget, True, True, True, w["aff"])
    fires["E"] = event_run(w, budget, True, True, True, shuf)
    fires["F"] = event_run(w, budget, True, True, False, w["aff"])
    fires["G"] = sorted(rng.sample(range(steps), len(fires["D"])))
    return {c: (round(score(f, w["opp"]), 6), len(f)) for c, f in fires.items()}


def run(n_trials=30, seed=1, steps=1800, budget=30):
    scores, ign = {c: [] for c in CONDITIONS}, {c: [] for c in CONDITIONS}
    for i in range(n_trials):
        res = trial(random.Random(seed * 100003 + i), steps, budget)
        for c in CONDITIONS:
            scores[c].append(res[c][0]); ign[c].append(res[c][1])
    return {"scores": scores, "ignitions": ign, "budget": budget, "seed": seed, "steps": steps, "n_trials": n_trials}


def compare(r, a, b, boot=1000):
    d = [x - y for x, y in zip(r["scores"][a], r["scores"][b])]
    n = len(d)
    mean = sum(d) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in d) / (n - 1)) if n > 1 else 0.0
    rng = random.Random(12345)
    means = sorted(sum(rng.choice(d) for _ in range(n)) / n for _ in range(boot))
    lo, hi = min(means[int(0.025 * boot)], mean), max(means[int(0.975 * boot) - 1], mean)
    return {"mean_diff": mean, "ci_low": lo, "ci_high": hi, "cohens_d": (mean / sd) if sd else 0.0, "n": n, "null": lo <= 0.0 <= hi}


def report(r):
    out = {}
    for a, b in PAIRS:
        c = compare(r, a, b)
        c["verdict"] = "supported" if c["ci_low"] > 0 else ("refuted" if c["ci_high"] < 0 else "null")
        out["%s-%s" % (a, b)] = c
    return {"comparisons": out, "budget": r["budget"], "n_trials": r["n_trials"], "seed": r["seed"],
            "note": "Synthetic world with informative cues by construction: harness check, not evidence for the architecture. Null and refuted results are listed."}
