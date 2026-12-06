#!/usr/bin/env python3
"""Pre-registered bench for the bio-gwt mechanisms (docs/BIO_GWT_SPEC.md). Synthetic tasks with known truth, fixed seeds.
Prints JSON {B1..B5 (+B2b = confirmatory rerun of B2 with a=0.6 on fresh seeds 1000+, chosen AFTER the exploratory sweep showed an effect: a forking path, stated): {verdict: PASS|NULL|HARM, ...metrics}}. --quick = fewer episodes (same code path). Criteria are copied from the spec, not tuned."""
import json, math, random, statistics, sys
import mgd_gwt as G
import mgd_bio_ignition as I
import mgd_bio_habit as H
import mgd_bio_neuromod as N
import mgd_bio_homeo as HO
import mgd_bio_allostat as A

QUICK = "--quick" in sys.argv


def n_(full, quick):
    return quick if QUICK else full


def b1():
    rng, n = random.Random(101), n_(500, 150)
    acc_i = acc_b = fl_i = fl_b = acc_e = fl_e = 0
    for sd in range(n):
        seq = [{"a": max(0.0, 0.35 + rng.gauss(0, 0.25)), "b": max(0.0, 0.20 + rng.gauss(0, 0.25))} for _ in range(30)]
        ig = I.Ignition(seed=sd)
        tops = []
        for s in seq:
            x = ig.step(s)["x"]
            tops.append(x.get("a", 0.0) > x.get("b", 0.0))
        base = [s["a"] > s["b"] for s in seq]
        ea = eb = 0.0; em = []
        for s_ in seq:
            ea += 0.2 * (s_['a'] - ea); eb += 0.2 * (s_['b'] - eb); em.append(ea > eb)
        acc_e += em[-1]; fl_e += sum(em[i] != em[i - 1] for i in range(1, 30))
        acc_i += tops[-1]; acc_b += base[-1]
        fl_i += sum(tops[i] != tops[i - 1] for i in range(1, 30)); fl_b += sum(base[i] != base[i - 1] for i in range(1, 30))
    ai, ab, fi, fb = acc_i / n, acc_b / n, fl_i / n, fl_b / n
    v = "PASS" if ai >= ab + 0.05 and fi <= 0.5 * fb else "HARM" if ai < ab - 0.02 else "NULL"
    return {"verdict": v, "acc_ignition": ai, "acc_baseline": ab, "flicker_ignition": fi, "flicker_baseline": fb, "exploratory_acc_ema_baseline": acc_e / n, "exploratory_flicker_ema_baseline": fl_e / n, "n": n}


