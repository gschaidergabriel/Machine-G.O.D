#!/usr/bin/env python3
"""mgd_loop_bench: bench adapters of the 2-hour self-improvement loop (docs/72h/LOOP.md). Pure, seeded, stdlib-only, no I/O, no network, no clock:
every adapter runs a REAL organ function (mgd_okulus_thalamus.step, mgd_gwt.compete/apply_reward, mgd_eea_math.q_step, mgd_cdaemon.epq_update/lr_next) on a synthetic stream
with fixed seeds, once with the organ constants (overlay = {}) and once with a SHADOW overlay (parameters / a mechanism that lives only in this file). The live organ files are never opened for writing.
adapter(overlay, seeds) -> {"main": {"name","value","better","floor"}, "guards": {name: {"value","better","tol"}}, "n": int}
  better = "higher"|"lower"; floor = smallest denominator for the relative gain; tol = allowed absolute regression of a guard.
Synthetic streams only: a PASS here is a proposal for a patch, not evidence about the live system (stated in LOOP.md)."""
import math, os, random, sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (os.environ.get("MGD_OPT"), "/opt/mgd", os.path.join(HERE, "..", "guest", "opt", "mgd"), os.path.join(HERE, "..")):
    if _p and os.path.isdir(_p) and _p not in sys.path:
        sys.path.append(_p)
import mgd_okulus_thalamus as T
import mgd_gwt as G
import mgd_eea_math as EM
import mgd_cdaemon as CD
import mgd_overlay_live as OL
import mgd_bio_habit as BH
import mgd_eea_pc as EPC
import mgd_eea_replay as ERP
import mgd_epq_allo as EAL


def _mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else 0.0


def _spec(name, value, better, floor=0.02):
    return {"name": name, "value": round(value, 6), "better": better, "floor": floor}


def _guard(value, better, tol):
    return {"value": round(value, 6), "better": better, "tol": tol}


