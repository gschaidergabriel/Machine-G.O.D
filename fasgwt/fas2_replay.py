#!/usr/bin/env python3
"""FAS2 replay (13.12.2026): re-run the FAS-GWT shadow on the 2014 live rows with and without the input debounce (guest/opt/mgd/mgd_fasgwt_debounce.py).
Registered in prereg_fas2.json (hashes frozen in docs/72h/FAS-GWT.md section FAS2 BEFORE the run). Calibration on the FIRST half of the live posts, verdict ONLY on the second half.
Inputs: live/live-data.json (frozen extract of mg72_gwt_vergleich + f3_grid_v2_log), live/router-queue.json (router queue snapshot: true sev/sig for 189 posts).
sev/sig are NOT in the live log. Reconstruction (documented, nothing invented): a post whose (kind,key,ts+-5s) is in the router queue gets its TRUE sev/sig ('router_queue');
else the MEDIAN of the true values of the same (kind,concept) if at least 2 true values exist ('median_je_art'); else the post is left out of ALL conditions ('ohne').
The text/value of the posts is not in the log, so the content-hash rule cannot be replayed (each replayed post gets a unique text = hash rule inert): the replay UNDER-estimates the debounce.
Usage: python3 fasgwt/fas2_replay.py [--smoke] [--out fasgwt/live/fas2_result.json]   (--smoke = code path on half A only, never a result)"""
import collections, json, os, random, statistics, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "guest", "opt", "mgd"))
import mgd_fasgwt as F
import mgd_fasgwt_debounce as D

P = json.load(open(os.path.join(HERE, "prereg_fas2.json")))
SEEDS, BIN, BLOCK = P["seeds"], 300.0, 20
VETO_OUT = {"amygdala.alarm", "kanal.ausfall", "immune.unit_down", "omni.backend"}
CELL = {"G1": "novelty", "G2": "uncertain", "G3": "context", "G4": "novelty", "G5": "conflict", "G6": "test", "G7": "hypothesis", "G8": "memory", "G9": "novelty", "G10": "context"}
COLS = "ts art signal_id kind alt_gewinner alt_konzept fas_gewinner fas_konzept uebereinstimmung latenz_alt_us latenz_fas_us fas_verzoegerung_s fas_score alt_n fas_n".split()
pc = lambda xs, q: (sorted(xs)[min(len(xs) - 1, int(q * len(xs)))] if xs else None)
clamp = lambda x, lo, hi: lo if x < lo else hi if x > hi else x


def load():
    d = json.load(open(os.path.join(HERE, "live", "live-data.json")))
    rows = [dict(zip(COLS, r)) for r in d["rows"]]
    q = json.load(open(os.path.join(HERE, "live", "router-queue.json")))["queue"]
    posts = [r for r in rows if r["art"] == "post"]
    for r in posts:
        _, kind, key = (r["signal_id"].split(":", 2) + ["", ""])[:3]
        r["key"], r["sev"], r["sig"], r["src"] = key, None, None, "ohne"
        for it in q:
            if it["id"] == r["signal_id"] and abs(it["t"] - r["ts"]) < 5:
                r["sev"], r["sig"], r["src"] = it["sev"], it["sig"], "router_queue"
                break
    true = collections.defaultdict(list)
    for r in posts:
        if r["src"] == "router_queue":
            true[(r["kind"], r["fas_konzept"])].append((r["sev"], r["sig"]))
    for r in posts:
        v = true.get((r["kind"], r["fas_konzept"]), [])
        if r["src"] == "ohne" and len(v) >= 2:
            r["sev"], r["sig"], r["src"] = statistics.median(x[0] for x in v), statistics.median(x[1] for x in v), "median_je_art"
    return d, rows, posts