def b2(a_bio=0.35, seed0=0):
    n_turns = n_(400, 300)
    prompt = "build pipeline status runner health report"
    amb = {"id": "amb", "payload": "pipeline status nominal runner healthy nothing changed overnight deployment queue empty"}
    rare = {"id": "rare", "payload": "runner health degraded pipeline build failing disk quota exceeded urgent investigate cache volume"}
    crit = {"id": "crit", "payload": "build pipeline status report failure production runner health critical outage rollback required now"}

    def arm(bio, seed, a=0.35):
        rng = random.Random(seed); recent = []; hab = H.Habituation(a=a)
        slots = {"amb": 0, "rare": 0, "crit": 0}; present = {"rare": 0, "crit": 0}
        for t in range(n_turns):
            c = [amb]
            if rng.random() < 0.05: c.append(rare); present["rare"] += 1
            if t % 10 == 9: c.append(crit); present["crit"] += 1
            rc = {}
            for i in recent[-50:]: rc[i] = rc.get(i, 0) + 1
            prior = None
            if bio:
                prior = lambda cd, t=t: hab.gain(cd["id"], float(t)) - 1.0
            sc = G.compete(c, prompt, rc or None, None, prior)
            adm = [s for s in sc if s["admitted"]]
            if adm:
                top = adm[0]["cand"]["id"]; slots[top] += 1; recent.append(top)
            for cd in c:  # every present stimulus is perceived (and habituates), also if not broadcast
                hab.present(cd["id"], float(t), 1.0)
        return slots, present
    seeds = n_(30, 10); res = {False: [0, 0, 0], True: [0, 0, 0]}; tot = [0, 0]
    for bio in (False, True):
        for sd in range(seeds):
            s, p = arm(bio, sd + seed0, a_bio)
            res[bio][0] += s["amb"]; res[bio][1] += s["rare"]; res[bio][2] += s["crit"]
            if not bio: tot[0] += p["rare"]; tot[1] += p["crit"]
    amb_b, amb_o = res[False][0] / (seeds * n_turns), res[True][0] / (seeds * n_turns)
    rare_b, rare_o = res[False][1] / max(1, tot[0]), res[True][1] / max(1, tot[0])
    crit_b, crit_o = res[False][2] / max(1, tot[1]), res[True][2] / max(1, tot[1])
    drop = (amb_b - amb_o) / amb_b if amb_b > 0 else 0.0
    v = "PASS" if drop >= 0.20 and rare_o >= rare_b - 0.01 else "HARM" if rare_o < rare_b - 0.05 else "NULL"
    sweep = {}
    for a_ in (0.6, 0.9):
        sh = [0, 0, 0]
        for sd in range(seeds):
            sl, _ = arm(True, sd, a_); sh[0] += sl["amb"]; sh[1] += sl["rare"]; sh[2] += sl["crit"]
        sweep[str(a_)] = {"ambient_share": sh[0] / (seeds * n_turns), "rare_hit": sh[1] / max(1, tot[0]), "crit_hit": sh[2] / max(1, tot[1])}
    return {"verdict": v, "a_bio": a_bio, "seed0": seed0, "exploratory_sweep_a_not_for_verdict": sweep if a_bio == 0.35 else {}, "ambient_share_base": amb_b, "ambient_share_bio": amb_o, "ambient_drop_rel": drop,
            "rare_hit_base": rare_b, "rare_hit_bio": rare_o, "exploratory_crit_hit_base": crit_b, "exploratory_crit_hit_bio": crit_o}


def _bandit(bio, swap, seed, turns=400):
    rng = random.Random(seed); p = dict(G.PARAMS); st = {"boosts": {}}; words = ["alpha", "beta", "gamma"]
    nm = N.Neuromod(); acc = []
    for t in range(turns):
        useful = "A" if (not swap or t < turns // 2) else "B"
        for k in st["boosts"].values(): k["boost"] *= p["decay"]
        score = {c: sum(st["boosts"].get(G.boost_key(w, c), {"boost": 0.0})["boost"] for w in words) / 3 for c in ("A", "B")}
        pick = rng.choice("AB") if rng.random() < 0.1 or abs(score["A"] - score["B"]) < 1e-9 else max(score, key=score.get)
        if swap and turns // 2 <= t < turns // 2 + 60: acc.append(pick == useful)
        if not swap and turns // 2 <= t < turns // 2 + 60: acc.append(pick == useful)
        for c in ("A", "B"):  # both admitted (cap 3): both observed
            cited = rng.random() < (0.9 if c == useful else 0.1)
            q = dict(p)
            if bio:
                pred = score[c]; o = nm.observe(min(1.0, max(0.0, pred)), 1.0 if cited else 0.0) if c == pick else None
                s = nm.alpha_scale()
                q["alpha_up"], q["alpha_down"] = min(1.0, p["alpha_up"] * s), min(1.0, p["alpha_down"] * s)
            G.apply_reward(q, st, words, c, cited, "t")
        st["boosts"] = {k: e for k, e in st["boosts"].items() if e["boost"] >= p["learn_min"]}
    return statistics.mean(acc)


def b3():
    seeds = n_(200, 40)
    sw_b = statistics.mean(_bandit(False, True, s) for s in range(seeds)); sw_o = statistics.mean(_bandit(True, True, s) for s in range(seeds))
    st_b = statistics.mean(_bandit(False, False, s) for s in range(seeds)); st_o = statistics.mean(_bandit(True, False, s) for s in range(seeds))
    v = "PASS" if sw_o - sw_b >= 0.05 and st_b - st_o <= 0.01 else "HARM" if (sw_o < sw_b - 0.02 or st_b - st_o > 0.03) else "NULL"
    return {"verdict": v, "swap_base": sw_b, "swap_bio": sw_o, "stationary_base": st_b, "stationary_bio": st_o, "seeds": seeds}


def _spearman(a, b):
    def rk(x):
        o = sorted(range(len(x)), key=lambda i: x[i]); r = [0.0] * len(x)
        for k, i in enumerate(o): r[i] = k
        return r
    ra, rb = rk(a), rk(b); ma, mb = statistics.mean(ra), statistics.mean(rb)
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb)); den = math.sqrt(sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb))
    return num / den if den else 0.0


