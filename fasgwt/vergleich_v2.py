#!/usr/bin/env python3
"""v2: calibration of the mapping on half A, judgement on half B (prereg_v2.json). Reuses the v1 machinery. Usage: python3 fasgwt/vergleich_v2.py [--out result_v2.json]"""
import json, os, random, statistics, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import vergleich as V

VARIANTS = {"V0": (False, "feature"), "V1": (True, "feature"), "V2": (False, "class"), "V3": (True, "class")}
BUDGET = 1000


def half(data, lo, hi):
    return {"frames": [f for f in data["frames"] if lo <= f[1] < hi], "turns": [t for t in data["turns"] if lo <= t["ts"] < hi], "labels": data["labels"]}


def items_for_turn(idx, t, tmap):
    items = V.turn_items(idx, t)
    if tmap == "class":
        for it, x in zip(items, t["c"]):
            it["concept"] = "observation" if x[1] == "e" else "memory"
    return items


def build(h, skip_abstain, tmap):
    frames, turns = h["frames"], h["turns"]
    rnd = random.Random(V.SEEDS["shuffle"])
    c1 = [f for i, f in enumerate(frames) if i % 2 == 0][:BUDGET]
    t2 = [(t["ts"], "turn", items_for_turn(i, t, tmap)) for i, t in enumerate(turns) if i % 2 == 0][:BUDGET]
    tc = [(t["ts"], "turn", items_for_turn(i, t, tmap)) for i, t in enumerate(turns) if i % 4 == 0][:BUDGET // 2]
    fc = [f for i, f in enumerate(frames) if i % 4 == 0][:BUDGET // 2]
    perm = list(fc)
    rnd.shuffle(perm)
    def fitem(fr, content):
        return [] if (skip_abstain and content[4]) else [V.frame_item(fr, content)]
    c3 = sorted(tc + [(fr[1], "frame", fitem(fr, fr)) for fr in fc], key=lambda o: o[0])
    c4 = sorted(tc + [(fr[1], "frame", fitem(fr, perm[k])) for k, fr in enumerate(fc)], key=lambda o: o[0])
    return c1, t2, c3, c4


def evaluate(h, variant):
    skip, tmap = VARIANTS[variant]
    active, salient = V.bins_of(h)
    c1, c2o, c3o, c4o = build(h, skip, tmap)
    out = {"variant": variant, "active_bins": len(active), "salient_bins": len([b for b in active if b in salient]), "conditions": {}}
    bsets = {}
    b1 = {int(f[1] // V.BIN) for f in c1 if not f[4]}
    bsets["C1_grid_alone"] = b1
    out["conditions"]["C1_grid_alone"] = {"muster": V.prf(*V.confusion(b1, active, salient)), "perm_p": V.perm_p(active, salient, b1)}
    for name, obs in (("C2_fas_alone", c2o), ("C3_coupled", c3o), ("C4_coupled_shuffled", c4o)):
        r = V.run_fas(obs)
        bs = {int(b["t"] // V.BIN) for b in r["broadcasts"]}
        bsets[name] = bs
        out["conditions"][name] = {"observations": len(obs), "observed": r["observed"], "errors": r["errors"], "broadcasts": len(r["broadcasts"]),
                                    "muster": V.prf(*V.confusion(bs, active, salient)), "perm_p": V.perm_p(active, salient, bs),
                                    "latency_observe_us": {"p50": V.pctile(r["us_obs"], .5), "p99": V.pctile(r["us_obs"], .99)}, "ignition_delay_s": V.delays(r["broadcasts"]),
                                    "quality": V.quality(r["broadcasts"], h["turns"], h["labels"])}
    order = ["C3_coupled", "C2_fas_alone", "C1_grid_alone", "C4_coupled_shuffled"]
    cis, diff = V.block_boot(active, salient, [bsets[k] for k in order])
    for k, ci in zip(order, cis):
        out["conditions"][k]["muster"]["lift_ci"] = ci
    out["paired_precision_diff_C3_minus_C4_ci"] = diff
    p3, p4 = out["conditions"]["C3_coupled"]["muster"]["precision"], out["conditions"]["C4_coupled_shuffled"]["muster"]["precision"]
    out["precision_diff_C3_minus_C4"] = (p3 or 0.0) - (p4 or 0.0)
    return out


def gates(o):
    c2, c3, c4 = (o["conditions"][k] for k in ("C2_fas_alone", "C3_coupled", "C4_coupled_shuffled"))
    g = {}
    g["G1"] = bool(c3["muster"]["lift_ci"][0] is not None and c3["muster"]["lift_ci"][0] > 1 and c3["perm_p"] < .05 and o["paired_precision_diff_C3_minus_C4_ci"][0] is not None and o["paired_precision_diff_C3_minus_C4_ci"][0] > 0)
    g["G2"] = bool(all((x["quality"]["q1_ci"][0] or 0) > .55 for x in (c2, c3)))
    g["G3"] = max(x["latency_observe_us"]["p99"] for x in (c2, c3, c4)) < 50000
    g["G4"] = bool(c3["quality"]["q3_flicker"] is not None and c3["quality"]["q3_flicker"] <= .5 and (c3["quality"]["q3_monopoly"] or 0) <= .8)
    g["G5"] = all(x["errors"] == 0 for x in (c2, c3, c4))
    return g


def main(a):
    data = V.load()
    tmid = statistics.median(t["ts"] for t in data["turns"])
    lo, hi = min(f[1] for f in data["frames"]), max(f[1] for f in data["frames"]) + 1
    A, B = half(data, lo, tmid), half(data, tmid, hi)
    res = {"prereg": "fasgwt-vergleich-v2-kalibrierung", "t_mid": tmid, "half_A": {}, "chosen": None}
    for v in VARIANTS:
        res["half_A"][v] = evaluate(A, v)
        res["half_A"][v]["b_rate_C3"] = res["half_A"][v]["conditions"]["C3_coupled"]["muster"]["b_rate"]
    ok = [v for v in VARIANTS if res["half_A"][v]["b_rate_C3"] <= .15]
    res["chosen"] = max(ok, key=lambda v: res["half_A"][v]["precision_diff_C3_minus_C4"]) if ok else "V0"
    ev = evaluate(B, res["chosen"])
    ev["gates"] = gates(ev)
    res["half_B_chosen"] = ev
    res["verdict"] = "FAS_PROMOTION_REVIEW_OK" if all(ev["gates"].values()) else "KEEP_OLD_GWT_FAS_STAYS_SHADOW"
    res["half_B_descriptive"] = {v: {"gates": gates(x := evaluate(B, v)), "c3_b_rate": x["conditions"]["C3_coupled"]["muster"]["b_rate"], "c3_lift": x["conditions"]["C3_coupled"]["muster"]["lift"], "c3_precision": x["conditions"]["C3_coupled"]["muster"]["precision"],
                                      "c4_precision": x["conditions"]["C4_coupled_shuffled"]["muster"]["precision"], "c2_lift": x["conditions"]["C2_fas_alone"]["muster"]["lift"], "c2_q1": x["conditions"]["C2_fas_alone"]["quality"]["q1_percentile_mean"]} for v in VARIANTS if v != res["chosen"]}
    out = a[a.index("--out") + 1] if "--out" in a else os.path.join(HERE, "result_v2.json")
    json.dump(res, open(out, "w"), indent=1, sort_keys=True)
    print(json.dumps({"chosen": res["chosen"], "verdict": res["verdict"], "gates": ev["gates"], "out": out}))


if __name__ == "__main__":
    main(sys.argv[1:])