def run_fas(events, params):
    """events: [(ts, 'post'|'grid', dict)] sorted by ts -> broadcasts, observe latencies, errors. params None = no debounce."""
    deb = D.Debounce(**params) if params else None
    out, us, fed, drop = [], [], 0, collections.Counter()
    with tempfile.TemporaryDirectory() as td:
        f = F.FasGwt(td, clock=lambda: 0.0, mode="shadow")
        for i, (ts, art, e) in enumerate(events):
            out += f.cycle(now=ts)["broadcasts"]
            if art == "post":
                if deb:
                    ok, why, _ = deb.decide(e["kind"], e["key"], "u" + "".join(chr(97 + (i // 26 ** k) % 26) for k in range(4)), None, e["sev"], e["sig"], e["fas_konzept"], ts)
                    if not ok:
                        drop[why] += 1
                        continue
                r = f.signal(e["kind"], e["key"], "", e["sev"], None, sig=e["sig"], t=ts, concept=e["fas_konzept"])
            else:
                r = f.signal("grid.frame", e["id"], "", e["sev"], None, sig=e["sig"], t=ts, id_="g" + e["id"], concept=e["concept"])
            fed += 1
            us.append(r["us"])
        out += f.cycle(now=events[-1][0] + 60)["broadcasts"]
        err = f.counts["errors"] + (1 if f.last_error else 0)
    return {"broadcasts": out, "us": us, "fed": fed, "dropped": dict(drop), "errors": err}


def metrics(res, n_posts, act, y_bins, seed_boot=None):
    b = res["broadcasts"]
    seq = [x["concept"] for x in b]
    ids = [(x["signals"] or [""])[0] for x in b]
    fl = lambda s: sum(a != c for a, c in zip(s, s[1:])) / max(1, len(s) - 1)
    seen, rep = [], 0
    for x in b:                      # windowed repeat: same (concept, first signal id) already broadcast within the previous REPEAT_WINDOW s
        k = (x["concept"], (x["signals"] or [""])[0])
        rep += any(k == k2 and 0 <= x["t"] - t2 <= P["repeat_window_s"] for k2, t2 in seen)
        seen.append((k, x["t"]))
    m = {"fed": res["fed"], "dropped": res["dropped"], "broadcasts": len(b), "flood_per_100_posts": 100 * len(b) / max(1, n_posts),
         "repeat_rate": (rep / len(b)) if b else None, "repeat_rate_global_live_definition": (1 - len(set(ids)) / len(ids)) if ids else None, "flicker": fl(seq) if len(seq) > 1 else None,
         "monopoly": (max(collections.Counter(seq).values()) / len(seq)) if seq else None, "concepts": dict(collections.Counter(seq)),
         "latency_observe_us": {"p50": pc(res["us"], .5), "p99": pc(res["us"], .99)}, "errors": res["errors"]}
    rnd = random.Random(SEEDS["bootstrap"])
    pairs = [(int(x["t"] // BIN)) for x in b]
    m["lead"] = lead(set(pairs), act, y_bins, rnd)
    m["lead_ohne_failure"] = lead({int(x["t"] // BIN) for x in b if x["concept"] != "failure"}, act, y_bins, random.Random(SEEDS["bootstrap"]))
    m["flicker_ci"] = ci_pairs(seq, random.Random(SEEDS["bootstrap"]))
    return m


def ci_pairs(seq, rnd, B=1000):
    p = [a != c for a, c in zip(seq, seq[1:])]
    if len(p) < 10:
        return None
    v = sorted(sum(rnd.choice(p) for _ in p) / len(p) for _ in range(B))
    return [v[25], v[974]]


def lead(bset, act, y, rnd, B=1000):
    """does a broadcast in the active 300 s bin t predict that the NEXT active bin holds an accepted veto post? lift = precision / base rate, block bootstrap CI, permutation p"""
    pred = [a in bset for a in act[:-1]]
    out = [act[i + 1] in y for i in range(len(pred))]
    def stat(idx):
        tp = sum(1 for i in idx if pred[i] and out[i]); n = sum(1 for i in idx if pred[i]); base = sum(1 for i in idx if out[i]) / max(1, len(idx))
        return (tp / n / base) if n and base else None
    idx = list(range(len(pred)))
    tp = sum(1 for i in idx if pred[i] and out[i]); fp = sum(1 for i in idx if pred[i] and not out[i])
    r = {"tp": tp, "fp": fp, "pred_bins": tp + fp, "bins": len(idx), "base_rate": sum(out) / max(1, len(out)), "precision": (tp / (tp + fp)) if tp + fp else None, "lift": stat(idx)}
    if tp + fp >= 5 and r["lift"] is not None:
        vs = []
        for _ in range(B):
            s = []
            while len(s) < len(idx):
                st = rnd.randrange(len(idx)); s += idx[st:st + BLOCK]
            v = stat(s[:len(idx)])
            if v is not None:
                vs.append(v)
        vs.sort()
        r["lift_ci"] = [vs[int(.025 * len(vs))], vs[min(len(vs) - 1, int(.975 * len(vs)))]] if len(vs) > 50 else None
        g, ge = random.Random(SEEDS["permutation"]), 0
        for _ in range(300):
            s = pred[:]; g.shuffle(s)
            n = sum(s); base = r["base_rate"]
            pr = (sum(1 for a, o in zip(s, out) if a and o) / n) if n else 0
            ge += (pr / base if base else 0) >= r["lift"]
        r["perm_p"] = (ge + 1) / 301
    else:
        r["lift_ci"], r["perm_p"] = None, None
    return r


def split(posts, frames, lo, hi):
    return [p for p in posts if lo <= p["ts"] < hi], [f for f in frames if lo <= f[0] < hi]


def events_of(posts, frames, with_grid):
    ev = [(p["ts"], "post", p) for p in posts if p["src"] != "ohne"]
    if with_grid:
        for k, f in enumerate(frames):
            if not f[1]:
                th = f[4] or 1e-9
                ev.append((f[0], "grid", dict(id="%d" % k, concept=CELL.get(f[2], "context"), sig=clamp(f[3] / (2 * th), 0.01, 1.0), sev=clamp((f[3] - th) / (2 * th), 0.0, 1.0))))
    ev.sort(key=lambda e: e[0])
    return ev


def evaluate(posts, frames, params, with_grid, all_posts_in_range):
    act = sorted({int(p["ts"] // BIN) for p in all_posts_in_range} | {int(f[0] // BIN) for f in frames})
    y = {int(p["ts"] // BIN) for p in all_posts_in_range if p["kind"] in VETO_OUT}
    ev = events_of(posts, frames, with_grid)
    n_posts = sum(1 for p in posts if p["src"] != "ohne")
    return metrics(run_fas(ev, params), n_posts, act, y)


def gates(m):
    G = P["gates"]
    g = {"F1_flood": m["flood_per_100_posts"] <= G["flood_per_100_posts_max"], "F2_repeat": (m["repeat_rate"] or 0) <= G["repeat_rate_max"],
         "F3_flicker": m["flicker"] is not None and m["flicker"] <= G["flicker_max"] and (m["monopoly"] or 0) <= G["monopoly_max"],
         "F4_latency": (m["latency_observe_us"]["p99"] or 0) < G["latency_p99_us_max"], "F5_errors": m["errors"] == 0}
    l = m["lead"]
    g["F6_information"] = bool(l.get("lift_ci") and l["lift_ci"][0] > 1 and l["perm_p"] is not None and l["perm_p"] < .05)
    return g


def main(a):
    smoke = "--smoke" in a
    d, rows, posts = load()
    frames = d["frames"]
    tmid = statistics.median(p["ts"] for p in posts)
    lo, hi = min(p["ts"] for p in posts) - 1, max(p["ts"] for p in posts) + 1
    PA, FA = split(posts, frames, lo, tmid)
    PB, FB = split(posts, frames, tmid, hi)
    res = {"prereg": P["name"], "t_mid": tmid, "provenance": dict(collections.Counter(p["src"] for p in posts)), "posts": len(posts)}
    grid_pts = [dict(sig_min=s, gap=g, window=P["grid"]["window"], sev_jump=P["grid"]["sev_jump"]) for s in P["grid"]["sig_min"] for g in P["grid"]["gap"]]
    res["half_A"] = {"baseline_no_debounce": evaluate(PA, FA, None, False, PA)}
    cal = []
    for p in grid_pts:
        m = evaluate(PA, FA, p, False, PA)
        cal.append({"params": p, "m": m})
    res["half_A"]["grid"] = cal
    R = P["selection"]
    ok = [c for c in cal if c["m"]["flood_per_100_posts"] <= R["flood_max"] and (c["m"]["repeat_rate"] or 0) <= R["repeat_max"] and (c["m"]["flicker"] if c["m"]["flicker"] is not None else 0) <= R["flicker_max"]]
    key = lambda c: ((c["m"]["lead"]["lift"] or 0.0), c["m"]["fed"])
    if ok:
        chosen, why = max(ok, key=key), "max lift on half A among points meeting flood/repeat/flicker limits; tie -> more fed"
    else:
        chosen, why = min(cal, key=lambda c: c["m"]["flood_per_100_posts"]), "NO grid point met the limits: fallback = lowest flood"
    res["chosen"] = {"params": chosen["params"], "why": why, "qualified": len(ok)}
    if smoke:
        res["smoke"] = True
        print(json.dumps({"smoke": True, "chosen": res["chosen"], "A_baseline": res["half_A"]["baseline_no_debounce"]["flood_per_100_posts"]}))
        return
    pc_ = chosen["params"]
    mB = evaluate(PB, FB, pc_, False, PB)
    mBg = evaluate(PB, FB, pc_, True, PB)
    res["half_B"] = {"baseline_no_debounce": evaluate(PB, FB, None, False, PB), "chosen": mB, "chosen_with_grid": mBg, "default_P0": evaluate(PB, FB, dict(D.DEFAULTS), False, PB),
                     "grid_frames_B": {"total": len(FB), "non_abstain": sum(1 for f in FB if not f[1])}}
    res["gates"] = gates(mB)
    res["gates_with_grid"] = gates(mBg)
    g = res["gates"]
    res["verdict"] = "FAS2_INFORMATIV" if all(g.values()) else ("FAS2_ENTPRELLT_NULL" if all(v for k, v in g.items() if k != "F6_information") else "FAS2_NICHT_ERREICHT")
    out = a[a.index("--out") + 1] if "--out" in a else os.path.join(HERE, "live", "fas2_result.json")
    json.dump(res, open(out, "w"), indent=1, sort_keys=True)
    print(json.dumps({"chosen": res["chosen"], "gates": g, "verdict": res["verdict"], "out": out}))


if __name__ == "__main__":
    main(sys.argv[1:])