def _homeo(bio, seed, turns=600, gate=False):
    rng = random.Random(seed); p = dict(G.PARAMS); st = {"boosts": {}}; ids = ["c%02d" % i for i in range(30)]
    util = {c: (0.8 if i < 5 else 0.1) for i, c in enumerate(ids)}; eps = []; sp = HO.SleepPressure()
    for t in range(turns):
        if t == turns // 2: util = {c: (0.8 if i >= 25 else 0.1) for i, c in enumerate(ids)}  # drift: useful set changes
        words = rng.sample(["w%d" % i for i in range(12)], 3)
        for e in st["boosts"].values(): e["boost"] *= p["decay"]
        for c in rng.sample(ids, 6):
            cited = rng.random() < util[c]
            pred = sum(st["boosts"].get(G.boost_key(w, c), {"boost": 0.0})["boost"] for w in words) / 3
            eps.append({"id": len(eps), "words": words, "cid": c, "cited": cited, "rpe": abs((1.0 if cited else 0.0) - pred)})
            G.apply_reward(p, st, words, c, cited, "t")
        st["boosts"] = {k: e for k, e in st["boosts"].items() if e["boost"] >= p["learn_min"]}
        if bio:
            m = {k: e["boost"] for k, e in st["boosts"].items()}
            for k, v in HO.synaptic_scale(m, target_mean=0.35, rate=0.1).items(): st["boosts"][k]["boost"] = v
            sp.add_activity(6)
            if sp.due():
                for _ in range(6):
                    for ep in HO.replay_schedule(eps[-200:], 8, rng):
                        G.apply_reward(p, st, ep["words"], ep["cid"], ep["cited"], "t")
                m = HO.shy_downscale({k: e["boost"] for k, e in st["boosts"].items()}, factor=0.85, prune_below=p["learn_min"])
                st["boosts"] = {k: dict(st["boosts"][k], boost=v) for k, v in m.items()}
                if gate: st["boosts"], _ = HO.dream_gate(st["boosts"])
                for _ in range(100): sp.sleep_step()
    per = {c: [] for c in ids}
    for k, e in st["boosts"].items(): per[k.split("\x00")[1]].append(e["boost"])
    score = [sum(per[c]) for c in ids]; tot = sum(score) or 1.0
    return len(st["boosts"]), max(score) / tot, _spearman(score, [util[c] for c in ids])


def b4():
    seeds = n_(40, 10); r = {False: [], True: []}
    for bio in (False, True):
        for sd in range(seeds): r[bio].append(_homeo(bio, sd))
    mean = lambda bio, i: statistics.mean(x[i] for x in r[bio])
    size_b, size_o, lock_b, lock_o, cor_b, cor_o = mean(False, 0), mean(True, 0), mean(False, 1), mean(True, 1), mean(False, 2), mean(True, 2)
    v = "PASS" if lock_o < lock_b and cor_o >= cor_b - 0.02 and size_o < size_b else "HARM" if cor_o < cor_b - 0.1 else "NULL"
    return {"verdict": v, "table_size_base": size_b, "table_size_bio": size_o, "lockin_top1_base": lock_b, "lockin_top1_bio": lock_o, "spearman_base": cor_b, "spearman_bio": cor_o}