# ============================================================ thalamus: habituation (Rankin 2009) + predictive baseline
def _stream(seed, n=720):
    """novelty stream of the channel sicht_neu at dt=30 s: ambient = jitter + a clock tick every 20 steps (+0.15); rare real events (x~0.5); rare bursts (x~0.9)"""
    r = random.Random(seed)
    xs, lab = [], []
    nxt_e, nxt_b = r.randint(40, 80), r.randint(150, 250)
    for i in range(n):
        noisy = (i // 90) % 3 == 1                              # every third 90-step phase: a busy screen (new app, scrolling): larger jitter, still ambient
        x, l = max(0.0, 0.10 + (0.10 if noisy else 0.04) * r.gauss(0, 1)), "ambient"
        if i % 20 == 0:
            x += 0.15
        if i == nxt_b:
            x, l, nxt_b = 0.9 + 0.05 * r.random(), "burst", i + r.randint(150, 250)
        elif i == nxt_e:
            x, l, nxt_e = 0.45 + 0.1 * r.random(), "event", i + r.randint(40, 100)
        xs.append(x)
        lab.append(l)
    return xs, lab


def _detect_period(h, lo=5, hi=60):
    """lag with the largest autocorrelation of the history (None when there is no clear period)"""
    if len(h) < 3 * lo:
        return None
    m = _mean(h)
    d = [v - m for v in h]
    den = sum(v * v for v in d) or 1.0
    best, bl = 0.0, None
    for lag in range(lo, min(hi, len(h) // 2) + 1):
        c = sum(d[i] * d[i - lag] for i in range(lag, len(d))) / den
        if c > best:
            best, bl = c, lag
    return bl if best > 0.2 else None


def thalamus(overlay, seeds):
    """overlay: cfg{field:value} for sicht_neu; mode 'seasonal' (predictive coding: the channel sees the residual to a per-phase prediction, period by autocorrelation); seas_a = prediction rate"""
    cfgv = dict(vars(T.CFG["sicht_neu"]))
    cfgv.update(overlay.get("cfg", {}))
    amb, evr, bur = [], [], []
    for s in seeds:
        xs, lab = _stream(s)
        st, c = T.State(), T.Cfg(**cfgv)
        slot, hist = {}, []
        for i, (x, l) in enumerate(zip(xs, lab)):
            xin = x
            if overlay.get("mode") == "seasonal":
                hist.append(x)
                per = _detect_period(hist[-200:]) if i % 10 == 0 or "per" not in slot else slot["per"]
                slot["per"] = per
                if per:
                    k = i % per
                    pred = slot.get(("p", per, k))
                    a = overlay.get("seas_a", 0.5)
                    xin = x if pred is None else max(0.0, x - pred)
                    slot[("p", per, k)] = x if pred is None else pred + a * (x - pred)
            st, o = T.step(c, st, xin, 30.0 if i else 0.0)
            hit = bool(o["relay"] or o["burst"]) if i >= 3 else False
            (amb if l == "ambient" else evr if l == "event" else bur).append(1.0 if hit else 0.0)
    return {"main": _spec("event_recall", _mean(evr), "higher", 0.1),
            "guards": {"ambient_relay_rate": _guard(_mean(amb), "lower", 0.01), "burst_recall": _guard(_mean(bur), "higher", 0.0)}, "n": len(amb) + len(evr) + len(bur)}


# ============================================================ GWT: weights, scaling (Turrigiano), SHY down-scaling, CLS replay, LC-style gain
def _gwt_run(seed, ov, turns=400, topics=6, drift=200, rare=5):
    r = random.Random(seed)
    P = dict(G.PARAMS)
    P.update({k: ov[k] for k in ("alpha_up", "alpha_down", "decay") if k in ov})
    words = {t: ["tw%dk%d" % (t, j) for j in range(3)] for t in range(topics)}
    # good / decoy per topic: identical lexical relevance, only the learned boost tells them apart
    cands = {t: [{"id": "g%d" % t, "payload": " ".join(words[t]) + " zq%da zq%db zq%dc" % (t, t, t)}, {"id": "d%d" % t, "payload": " ".join(words[t]) + " yp%da yp%db yp%dc" % (t, t, t)}] for t in range(topics)}
    boosts, buf, last_wrong = {}, [], 0.0
    acc = {"pre": [], "post": [], "rare": [], "early": [], "bc": 0, "bc_wrong": 0, "ops": 0, "bstd": [], "breadth": 0}
    slow, use, trace = {}, {}, 0.0                               # LOOP3: slow CLS store (H20), usage counters (H24), decaying surprise trace (H25)

    def good_of(t, turn):
        return ("g%d" if (turn < drift or t == rare) else "d%d") % t

    def reward(t, cid, cited, scale=1.0):
        if ov.get("meta_beta"):                                  # H24 metaplasticity: plasticity falls with the usage history of the trace
            scale = scale / (1.0 + ov["meta_beta"] * use.get((t, cid), 0.0))
            use[(t, cid)] = use.get((t, cid), 0.0) + 1.0
        p = dict(P, alpha_up=min(1.0, P["alpha_up"] * scale), alpha_down=min(1.0, P["alpha_down"] * scale))
        st = {"boosts": {k: {"boost": v, "n": 0, "rewarded": 0, "ts": ""} for k, v in boosts.items() if k.endswith("\x00" + cid)}}
        G.apply_reward(p, st, words[t], cid, cited, "")
        for k, e in st["boosts"].items():
            boosts[k] = e["boost"]

    for turn in range(turns):
        t = r.choice([x for x in range(topics) if x != rare]) if 30 <= turn < turns - 20 else (rare if turn >= turns - 20 and turn % 2 else r.choice(range(topics)))
        if turn < 30 and t == rare and turn % 2:
            t = rare
        cs = list(cands[t])
        r.shuffle(cs)
        eff = dict(boosts)
        if ov.get("ema_slow"):                                   # H20 CLS: the slow store keeps what the fast one forgets; used boost = max(fast, mix * slow)
            for k_, v_ in slow.items():
                if ov.get("ema_mix", 0.5) * v_ > eff.get(k_, 0.0):
                    eff[k_] = ov.get("ema_mix", 0.5) * v_
        sc = G.compete(cs, " ".join(words[t]), None, eff or None)
        top = sc[0]["cand"]["id"]
        ign = True
        if ov.get("ignite_beta"):                                # H32 ignition: all-or-nothing broadcast, sigmoid of the winner's value around theta (>= 0.5 <=> value >= theta)
            ign = 1.0 / (1.0 + math.exp(-ov["ignite_beta"] * (sc[0]["value"] - ov.get("ignite_theta", 0.5)))) >= 0.5
        ok = ign and top == good_of(t, turn)
        if ign:
            acc["bc"] += 1
            acc["bc_wrong"] += 0 if ok else 1
        if 100 <= turn < drift and t != rare:
            acc["pre"].append(1.0 if ok else 0.0)
        if drift <= turn < turns - 20 and t != rare:
            acc["post"].append(1.0 if ok else 0.0)
        if drift <= turn < drift + 60 and t != rare:
            acc["early"].append(1.0 if ok else 0.0)
        if turn >= turns - 20 and t == rare:
            acc["rare"].append(1.0 if ok else 0.0)
        if ov.get("surprise_decay"):                             # H25 neuromodulator trace with decay instead of the single last miss
            gain = 1.0 + ov.get("surprise_gain", 0.0) * trace
            trace = min(1.0, ov["surprise_decay"] * trace + (0.0 if ok else 1.0))
        else:
            gain = 1.0 + ov.get("surprise_gain", 0.0) * last_wrong
        last_wrong = 0.0 if ok else 1.0
        for s_ in (sc if ign else []):
            if s_["admitted"]:
                reward(t, s_["cand"]["id"], s_["cand"]["id"] == good_of(t, turn), gain)
        buf.append((t, good_of(t, turn)))
        for k in boosts:
            boosts[k] *= P["decay"]
        if ov.get("ema_slow"):
            for w in words[t]:
                for c in cands[t]:
                    k_ = G.boost_key(w, c["id"])
                    slow[k_] = ov["ema_slow"] * slow.get(k_, 0.0) + (1.0 - ov["ema_slow"]) * boosts.get(k_, 0.0)
        if ov.get("meta_beta"):
            for k_ in use:
                use[k_] *= 0.98
        if turn % 20 == 19 and boosts:
            vs = list(boosts.values())
            m_ = _mean(vs)
            acc["bstd"].append(math.sqrt(_mean((v - m_) ** 2 for v in vs)))
        if ov.get("scale_target"):
            for w in words[t]:                                   # competitive synaptic scaling per word: the summed boost of a word stays <= target
                keys = [G.boost_key(w, c["id"]) for c in cands[t]]
                tot = sum(boosts.get(k, 0.0) for k in keys)
                if tot > ov["scale_target"]:
                    f = ov["scale_target"] / tot
                    for k in keys:
                        if k in boosts:
                            boosts[k] *= f
        if ov.get("shy_every") and turn % ov["shy_every"] == ov["shy_every"] - 1:
            for k in list(boosts):                               # sleep down-selection: everything shrinks, weak traces vanish
                boosts[k] *= ov.get("shy_factor", 0.9)
                if boosts[k] < ov.get("shy_floor", 0.02):
                    del boosts[k]
        for _ in range(int(ov.get("replay_k", 0)) if (not ov.get("replay_every") or turn % ov["replay_every"] == ov["replay_every"] - 1) else 0):              # CLS replay (H21: only at the end of a learning block every `replay_every` turns)
            acc["ops"] += 1
            if len(buf) > 5:
                weakest = min(range(topics), key=lambda tt: sum(boosts.get(G.boost_key(w, "g%d" % tt), 0.0) + boosts.get(G.boost_key(w, "d%d" % tt), 0.0) for w in words[tt]))
                ep = [e for e in buf if e[0] == weakest]
                if ep:
                    tt, gid = r.choice(ep[-20:])
                    for c in cands[tt]:
                        reward(tt, c["id"], c["id"] == gid)
    acc["breadth"] = sum(1 for v in boosts.values() if v > 0.05)
    return acc


def gwt(overlay, seeds):
    runs = [_gwt_run(s, overlay) for s in seeds]
    pre = _mean(_mean(a["pre"]) for a in runs)
    post = _mean(_mean(a["post"]) for a in runs)
    rare = _mean(_mean(a["rare"]) for a in runs)
    return {"main": _spec("adapt_retain_acc", (post + rare) / 2, "higher", 0.1),
            "guards": {"stable_acc": _guard(pre, "higher", 0.02)}, "detail": {"post": round(post, 4), "rare": round(rare, 4)}, "n": len(seeds)}


# ============================================================ EEA: pressure q and its ignition; replay consolidation = offline parameter fit on stored episodes
def _eea_inputs(seed, n=600):
    r = random.Random(seed)
    xs, inc = [], []
    starts = sorted(r.sample(range(30, n - 30, 40), 6))
    for i in range(n):
        pi, pa, pn, lr = 0.04 * r.random(), 0.03 * r.random(), 0.0, 0.0
        if any(s <= i < s + 8 for s in starts):
            pi, pa, pn, lr = 0.5 + 0.2 * r.random(), 0.2, 0.2, 1.0
        if r.random() < 0.04:
            pn, lr = 2.5, 0.0 if r.random() < 0.7 else 1.0       # noisy-TV spike: mostly unlearnable
        xs.append({"dt": 1.0, "p_info": pi, "p_aff": pa, "p_novel": pn, "learn": lr})
    return xs, starts


def _eea_eval(xs, starts, gamma, wts, on=1.0, off=0.5, refr=20):
    q, armed, last, ign = 0.0, True, -999, []
    for i, x in enumerate(xs):
        q = EM.q_step(q, x["dt"], gamma, x["p_info"], x["p_aff"], x["p_novel"], x["learn"], wts)
        if armed and q >= on and i - last >= refr:
            ign.append(i)
            last, armed = i, False
            q *= 0.5
        elif q <= off:
            armed = True
    tp = sum(1 for s in starts if any(s <= i < s + 12 for i in ign))
    fp = sum(1 for i in ign if not any(s <= i < s + 12 for s in starts))
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / len(starts) if starts else 0.0
    return (2 * prec * rec / (prec + rec) if prec + rec else 0.0), prec, rec


def eea(overlay, seeds):
    gamma, wts = overlay.get("gamma", 0.1), tuple(overlay.get("wts", (1.0, 1.0, 1.0)))
    if overlay.get("mode") == "replay_fit":                      # "sleep": fit on recorded training episodes (seeds + 1000), evaluate on the real seeds
        train = [_eea_inputs(s + 1000) for s in seeds]
        best = None
        for g in (0.05, 0.1, 0.2, 0.3, 0.5):
            for wn in (0.0, 0.25, 0.5, 1.0):
                f = _mean(_eea_eval(x, st, g, (1.0, 1.0, wn))[0] for x, st in train)
                if best is None or f > best[0] + 1e-9:
                    best = (f, g, wn)
        gamma, wts = best[1], (1.0, 1.0, best[2])
    f1, pr, rc = [], [], []
    for s in seeds:
        x, st = _eea_inputs(s)
        a, b, c = _eea_eval(x, st, gamma, wts)
        f1.append(a), pr.append(b), rc.append(c)
    return {"main": _spec("ignition_f1", _mean(f1), "higher", 0.1), "guards": {"recall": _guard(_mean(rc), "higher", 0.05)},
            "detail": {"gamma": gamma, "wts": list(wts), "precision": round(_mean(pr), 4)}, "n": len(seeds)}


# ============================================================ EPQ: allostasis (the set-point follows chronic load) and the learning-rate floor
def _epq_run(seed, ov, n=500):
    r = random.Random(seed)
    P, L, sp = [0.0] * 5, 1.0, [0.0] * 5
    floor = ov.get("lr_floor", 0.02)
    ar, tau = ov.get("allo_rate", 0.0), ov.get("allo_tau", 0.02)
    resp = {}
    for i in range(n):
        E = [r.gauss(0, 0.05) for _ in range(5)]
        if 100 <= i < 300:
            E[0] -= 0.25                                          # chronic negative drive on dim 0
        probe = {50: "pre", 280: "chronic", 450: "post"}.get(i)
        before = P[0]
        P = CD.epq_update(P, [(E, 1.0)] if not probe else [(E, 1.0), ([-0.4, 0, 0, 0, 0], 1.0)], max(floor, L))
        if ar:
            sp = [s + tau * (p - s) for s, p in zip(sp, P)]
            P = [max(-1.0, min(1.0, p - ar * (p - s))) for p, s in zip(P, sp)]
        if probe:
            resp[probe] = before - P[0]
        L = max(floor, 0.995 * L)
    return resp, P[0]


def epq(overlay, seeds):
    rs = [_epq_run(s, overlay) for s in seeds]
    pre = _mean(r[0]["pre"] for r in rs)
    chronic = _mean(r[0]["chronic"] for r in rs)
    post = _mean(r[0]["post"] for r in rs)
    p_end = _mean(abs(r[1]) for r in rs)
    keep = chronic / pre if pre > 1e-9 else 0.0
    return {"main": _spec("sensitivity_in_chronic_load", keep, "higher", 0.2),
            "guards": {"acute_response_pre": _guard(pre, "higher", 0.03), "recovery_abs_P_end": _guard(p_end, "lower", 0.05)},
            "detail": {"pre": round(pre, 4), "chronic": round(chronic, 4), "post": round(post, 4)}, "n": len(seeds)}



# ============================================================ LOOP2: mechanisms with CODE that live in the organs / organ helper modules (not only parameters)
# gwt_live: the REAL mgd_gwt.apply_reward with the live overlay layer (scale_target = synaptic scaling inside the organ), state = one persistent boosts table
def _gwt_live_run(seed, ov, turns=400, topics=6, drift=200, rare=5):
    r = random.Random(seed)
    words = {t: ["tw%dk%d" % (t, j) for j in range(3)] for t in range(topics)}
    cands = {t: [{"id": "g%d" % t, "payload": " ".join(words[t]) + " zq%da zq%db zq%dc" % (t, t, t)}, {"id": "d%d" % t, "payload": " ".join(words[t]) + " yp%da yp%db yp%dc" % (t, t, t)}] for t in range(topics)}
    st, acc = {"boosts": {}}, {"pre": [], "post": [], "rare": []}
    good = lambda t, turn: ("g%d" if (turn < drift or t == rare) else "d%d") % t
    with OL.override({"gwt_live": ov} if ov else {}):
        for turn in range(turns):
            t = r.choice([x for x in range(topics) if x != rare]) if 30 <= turn < turns - 20 else (rare if turn >= turns - 20 and turn % 2 else r.choice(range(topics)))
            cs = list(cands[t])
            r.shuffle(cs)
            sc = G.compete(cs, " ".join(words[t]), None, {k: e["boost"] for k, e in st["boosts"].items()} or None)
            ok = sc[0]["cand"]["id"] == good(t, turn)
            if 100 <= turn < drift and t != rare:
                acc["pre"].append(1.0 if ok else 0.0)
            if drift <= turn < turns - 20 and t != rare:
                acc["post"].append(1.0 if ok else 0.0)
            if turn >= turns - 20 and t == rare:
                acc["rare"].append(1.0 if ok else 0.0)
            for s_ in sc:
                if s_["admitted"]:
                    G.apply_reward(G.PARAMS, st, words[t], s_["cand"]["id"], s_["cand"]["id"] == good(t, turn), "")
            for e in st["boosts"].values():
                e["boost"] *= G.PARAMS["decay"]
    return acc


def gwt_live(overlay, seeds):
    runs = [_gwt_live_run(s, overlay) for s in seeds]
    pre, post, rare = (_mean(_mean(a[k]) for a in runs) for k in ("pre", "post", "rare"))
    return {"main": _spec("adapt_retain_acc", (post + rare) / 2, "higher", 0.1), "guards": {"stable_acc": _guard(pre, "higher", 0.02)}, "detail": {"post": round(post, 4), "rare": round(rare, 4)}, "n": len(seeds)}


# eea_replay: recorded episodes (older seeds) are replayed offline, novel_gain fitted on the older half, accepted only if the newer half agrees (mgd_eea_replay.fit); then measured on the real seeds
def _eea_f1(ep, gain):
    xs, starts = ep
    xs2 = [dict(x, p_novel=x["p_novel"] * gain) for x in xs]
    return _eea_eval(xs2, starts, 0.1, (1.0, 1.0, 1.0))[0]


def eea_replay(overlay, seeds):
    gain, info = 1.0, {"accept": False}
    n = int(overlay.get("replay_n", 0))
    if n:
        eps = [_eea_inputs(2000 + 13 * j + (seeds[0] if seeds else 0)) for j in range(n)]       # recorded earlier episodes (seeds disjoint from the measured ones)
        info = ERP.fit(eps, _eea_f1, (0.0, 0.25, 0.5, 1.0, 1.5), 1.0)
        if info["accept"]:
            gain = info["params"]
    f1, rc = [], []
    for s in seeds:
        a, _, c = _eea_f1_full(_eea_inputs(s), gain)
        f1.append(a), rc.append(c)
    return {"main": _spec("ignition_f1", _mean(f1), "higher", 0.1), "guards": {"recall": _guard(_mean(rc), "higher", 0.05)},
            "detail": {"novel_gain": gain, "accepted": bool(info.get("accept")), "valid": round(info.get("valid", 0.0), 4), "base_valid": round(info.get("base_valid", 0.0), 4)}, "n": len(seeds)}


def _eea_f1_full(ep, gain):
    xs, starts = ep
    return _eea_eval([dict(x, p_novel=x["p_novel"] * gain) for x in xs], starts, 0.1, (1.0, 1.0, 1.0))


# eea_pc: predictive-coding residual (mgd_eea_pc) as the novelty weight; stream has a PERIODIC learnable-looking distractor (every 23 steps) next to the random one
def _eea_pc_inputs(seed, n=600):
    xs, starts = _eea_inputs(seed, n)
    for i in range(n):
        if i % 23 == 5 and xs[i]["p_novel"] == 0.0:
            xs[i] = dict(xs[i], p_novel=2.5, learn=1.0)
    return xs, starts


def eea_pc(overlay, seeds):
    rate, floor = overlay.get("pc_rate", 0.0), overlay.get("pc_floor", 0.0)
    f1, rc, pr = [], [], []
    for s in seeds:
        xs, starts = _eea_pc_inputs(s)
        if rate:
            res = EPC.Residual()
            xs = [dict(x, p_novel=res.weight(x["p_novel"], rate, floor)) for x in xs]
        a, b, c = _eea_eval(xs, starts, 0.1, (1.0, 1.0, 1.0))
        f1.append(a), pr.append(b), rc.append(c)
    return {"main": _spec("ignition_f1", _mean(f1), "higher", 0.1), "guards": {"recall": _guard(_mean(rc), "higher", 0.05)}, "detail": {"precision": round(_mean(pr), 4)}, "n": len(seeds)}


# epq_allo: mgd_epq_allo.step (bounded set-point shift) with the REAL epq_update
def _epq_allo_run(seed, ov, n=500):
    r = random.Random(seed)
    P, L, sp = [0.0] * 5, 1.0, [0.0] * 5
    resp = {}
    for i in range(n):
        E = [r.gauss(0, 0.05) for _ in range(5)]
        if 100 <= i < 300:
            E[0] -= 0.25
        probe = {50: "pre", 280: "chronic", 450: "post"}.get(i)
        before = P[0]
        P = CD.epq_update(P, [(E, 1.0)] if not probe else [(E, 1.0), ([-0.4, 0, 0, 0, 0], 1.0)], max(0.02, L))
        P, sp = EAL.step(P, sp, ov.get("allo_rate", 0.0), ov.get("allo_tau", 0.02), ov.get("allo_max", 1.0))
        if probe:
            resp[probe] = before - P[0]
        L = max(0.02, 0.995 * L)
    return resp, P[0]


def epq_allo(overlay, seeds):
    rs = [_epq_allo_run(s, overlay) for s in seeds]
    pre, chronic, post = (_mean(r[0][k] for r in rs) for k in ("pre", "chronic", "post"))
    p_end = _mean(abs(r[1]) for r in rs)
    keep = chronic / pre if pre > 1e-9 else 0.0
    return {"main": _spec("sensitivity_in_chronic_load", keep, "higher", 0.2),
            "guards": {"acute_response_pre": _guard(pre, "higher", 0.03), "recovery_abs_P_end": _guard(p_end, "lower", 0.05)}, "detail": {"pre": round(pre, 4), "chronic": round(chronic, 4), "post": round(post, 4)}, "n": len(seeds)}


# thal_habit: stimulus-specific habituation WITH recovery (mgd_bio_habit.Habituation, parameters through the overlay layer) on the repeating clock tick before the real thalamus step
def thal_habit(overlay, seeds):
    amb, evr, bur = [], [], []
    for s in seeds:
        xs, lab = _stream(s)
        st, c = T.State(), T.Cfg(**dict(vars(T.CFG["sicht_neu"])))
        with OL.override({"thal_habit": overlay} if overlay else {}):
            hab = BH.Habituation(a=0.35, tau_rec=30.0, floor=0.05)
        for i, (x, l) in enumerate(zip(xs, lab)):
            if overlay and i % 20 == 0 and l == "ambient":
                x = x - 0.15 + 0.15 * hab.present("tick", i * 30.0, 0.0)
            st, o = T.step(c, st, x, 30.0 if i else 0.0)
            hit = bool(o["relay"] or o["burst"]) if i >= 3 else False
            (amb if l == "ambient" else evr if l == "event" else bur).append(1.0 if hit else 0.0)
    return {"main": _spec("event_recall", _mean(evr), "higher", 0.1),
            "guards": {"ambient_relay_rate": _guard(_mean(amb), "lower", 0.01), "burst_recall": _guard(_mean(bur), "higher", 0.0)}, "n": len(amb) + len(evr) + len(bur)}


# ============================================================ LOOP3: mechanisms of the research candidates H20-H32 (shadow bench only; no organ file is touched)
# gwt3: the gwt stream with the extra mechanisms (ema_slow/ema_mix = CLS slow store H20, replay_every H21, meta_beta H24, surprise_decay H25, ignite_beta/theta H32) and extra guards
def gwt3(overlay, seeds):
    runs = [_gwt_run(s, overlay) for s in seeds]
    pre, post, rare, early = (_mean(_mean(a[k]) for a in runs) for k in ("pre", "post", "rare", "early"))
    turns = 400.0
    ops = _mean(a["ops"] / turns for a in runs)
    wrong = _mean((a["bc_wrong"] / a["bc"]) if a["bc"] else 0.0 for a in runs)
    bstd = _mean(_mean(a["bstd"]) for a in runs)
    breadth = _mean(a["breadth"] for a in runs)
    return {"main": _spec("adapt_retain_acc", (post + rare) / 2, "higher", 0.1),
            "guards": {"stable_acc": _guard(pre, "higher", 0.02), "adapt_early_acc": _guard(early, "higher", 0.1), "replay_ops_per_turn": _guard(ops, "lower", 0.5),
                       "false_broadcast_rate": _guard(wrong, "lower", 0.02), "boost_std": _guard(bstd, "lower", 0.05), "memory_breadth": _guard(breadth, "higher", 6.0)},
            "detail": {"post": round(post, 4), "rare": round(rare, 4), "early": round(early, 4)}, "n": len(seeds)}


def _thal_decide(mode, o, c, ctl, i, ov):
    """decision of one thalamus channel for the real step output o: organ rule (relay or burst), CUSUM (H29) or the organ rule with the adaptive threshold (H31, threshold lives in c.relay_z)"""
    if mode == "cusum":
        ctl["S"] = max(0.0, ctl.get("S", 0.0) + abs(o["z"]) - ov.get("k", 0.5))
        hit = bool(o["burst"]) or ctl["S"] > ov.get("h", 4.0)
        if ctl["S"] > ov.get("h", 4.0):
            ctl["S"] = 0.0
        return hit
    hit = bool(o["relay"] or o["burst"])
    if mode == "ath":
        ctl.setdefault("win", []).append(1.0 if hit else 0.0)
        w = int(ov.get("window", 240))
        ctl["win"] = ctl["win"][-w:]
        if i % 60 == 59 and len(ctl["win"]) >= 60:               # every 60 steps: relay_z follows the observed relay quota toward the target (multiplicative, clipped to [1, 6])
            tr = ov.get("target_rate", 0.01)
            rate = _mean(ctl["win"])
            c.relay_z = min(6.0, max(1.0, c.relay_z * (1.0 + 0.25 * math.tanh((rate - tr) / tr))))
        ctl.setdefault("thr", []).append(c.relay_z)
    return hit


def thal3(overlay, seeds):
    """single channel sicht_neu, the _stream of the thalamus adapter; mode cusum (Page 1954) or ath (adaptive threshold from the observed alarm quota)"""
    mode = overlay.get("mode")
    amb, evr, bur, thr = [], [], [], []
    for s in seeds:
        xs, lab = _stream(s)
        c, st, ctl = T.Cfg(**dict(vars(T.CFG["sicht_neu"]))), T.State(), {}
        for i, (x, l) in enumerate(zip(xs, lab)):
            st, o = T.step(c, st, x, 30.0 if i else 0.0)
            hit = _thal_decide(mode, o, c, ctl, i, overlay) if i >= 3 else False
            if i < 3 and mode == "ath":
                ctl.setdefault("thr", []).append(c.relay_z)
            (amb if l == "ambient" else evr if l == "event" else bur).append(1.0 if hit else 0.0)
        t = ctl.get("thr") or [c.relay_z]
        m = _mean(t)
        thr.append(math.sqrt(_mean((v - m) ** 2 for v in t)))
    return {"main": _spec("event_recall", _mean(evr), "higher", 0.1),
            "guards": {"ambient_relay_rate": _guard(_mean(amb), "lower", 0.01), "burst_recall": _guard(_mean(bur), "higher", 0.0), "relay_z_std": _guard(_mean(thr), "lower", 0.5)}, "n": len(amb) + len(evr) + len(bur)}


def _stream_multi(seed, n=720, chans=3):
    """three channels; a surge of ALL channels together every third 90-step phase (common-mode: new app + camera + sound change at once; ambient); rare events / bursts on ONE channel"""
    r = random.Random(seed)
    xs = [[] for _ in range(chans)]
    lab = []
    nxt_e, nxt_b = r.randint(40, 80), r.randint(150, 250)
    for i in range(n):
        surge = (i // 90) % 3 == 1
        row = [max(0.0, 0.10 + (0.04 if not surge else 0.12) * r.gauss(0, 1) + (0.0 if not surge else 0.12)) for _ in range(chans)]
        l, ch = "ambient", 0
        if i == nxt_b:
            ch, l, nxt_b = r.randrange(chans), "burst", i + r.randint(150, 250)
            row[ch] = 0.9 + 0.05 * r.random()
        elif i == nxt_e:
            ch, l, nxt_e = r.randrange(chans), "event", i + r.randint(40, 100)
            row[ch] = (0.45 if not surge else 0.62) + 0.1 * r.random()   # an event during a surge has to stand out from the raised level
        for j in range(chans):
            xs[j].append(row[j])
        lab.append((l, ch))
    return xs, lab


def thal_multi(overlay, seeds):
    """3 real GC1 channels (config sicht_neu); H28 divisive normalisation: x_i' = x_i * (sigma + 0.10) / (sigma + pool), pool = EMA (tau 300 s) of the mean over all channels (before the current sample)"""
    sig = overlay.get("sigma") if overlay.get("mode") == "divnorm" else None
    amb, evr, bur = [], [], []
    for s in seeds:
        xs, lab = _stream_multi(s)
        cs = [T.Cfg(**dict(vars(T.CFG["sicht_neu"]))) for _ in xs]
        sts = [T.State() for _ in xs]
        pool = 0.10
        a = 1.0 - math.exp(-30.0 / 300.0)
        for i in range(len(lab)):
            row = [xs[j][i] for j in range(len(xs))]
            hits = []
            for j, x in enumerate(row):
                xin = x * (sig + 0.10) / (sig + pool) if sig else x
                sts[j], o = T.step(cs[j], sts[j], xin, 30.0 if i else 0.0)
                hits.append(bool(o["relay"] or o["burst"]) if i >= 3 else False)
            pool += a * (_mean(row) - pool)
            l, ch = lab[i]
            if l == "ambient":
                amb.append(1.0 if any(hits) else 0.0)
            else:
                (evr if l == "event" else bur).append(1.0 if hits[ch] else 0.0)
    return {"main": _spec("event_recall", _mean(evr), "higher", 0.1),
            "guards": {"ambient_relay_rate": _guard(_mean(amb), "lower", 0.01), "burst_recall": _guard(_mean(bur), "higher", 0.0)}, "n": len(amb) + len(evr) + len(bur)}


DT_LEVELS = (1.0, 30.0, 60.0, 600.0)


def thal_dt(overlay, seeds):
    """H30: the stream of the thalamus adapter, but the wall clock between samples comes in blocks of 60 steps with dt in {1,30,60,600} s (order by seed).
    Baseline = a monitor that decays per CALL (sample time 30 s whatever the clock says; the failure class of Bistable by Construction); overlay mode dt_aware = the real dt from the timestamps.
    The live organ (mgd_okulus_thalamus.schritt) already takes dt from `jetzt`: this bench measures what the fault class costs, it does not claim the organ has it."""
    aware = overlay.get("mode") == "dt_aware"
    per = {d: {"amb": [], "evr": [], "bur": []} for d in DT_LEVELS}
    for s in seeds:
        xs, lab = _stream(s)
        order = list(DT_LEVELS) * 3
        random.Random(s * 7 + 1).shuffle(order)
        c, st = T.Cfg(**dict(vars(T.CFG["sicht_neu"]))), T.State()
        for i, (x, l) in enumerate(zip(xs, lab)):
            real = order[(i // 60) % len(order)]
            dt = (real if aware else 30.0) if i else 0.0
            st, o = T.step(c, st, x, dt)
            hit = bool(o["relay"] or o["burst"]) if i >= 3 else False
            per[real]["amb" if l == "ambient" else "evr" if l == "event" else "bur"].append(1.0 if hit else 0.0)
    rec = {d: _mean(per[d]["evr"]) for d in DT_LEVELS}
    ambr = {d: _mean(per[d]["amb"]) for d in DT_LEVELS}
    bur = _mean(b for d in DT_LEVELS for b in per[d]["bur"])
    return {"main": _spec("event_recall_mean_over_dt", _mean(rec.values()), "higher", 0.1),
            "guards": {"ambient_relay_rate_max_dt": _guard(max(ambr.values()), "lower", 0.02), "burst_recall": _guard(bur, "higher", 0.0), "event_recall_min_dt": _guard(min(rec.values()), "higher", 0.1)},
            "detail": {"recall_by_dt": {str(int(d)): round(rec[d], 3) for d in DT_LEVELS}, "ambient_by_dt": {str(int(d)): round(ambr[d], 4) for d in DT_LEVELS}}, "n": len(seeds)}


# ============================================================ LOOP4: six bio-inspired candidates H36-H41 (ChatGPT research (c); shadow bench only, no organ file is touched)
# Everything below is NEW code: the adapters above are not changed (their baseline numbers are pinned bit-identical by a test).
# H36 eea_prio  : prioritised replay, p ~ |err|^alpha mixed with a uniform share, constant replay budget (Singer & Frank 2009; Schaul et al. 2015)
def _zipf_ctx(r, ctxs, a=1.0):
    w = [1.0 / (k + 1) ** a for k in range(len(ctxs))]
    return r.choices(ctxs, weights=w)[0]


def _prio_run(seed, ov, n_ctx=40, steps=200, budget=4, lr=0.3, leak=0.998, cap=100):
    """Value estimates of 40 contexts (two phases of 20; Zipf frequency inside a phase; heavy-tailed targets), leaky estimates (interference), constant replay budget of 4 per step.
    base = uniform replay from the buffer; overlay prio_alpha/prio_mix = P(i) = (1-mix) * |err_i|^alpha / sum + mix / n"""
    r, rp = random.Random(seed), random.Random(seed * 31 + 7)
    v = [r.gauss(0, 1) * (3.0 if r.random() < 0.2 else 1.0) for _ in range(n_ctx)]
    est, buf = [0.0] * n_ctx, []
    half = n_ctx // 2
    alpha, mix = ov.get("prio_alpha"), ov.get("prio_mix", 0.2)
    for t in range(steps):
        c = _zipf_ctx(r, list(range(half)) if t < steps // 2 else list(range(half, n_ctx)))
        y = v[c] + 0.3 * r.gauss(0, 1)
        est = [e * leak for e in est]
        est[c] += lr * (y - est[c])
        buf.append((c, y))
        buf = buf[-cap:]
        if alpha:
            pr = [abs(y_ - est[c_]) ** alpha for c_, y_ in buf]
            tot = sum(pr) or 1.0
            w = [(1.0 - mix) * q / tot + mix / len(buf) for q in pr]
        else:
            w = None
        for _ in range(budget):
            c_, y_ = rp.choices(buf, weights=w)[0] if w else rp.choice(buf)
            est[c_] += lr * (y_ - est[c_])
    err = _mean(abs(est[c] - v[c]) for c in range(n_ctx))
    ret = _mean(abs(est[c] - v[c]) for c in range(half))
    return err, ret


def eea_prio(overlay, seeds):
    rs = [_prio_run(s, overlay) for s in seeds]
    return {"main": _spec("replay_abs_err", _mean(r[0] for r in rs), "lower", 0.05),
            "guards": {"retention_abs_err_phase1": _guard(_mean(r[1] for r in rs), "lower", 0.01)}, "n": len(seeds)}


# H37 eea_cls   : complementary learning systems: fast store (SGD) + slow store (slow += rate * (fast - slow)); readout = (1-mix) fast + mix slow
def _cls_run(seed, ov, dim=6, na=120, nb=40, lr=0.15):
    r = random.Random(seed)
    unit = lambda: [g / math.sqrt(sum(h * h for h in gv)) for gv in [[r.gauss(0, 1) for _ in range(dim)]] for g in gv]
    wa, wb = unit(), unit()
    fast, slow = [0.0] * dim, [0.0] * dim
    rate, mixv = ov.get("cls_rate", 0.0), ov.get("cls_mix", 0.5)
    for t in range(na + nb):
        w = wa if t < na else wb
        x = [r.gauss(0, 1) for _ in range(dim)]
        y = sum(a * b for a, b in zip(w, x)) + 0.1 * r.gauss(0, 1)
        e = y - sum(a * b for a, b in zip(fast, x))
        fast = [a + lr * e * b for a, b in zip(fast, x)]
        if rate:
            slow = [s + rate * (f - s) for s, f in zip(slow, fast)]
    read = [(1.0 - mixv) * f + mixv * s for f, s in zip(fast, slow)] if rate else fast
    mse = lambda w, ref: sum((a - b) ** 2 for a, b in zip(w, ref)) / sum(b * b for b in ref)        # expected squared error for unit-variance inputs, relative to |w_true|^2
    return mse(read, wa), mse(read, wb)


def eea_cls(overlay, seeds):
    rs = [_cls_run(s, overlay) for s in seeds]
    return {"main": _spec("forgetting_err_A", _mean(r[0] for r in rs), "lower", 0.05),
            "guards": {"relearn_err_B": _guard(_mean(r[1] for r in rs), "lower", 0.02)}, "n": len(seeds)}


# H38 assoc_bcm : BCM metaplasticity for associations: dw = eta x y (y - theta), theta = sliding mean of y^2; baseline = Oja-type bounded Hebbian dw = eta y (x - w) (a plain clipped Hebbian rule saturates every weight at 1: a straw-man baseline, rejected before the overlay was run); both with a teaching current on the right neuron
def _bcm_run(seed, ov, dim=12, npat=4, steps=300, eta0=0.05):
    r = random.Random(seed)
    pats = [[1.0 if j // 3 == k else 0.0 for j in range(dim)] for k in range(npat)]
    w = [[0.0] * dim for _ in range(npat)]
    theta = [0.1] * npat
    eta, rate = ov.get("bcm_eta"), ov.get("bcm_rate", 0.05)
    noisy = lambda p: [max(0.0, a + 0.2 * r.gauss(0, 1)) for a in p]
    for _ in range(steps):
        k = r.randrange(npat)
        x = noisy(pats[k])
        for j in range(npat):
            y = max(0.0, sum(a * b for a, b in zip(w[j], x)) / 3.0) + (1.0 if j == k else 0.0)       # activity + teaching current on the right neuron
            if eta:
                d = eta * y * (y - theta[j])
                theta[j] += rate * (y * y - theta[j])
                w[j] = [min(1.0, max(0.0, wi + d * xi)) for wi, xi in zip(w[j], x)]
            else:
                w[j] = [min(1.0, max(0.0, wi + eta0 * y * (xi - wi))) for wi, xi in zip(w[j], x)]
    errs, win = [], [0] * npat
    for k in range(npat):
        for _ in range(25):
            x = noisy(pats[k])
            ys = [max(0.0, sum(a * b for a, b in zip(w[j], x)) / 3.0) for j in range(npat)]
            errs.append(_mean(abs(ys[j] - (1.0 if j == k else 0.0)) for j in range(npat)))
            win[max(range(npat), key=lambda j: ys[j])] += 1
    p = [c / sum(win) for c in win if c]
    div = -sum(q * math.log(q) for q in p) / math.log(npat)
    return _mean(errs), div


def assoc_bcm(overlay, seeds):
    rs = [_bcm_run(s, overlay) for s in seeds]
    return {"main": _spec("assoc_abs_err", _mean(r[0] for r in rs), "lower", 0.05),
            "guards": {"activation_diversity": _guard(_mean(r[1] for r in rs), "higher", 0.05)}, "n": len(seeds)}


# H39 gwt_ne / H40 gwt_rpe: the gwt stream (same topics, drift, rare topic, same rng order as `_gwt_run`: baseline == adapter `gwt`) with
#   ne_gain/ne_explore : noradrenergic context uncertainty U (EMA of the error indicator) scales the learning rate (1 + gain U) and the exploration probability (explore U)
#   rpe_lr/rpe_v       : dopaminergic signed reward prediction error: boost += lr * (reward - V_topic); V_topic = EMA of the topic's outcomes (init 0.5); replaces the absolute-salience update
def _gwt4_run(seed, ov, turns=400, topics=6, drift=200, rare=5):
    r, rx = random.Random(seed), random.Random(seed * 13 + 5)
    P = dict(G.PARAMS)
    words = {t: ["tw%dk%d" % (t, j) for j in range(3)] for t in range(topics)}
    cands = {t: [{"id": "g%d" % t, "payload": " ".join(words[t]) + " zq%da zq%db zq%dc" % (t, t, t)}, {"id": "d%d" % t, "payload": " ".join(words[t]) + " yp%da yp%db yp%dc" % (t, t, t)}] for t in range(topics)}
    boosts, vtop, u = {}, {}, 0.0
    acc = {"pre": [], "post": [], "rare": [], "early": [], "explore": 0, "n": 0}
    good_of = lambda t, turn: ("g%d" if (turn < drift or t == rare) else "d%d") % t

    def reward(t, cid, cited, scale=1.0):
        if ov.get("rpe_lr"):
            kk = [G.boost_key(w, cid) for w in words[t]]
            for k in kk:
                boosts[k] = min(1.0, max(0.0, boosts.get(k, 0.0) + ov["rpe_lr"] * ((1.0 if cited else 0.0) - vtop.get(t, 0.5))))
            vtop[t] = vtop.get(t, 0.5) + ov.get("rpe_v", 0.1) * ((1.0 if cited else 0.0) - vtop.get(t, 0.5))
            return
        p = dict(P, alpha_up=min(1.0, P["alpha_up"] * scale), alpha_down=min(1.0, P["alpha_down"] * scale))
        st = {"boosts": {k: {"boost": v, "n": 0, "rewarded": 0, "ts": ""} for k, v in boosts.items() if k.endswith("\x00" + cid)}}
        G.apply_reward(p, st, words[t], cid, cited, "")
        for k, e in st["boosts"].items():
            boosts[k] = e["boost"]

    for turn in range(turns):
        t = r.choice([x for x in range(topics) if x != rare]) if 30 <= turn < turns - 20 else (rare if turn >= turns - 20 and turn % 2 else r.choice(range(topics)))
        if turn < 30 and t == rare and turn % 2:
            t = rare
        cs = list(cands[t])
        r.shuffle(cs)
        sc = G.compete(cs, " ".join(words[t]), None, dict(boosts) or None)
        pick = sc[0]
        if ov.get("ne_explore"):
            if rx.random() < ov["ne_explore"] * u and len(sc) > 1:        # exploration: the runner-up is broadcast instead of the winner
                pick = sc[1]
                acc["explore"] += 1
        acc["n"] += 1
        ok = pick["cand"]["id"] == good_of(t, turn)
        if 100 <= turn < drift and t != rare:
            acc["pre"].append(1.0 if ok else 0.0)
        if drift <= turn < turns - 20 and t != rare:
            acc["post"].append(1.0 if ok else 0.0)
        if drift <= turn < drift + 60 and t != rare:
            acc["early"].append(1.0 if ok else 0.0)
        if turn >= turns - 20 and t == rare:
            acc["rare"].append(1.0 if ok else 0.0)
        scale = 1.0 + ov.get("ne_gain", 0.0) * u
        u += 0.3 * ((0.0 if ok else 1.0) - u)
        for s_ in sc:
            if s_["admitted"]:
                reward(t, s_["cand"]["id"], s_["cand"]["id"] == good_of(t, turn), scale)
        for k in boosts:
            boosts[k] *= P["decay"]
    return acc


def _gwt4(overlay, seeds):
    runs = [_gwt4_run(s, overlay) for s in seeds]
    pre, post, rare, early = (_mean(_mean(a[k]) for a in runs) for k in ("pre", "post", "rare", "early"))
    expl = _mean(a["explore"] / a["n"] for a in runs)
    return {"main": _spec("adapt_retain_acc", (post + rare) / 2, "higher", 0.1),
            "guards": {"stable_acc": _guard(pre, "higher", 0.02), "adapt_early_acc": _guard(early, "higher", 0.1), "exploration_rate": _guard(expl, "lower", 0.01)},
            "detail": {"post": round(post, 4), "rare": round(rare, 4), "early": round(early, 4)}, "n": len(seeds)}


def gwt_ne(overlay, seeds):
    return _gwt4(overlay, seeds)


def gwt_rpe(overlay, seeds):
    return _gwt4(overlay, seeds)


# H41 thal_dishab: the thalamus stream where every real event is followed by 1-2 related events 2-5 steps later (a situation, not a single blip); after a RELAYED (not burst) event
# the habituation of the channel is partly undone: adapt *= (1 - dishab_restore). The organ already resets adapt on a burst (`r.adapt = 0.0`); this adds the event-triggered partial restoration.
def _stream_dishab(seed, n=720):
    xs, lab = _stream(seed)
    r = random.Random(seed * 17 + 3)
    for i in [k for k, l in enumerate(lab) if l == "event"]:
        for _ in range(r.choice((1, 2))):
            j = i + r.randint(2, 5)
            if j < n and lab[j] == "ambient" and j % 20 != 0:
                xs[j], lab[j] = 0.45 + 0.1 * r.random(), "event"
    return xs, lab


def thal_dishab(overlay, seeds):
    rest = overlay.get("dishab_restore", 0.0)
    amb, evr, bur = [], [], []
    for s in seeds:
        xs, lab = _stream_dishab(s)
        st, c = T.State(), T.Cfg(**dict(vars(T.CFG["sicht_neu"])))
        for i, (x, l) in enumerate(zip(xs, lab)):
            st, o = T.step(c, st, x, 30.0 if i else 0.0)
            if rest and o["relay"] and not o["burst"]:
                st.adapt *= 1.0 - rest
            hit = bool(o["relay"] or o["burst"]) if i >= 3 else False
            (amb if l == "ambient" else evr if l == "event" else bur).append(1.0 if hit else 0.0)
    return {"main": _spec("event_recall", _mean(evr), "higher", 0.1),
            "guards": {"ambient_relay_rate": _guard(_mean(amb), "lower", 0.01), "burst_recall": _guard(_mean(bur), "higher", 0.0)}, "n": len(amb) + len(evr) + len(bur)}


ADAPTERS = {"thalamus": thalamus, "gwt": gwt, "eea": eea, "epq": epq, "gwt_live": gwt_live, "eea_replay": eea_replay, "eea_pc": eea_pc, "epq_allo": epq_allo, "thal_habit": thal_habit, "gwt3": gwt3, "thal3": thal3, "thal_multi": thal_multi, "thal_dt": thal_dt, "eea_prio": eea_prio, "eea_cls": eea_cls, "assoc_bcm": assoc_bcm, "gwt_ne": gwt_ne, "gwt_rpe": gwt_rpe, "thal_dishab": thal_dishab}


def run(adapter, overlay, seeds):
    if adapter not in ADAPTERS:
        raise KeyError("unknown bench adapter " + str(adapter))
    return ADAPTERS[adapter](overlay or {}, list(seeds))


if __name__ == "__main__":
    import json
    ad = sys.argv[1] if len(sys.argv) > 1 else "thalamus"
    ov = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
    print(json.dumps(run(ad, ov, range(5))))