def b4b():
    seeds = n_(40, 10); r = {"base": [], "bio": [], "dream": []}
    for sd in range(2000, 2000 + seeds):
        r["base"].append(_homeo(False, sd)); r["bio"].append(_homeo(True, sd)); r["dream"].append(_homeo(True, sd, gate=True))
    m = {k: tuple(statistics.mean(x[i] for x in v) for i in range(3)) for k, v in r.items()}
    (sb, lb, cb), (sd_, ld, cd) = m["base"], m["dream"]
    v = "PASS" if ld < lb and cd >= cb - 0.02 and sd_ < sb else "HARM" if cd < cb - 0.1 else "NULL"
    f = lambda t: {"table_size": t[0], "lockin_top1": t[1], "spearman": t[2]}
    return {"verdict": v, "seeds": "2000..%d" % (1999 + seeds), "base": f(m["base"]), "bio_no_gate": f(m["bio"]), "dream_gate": f(m["dream"])}


def b7(window=4, extinction=0, reappear=False):
    """Dual-route appraisal (pre-registered in docs/BIO_GWT_SPEC.md, B7). Seeds 7000.. fixed."""
    import mgd_bio_appraisal as AP
    n = n_(400, 100); s0 = 7400 if reappear else 7000; Ls = []; Ld = []; Rs = []; Rd = []; Td = []; Ts = []; RS = []; RD = []
    for sd in range(s0, s0 + n):
        rng = random.Random(sd); t_c = rng.randint(5, 25); t_d = rng.randint(5, 25)
        ign = I.Ignition(); dual = AP.DualRoute(window=window, extinction=extinction)
        lat_s = lat_d = lat_ds = lat_dd = None; dec_s = []; dec_d = []
        for t in range(60 if reappear else 40):
            inp = {"crit": max(0.0, rng.gauss(0.6, 0.25)) if t >= t_c else max(0.0, rng.gauss(0.05, 0.25)),
                   "decoy": max(0.0, rng.gauss(0.6 if reappear and t >= t_d + 15 else 0.1, 0.25)) if t >= t_d else max(0.0, rng.gauss(0.05, 0.25))}
            fast = {"crit": t >= t_c and rng.random() < 0.9, "decoy": t >= t_d}
            for i in range(4):
                inp["n%d" % i] = max(0.0, rng.gauss(0.05, 0.25)); fast["n%d" % i] = rng.random() < 0.05
            slow = ign.step(inp)["active"]; r = dual.step(fast, slow)
            if t >= t_c and lat_s is None and "crit" in slow: lat_s = t - t_c
            if t >= t_c and lat_d is None and "crit" in r["active"]: lat_d = t - t_c
            if reappear and t >= t_d + 15:
                if lat_ds is None and 'decoy' in slow: lat_ds = t - t_d - 15
                if lat_dd is None and 'decoy' in r['active'] and not (t - t_d - 15 == 0 and False): lat_dd = t - t_d - 15
            if t >= t_d: dec_s.append("decoy" in slow); dec_d.append("decoy" in r["active"])
        RS.append(lat_ds if lat_ds is not None else 60); RD.append(lat_dd if lat_dd is not None else 60); Ls.append(lat_s if lat_s is not None else 40); Ld.append(lat_d if lat_d is not None else 40)
        w = slice(window + 1, window + 6)
        Rs.append(any(dec_s[w])); Rd.append(any(dec_d[w])); Ts.append(sum(dec_s)); Td.append(sum(dec_d))
    ms, md = statistics.median(Ls), statistics.median(Ld)
    rs, rd = statistics.mean(Rs), statistics.mean(Rd); td = statistics.mean(Td)
    cap = 2 * (window + 1) if extinction else window + 1
    v = "PASS" if md <= 0.5 * ms and rd <= rs + 0.02 and td <= cap else "HARM" if rd > rs + 0.10 else "NULL"
    if reappear:
        return {"reappear_median_latency_slow": statistics.median(RS), "reappear_median_latency_dual": statistics.median(RD), "n": n}
    return {"verdict": v, "window": window, "extinction": extinction, "n": n, "median_latency_slow": ms, "median_latency_dual": md, "retained_false_alarm_slow": rs,
            "retained_false_alarm_dual": rd, "decoy_turns_slow": statistics.mean(Ts), "decoy_turns_dual": td}


def _delayed(bio, seed, d_max, turns=600, eps=0.3, tau=3.0):
    import mgd_bio_stdp as ST
    rng = random.Random(seed); p = dict(G.PARAMS); st = {"boosts": {}}; tr = ST.Trace(tau=tau); pend = []; shown = None; hist = []; good = 0; cnt = 0
    key = lambda c: G.boost_key("w", c)
    for t in range(turns):
        b = {c: st["boosts"].get(key(c), {"boost": 0.0})["boost"] for c in "ab"}
        greedy = "a" if b["a"] > b["b"] else "b" if b["b"] > b["a"] else rng.choice("ab")
        c = rng.choice("ab") if rng.random() < eps else greedy
        if t >= 400: good += greedy == "a"; cnt += 1
        tr.present(c, t); shown = c; hist.append(c)
        r = 1 if rng.random() < (0.8 if c == "a" else 0.2) else 0
        pend.append((t + (rng.randint(1, d_max) if d_max else 0), r, c))
        for item in [x for x in pend if x[0] <= t]:
            pend.remove(item); _, r2, c0 = item
            if bio == "lag1":
                G.apply_reward(p, st, ["w"], hist[-2] if len(hist) > 1 else shown, bool(r2), "t")
            elif bio == "tagged":
                G.apply_reward(p, st, ["w"], c0, bool(r2), "t")
            elif not bio:
                G.apply_reward(p, st, ["w"], shown, bool(r2), "t")
            else:
                for cc, w in (tr.credit(t + 0.5 if d_max == 0 else t).items() or [(c0, 1.0)]):
                    pw = dict(p, alpha_up=p["alpha_up"] * w, alpha_down=p["alpha_down"] * w)
                    G.apply_reward(pw, st, ["w"], cc, bool(r2), "t")
    return good / cnt


def b8():
    n = n_(200, 50); seeds = range(8000, 8000 + n)
    m = lambda bio, d: statistics.mean(_delayed(bio, sd, d) for sd in seeds)
    base, bio, cb, co = m(False, 3), m(True, 3), m(False, 0), m(True, 0)
    v = "PASS" if bio >= base + 0.05 and co >= cb - 0.01 else "HARM" if co < cb - 0.03 else "NULL"
    sweep = {}
    for tau in (0.3, 1.0, 3.0):
        mm = lambda d: statistics.mean(_delayed(True, sd, d, tau=tau) for sd in range(8000, 8000 + min(n, 60)))
        sweep[str(tau)] = {"delayed": mm(3), "immediate": mm(0)}
    lag1 = {"delayed": statistics.mean(_delayed("lag1", sd, 3) for sd in range(8000, 8060)), "immediate": statistics.mean(_delayed("lag1", sd, 0) for sd in range(8000, 8060))}
    sweep["fixed_lag1_baseline"] = lag1
    return {"verdict": v, "delayed_base": base, "delayed_bio": bio, "immediate_control_base": cb, "immediate_control_bio": co, "n": n,
            "exploratory_tau_sweep_not_for_verdict": sweep}


def b9():
    n = n_(200, 50); seeds = range(8000, 8000 + n)
    m = lambda mode, d: statistics.mean(_delayed(mode, sd, d) for sd in seeds)
    base3, tag3, base0, tag0 = m(False, 3), m("tagged", 3), m(False, 0), m("tagged", 0)
    v = "PASS" if tag3 >= base3 + 0.05 and tag0 >= base0 - 0.01 else "HARM" if tag0 < base0 - 0.03 else "NULL"
    return {"verdict": v, "delayed_naive": base3, "delayed_tagged": tag3, "immediate_naive": base0, "immediate_tagged": tag0,
            "reported_lag1_delayed": m("lag1", 3), "reported_trace_tau1_delayed": statistics.mean(_delayed(True, sd, 3, tau=1.0) for sd in seeds), "n": n}


def b10():
    import mgd_bio_critical as C
    def run(control, seed, steps=1500, N=200, rate=0.05):
        rng = random.Random(seed); ctl = C.GainControl(rate=rate); br = C.Branching(); gain = 1.0; act = set(rng.sample(range(N), 3)); inb = sat = sil = cnt = 0
        for t in range(steps):
            s_env = 0.8 if t < 500 else 1.25 if t < 1000 else 0.7
            p = min(1.0, gain * s_env / 5.0); new = set()
            for _ in act:
                for _k in range(5):
                    if rng.random() < p: new.add(rng.randrange(N))
            lam = math.exp(-0.5); k = 0; q = rng.random(); c = lam
            while q > c and k < 20: k += 1; lam = lam * 0.5 / k; c += lam
            for _ in range(k): new.add(rng.randrange(N))
            act = new; a = len(act)
            if control:
                br.observe(a); gain = ctl.update(br.sigma())
            if t >= 100:
                cnt += 1; inb += 0.85 <= gain * s_env <= 1.15; sat += a >= 0.5 * N; sil += a <= 1
        return inb / cnt, sat / cnt, sil / cnt
    n = n_(100, 20); r = {c: [run(c, 9000 + i) for i in range(n)] for c in (False, True)}
    mm = lambda c, i: statistics.mean(x[i] for x in r[c])
    ib, sb, lb, ic, sc, lc = mm(False, 0), mm(False, 1), mm(False, 2), mm(True, 0), mm(True, 1), mm(True, 2)
    v = "PASS" if ic >= ib + 0.20 and sc <= sb and lc <= lb + 0.02 else "HARM" if sc > sb + 0.05 else "NULL"
    sweep = {}
    for rt in (0.01, 0.003):
        rr = [run(True, 9000 + i, rate=rt) for i in range(min(n, 30))]
        sweep[str(rt)] = {"in_band": statistics.mean(x[0] for x in rr), "saturated": statistics.mean(x[1] for x in rr), "silent": statistics.mean(x[2] for x in rr)}
    return {"verdict": v, "in_band_base": ib, "in_band_control": ic, "saturated_base": sb, "saturated_control": sc, "silent_base": lb, "silent_control": lc, "n": n,
            "exploratory_rate_sweep_not_for_verdict": sweep}


def b11():
    import mgd_bio_resolve as R
    n = n_(300, 80); steps = 300

    def stream(kind, rng):
        bg = lambda: max(0.0, rng.gauss(0.8 if kind == "chronic" else 0.3, 0.2 if kind == "chronic" else 0.1))
        xs = [bg() for _ in range(steps)]; t0 = rng.randint(40, 120)
        if kind == "real":
            for t in range(t0, t0 + 20): xs[t] = max(0.0, rng.gauss(2.0, 0.1))
        if kind == "flap":
            for t in range(t0, t0 + 60, 6): xs[t] = 2.5
        return xs, t0

    def run_bio(xs):
        r = R.Resolver(); ev = []
        for t, x in enumerate(xs):
            e = r.step(x)["event"]
            if e: ev.append((t, e))
        return ev

    def run_base(xs):
        ev = []; cool = 0; act = False
        for t, x in enumerate(xs):
            cool = max(0, cool - 1)
            if x >= 1.5 and cool == 0: ev.append((t, "alert")); cool = 5; act = True
            elif act and x < 0.5: ev.append((t, "resolved")); act = False
        return ev

    out = {}
    for name, fn in (("base", run_base), ("bio", run_bio)):
        det = []; lat = []; q = []; fl = []; ch = []
        for i in range(n):
            xs, t0 = stream("real", random.Random(11000 + i)); ev = fn(xs); al = [t for t, e in ev if e == "alert" and t0 <= t <= t0 + 30]
            det.append(1 if al else 0)
            if al:
                lat.append(al[0] - t0); rs = [t for t, e in ev if e == "resolved" and t >= t0 + 20]
                q.append((rs[0] - (t0 + 20)) if rs else steps)
            xs, t0 = stream("flap", random.Random(11000 + i)); fl.append(sum(1 for t, e in fn(xs) if e == "alert" and t >= t0))
            xs, t0 = stream("chronic", random.Random(11000 + i)); ch.append(sum(1 for t, e in fn(xs) if e == "alert"))
        out[name] = {"detect": statistics.mean(det), "latency": statistics.mean(lat) if lat else None, "resolve_delay": statistics.mean(q) if q else None, "flap_alerts": statistics.mean(fl), "chronic_alerts": statistics.mean(ch)}
    b, o = out["base"], out["bio"]
    ok = o["detect"] >= 0.98 and o["latency"] is not None and o["latency"] <= b["latency"] + 1 and o["flap_alerts"] <= 0.5 * b["flap_alerts"] and o["chronic_alerts"] <= b["chronic_alerts"] and o["resolve_delay"] <= b["resolve_delay"] + 2
    v = "PASS" if ok else "HARM" if o["detect"] < 0.9 else "NULL"
    return {"verdict": v, "n": n, "base": b, "bio": o}


def b12():
    import mgd_bio_spontaneous as SP
    n = n_(200, 50)
    def run(uniform, seed):
        sp = SP.Spontaneous(seed=seed); mem = {("u%d" % i): 0.30 for i in range(10)}; mem.update({("j%d" % i): 0.10 for i in range(30)})
        flat = {k: 0.25 for k in mem}; em = []; intr = 0
        for t in range(400):
            load = 0.9 if (t // 50) % 2 == 0 else 0.05
            got = sp.step(flat if uniform else mem, load)
            if got is not None:
                em.append(got); intr += load >= 0.8
        return em, intr
    res = {}
    for name, uni in (("base", True), ("bio", False)):
        sh = []; cov = []; intr = 0
        for i in range(n):
            em, it = run(uni, 12000 + i); intr += it
            if em: sh.append(sum(1 for e in em if e.startswith("u")) / len(em))
            cov.append(len({e for e in em if e.startswith("u")}))
        res[name] = {"useful_share": statistics.mean(sh), "coverage": statistics.mean(cov), "intrusions": intr}
    b, o = res["base"], res["bio"]
    v = "PASS" if o["intrusions"] == 0 and o["useful_share"] >= b["useful_share"] + 0.15 and o["coverage"] >= b["coverage"] else "HARM" if o["intrusions"] > 0 else "NULL"
    return {"verdict": v, "n": n, "base": b, "bio": o}


def b5_real(limit=0.6, horizon=8):
    """Exploratory: recorded 1-min body series (agentzero unified.db f2_koerperpflege, ram used = 1 - ram_frei_anteil, read-only). Limit fixed before looking at alerts."""
    import os, sqlite3
    p = os.path.expanduser("~/.local/share/agentzero/unified.db")
    if not os.path.exists(p):
        return {"verdict": "NULL", "note": "series not available"}
    c = sqlite3.connect("file:" + p + "?mode=ro", uri=True, timeout=5)
    xs = [r[0] for r in c.execute("select 1-ram_frei_anteil from f2_koerperpflege where ram_frei_anteil is not null order by ts")]
    a = A.Allostat(limit=limit, horizon=horizon); alerts = []; cross = []; below = 99
    for t, x in enumerate(xs):
        r = a.observe(x)
        if r["alert"] and x < limit and (not alerts or t - alerts[-1] > horizon): alerts.append(t)  # only pre-breach alerts count (alerts while already above the limit are reactive)
        if x >= limit and below >= 30: cross.append(t)
        below = below + 1 if x < limit else 0
    leads = []
    for ct in cross:
        prior = [t for t in alerts if ct - horizon - 2 <= t <= ct]
        leads.append(ct - min(prior) if prior else None)
    tp = sum(1 for t in alerts if any(0 <= ct - t <= horizon + 2 for ct in cross))
    hit = [l for l in leads if l is not None]
    return {"samples": len(xs), "crossings": len(cross), "alert_episodes": len(alerts), "alerts_followed_by_crossing": tp,
            "precision": tp / max(1, len(alerts)), "crossings_with_prior_alert": len(hit), "median_lead_steps_when_alerted": statistics.median(hit) if hit else None,
            "note": "exploratory, not part of the B5 verdict; 1 step = 1 minute"}


def b5():
    n = n_(200, 80); rng = random.Random(505); leads = []; fa = nfa = 0
    for ep in range(n):
        breach = ep % 2 == 0; a = A.Allostat(limit=1.0, horizon=8); x = 0.3; first = cross = None
        for t in range(150):
            x = 0.3 + (0.01 * (t - 40) if (breach and t > 40) else 0.0) + rng.gauss(0, 0.04)
            r = a.observe(x)
            if r["alert"] and first is None: first = t
            if breach and x >= 1.0 and cross is None: cross = t; break
        if breach and cross is not None and first is not None: leads.append(cross - first)
        if breach and cross is not None and first is None: leads.append(0)
        if not breach: nfa += 1; fa += first is not None
    med = statistics.median(leads) if leads else 0; far = fa / max(1, nfa)
    v = "PASS" if med >= 3 and far <= 0.02 else "HARM" if far > 0.10 else "NULL"
    return {"verdict": v, "median_lead_steps": med, "false_alert_rate": far, "breach_episodes": len(leads), "real_series_exploratory": b5_real()}


def b6(rearm=0.25, _sens=True):
    """Toy latch (pre-registered in docs/BIO_GWT_SPEC.md, B6). Variants V0 hysteresis, V1 decaying post-fire threshold penalty, V2 habituation."""
    def run(variant, schedule, steps=200, seed=0, rearm=0.25):
        rng = random.Random(seed); A = 0.0; armed = True; refr = 0; pen = 0.0; hab = H.Habituation(a=0.6, tau_rec=30.0); fires = []
        for t in range(steps):
            inp = schedule(t, rng)  # {channel: strength}
            drive = 0.0; contrib = {}
            for ch, st in inp.items():
                g = hab.gain(ch, float(t)) if variant == "V2" else 1.0
                contrib[ch] = st * g; drive += st * g
                if variant == "V2": hab.present(ch, float(t), st)
            A += 0.3 * (2.5 * min(1.0, drive) - A)
            if variant == "V1": pen *= math.exp(-1 / 15.0)
            theta = 1.0 + (pen if variant == "V1" else 0.0)
            refr = max(0, refr - 1)
            if variant != "V1" and not armed and A <= rearm: armed = True
            if refr == 0 and A >= theta and (armed or variant == "V1"):
                mx = max(contrib.values()) if contrib else 0.0; fires.append((t, {c for c, v in contrib.items() if v >= 0.5 * mx})); refr = 3
                if variant == "V1": pen += 3.0
                else: armed = False
        return fires
    sched_pf = lambda t, r: {"f": 1.0} | ({"g": 1.0} if t >= 100 else {})
    def tv(t, r): return {"n%d" % t: 1.0} if r.random() < 0.3 else {}
    out, N0 = {}, None
    for v in ("V0", "V1", "V2"):
        fr = run(v, sched_pf, rearm=rearm)
        F = sum(1 for t, c in fr if t < 100)
        lg = [t - 100 for t, c in fr if t >= 100 and "g" in c]
        L = lg[0] if lg else None
        N = statistics.mean(len(run(v, tv, seed=s, rearm=rearm)) for s in range(n_(30, 10)))
        if v == "V0": N0 = N
        out[v] = {"F_persistent_fires": F, "L_new_failure_latency": L, "N_noisy_tv_fires": N}
    for v in ("V1", "V2"):
        o = out[v]
        o["verdict"] = "PASS" if 2 <= o["F_persistent_fires"] <= 12 and o["L_new_failure_latency"] is not None and o["L_new_failure_latency"] <= 5 and o["N_noisy_tv_fires"] <= N0 + 2 else "HARM" if o["N_noisy_tv_fires"] > N0 + 5 else "NULL"
    out["V0"]["verdict"] = "BASELINE"
    out["verdict"] = "PASS" if any(out[v]["verdict"] == "PASS" for v in ("V1", "V2")) else "NULL"
    if _sens:
        out["exploratory_rearm_0.3"] = b6(0.3, False)
    return out


if __name__ == "__main__":
    out = {k: f() for k, f in (("B1", b1), ("B2", b2), ("B2b", lambda: b2(0.6, 1000)), ("B3", b3), ("B4", b4), ("B4b", b4b), ("B5", b5), ("B6", b6), ("B7", b7), ("B8", b8), ("B9", b9), ("B10", b10), ("B11", b11), ("B12", b12))}
    print(json.dumps(out, indent=1, default=float))
