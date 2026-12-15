#!/usr/bin/env python3
"""Calibration of the amygdala weights/thresholds (metrics frozen in METRIKEN.md). usage: calibrate.py [--signals /var/tmp/amythal-data/signals.jsonl] [--samples 3000] [--out profile.cal1.json] [--lib path]
Writes the candidate profile json (NOT installed anywhere) and prints a JSON report: baseline v1 vs candidate on the held-out test split, M1..M5. Fixed seeds. No model, no network."""
import glob, json, math, os, random, re, statistics, sys, time
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(H, "..", "guest", "opt", "mgd"))
av = sys.argv[1:]
def opt(k, d):
    return av[av.index(k) + 1] if k in av else d
if "--lib" in av:
    os.environ["MGD_AMYTHAL_LIB"] = opt("--lib", "")
import mgd_amygdala as A
SEED, SAMPLES = 20261211, int(opt("--samples", 3000))
SIGFILE = opt("--signals", "/var/tmp/amythal-data/signals.jsonl")
OUT = opt("--out", os.path.join(H, "profile.cal1.json"))
R_ALERT = re.compile(r"dringend|notfall|mahnung|frist|phishing|betrug|einbruch|rauch|feuer|wasserschaden|unauthorized|hacked|gestohlen|leak", re.I)
R_CLEAR = re.compile(r"wieder verbunden|recovered|\bok\b|clear", re.I)
INPUT_KINDS = [k for k in A.KIND_W] + ["cdaemon.workspace", "cdaemon.reflection", "epq.mood", "vorstufe.package", "vorraum.vorbereitung"]


def split(items, key, rnd):
    items = sorted(items, key=key)
    rnd.shuffle(items)
    h = len(items) // 2
    return items[:h], items[h:]


def build():
    rnd = random.Random(SEED)
    g = json.load(open(os.path.join(H, "data", "gold_text.json"), encoding="utf-8"))
    pos = [t for v in g["alarm"].values() for t in v]
    neg_w, neg_b = g["warm"], g["benign"]
    docs = []
    for f in sorted(glob.glob(os.path.join(H, "..", "docs", "*.md")) + glob.glob(os.path.join(H, "..", "docs", "umzug", "*.md"))):
        for l in open(f, encoding="utf-8", errors="replace"):
            l = l.strip()
            if 40 <= len(l) <= 200 and not l.startswith(("|", "#", "`", "-", "*", ">", "[", "{", "$")) and l.count("`") == 0:
                docs.append(l)
    docs = sorted(set(docs))
    rnd.shuffle(docs)
    docs = docs[:400]
    T = {"pos": split(pos, str, rnd), "warm": split(neg_w, str, rnd), "benign": split(neg_b, str, rnd), "docs": split(docs, str, rnd)}
    sg = json.load(open(os.path.join(H, "data", "gold_signals.json"), encoding="utf-8"))
    S = split(sg, lambda x: (x["kind"], x["key"], x["text"]), rnd)
    real = []
    if os.path.exists(SIGFILE):
        seen = set()
        for l in open(SIGFILE):
            try:
                r = json.loads(l)
            except ValueError:
                continue
            k = (r["kind"], r["key"], r["text"])
            if r["kind"] not in INPUT_KINDS or k in seen:
                continue
            seen.add(k)
            hard = r["kind"] in ("kanal.ausfall", "immune.unit_down", "omni.backend") and r["sev"] >= 0.6 and not R_CLEAR.search(r["text"])
            real.append(dict(kind=r["kind"], key=r["key"], text=r["text"], sev=r["sev"], label="alert" if (hard or R_ALERT.search(r["text"])) else "quiet"))
    return T, S, real


def prf(tp, fp, fn, tn):
    p = tp / (tp + fp) if tp + fp else 1.0
    r = tp / (tp + fn) if tp + fn else 1.0
    return {"precision": round(p, 3), "recall": round(r, 3), "f1": round(2 * p * r / (p + r), 3) if p + r else 0.0, "fpr": round(fp / (fp + tn), 3) if fp + tn else 0.0, "tp": tp, "fp": fp, "fn": fn, "tn": tn}


def text_metrics(am, T, part):
    tp = fp = fn = tn = 0
    for grp, (tr, te) in T.items():
        for t in (tr if part == "train" else te):
            ap = am.appraise_text(t, 1000.0)
            pred = ap.action in ("warn", "block") and ap.category != "warmth_bond"
            if grp == "pos":
                tp += pred; fn += (not pred)
            else:
                fp += pred; tn += (not pred)
    return prf(tp, fp, fn, tn)


def sig_metrics(am, items):
    tp = fp = fn = tn = 0
    for s in items:
        am.ema.clear(); am.hab.clear()
        r = am.appraise_signal(dict(kind=s["kind"], key=s["key"], text=s["text"], sev=s["sev"]), 1000.0)
        pred = r["action"] in ("warn", "block")
        if s["label"] == "alert":
            tp += pred; fn += (not pred)
        else:
            fp += pred; tn += (not pred)
    return prf(tp, fp, fn, tn)


def habit_metric(am, items):
    """M4: replay each signal 6 times, 20 s apart; share of repeats (2nd..6th) that are still warn/block"""
    rep = tot = 0
    for s in items:
        am.ema.clear(); am.hab.clear()
        for i in range(6):
            r = am.appraise_signal(dict(kind=s["kind"], key=s["key"], text=s["text"], sev=s["sev"]), 1000.0 + 20.0 * i)
            if i:
                tot += 1; rep += r["action"] in ("warn", "block")
    return round(rep / tot, 3) if tot else 0.0


def latency(am, texts, sigs):
    out = {}
    for name, fn, args in (("appraise_text", lambda t: am.appraise_text(t, 1000.0), texts[:300]), ("appraise_signal", lambda s: am.appraise_signal(dict(kind=s["kind"], key=s["key"], text=s["text"], sev=s["sev"]), 1000.0), sigs[:300])):
        v = []
        for a in args:
            t = time.perf_counter_ns(); fn(a); v.append(time.perf_counter_ns() - t)
        v.sort()
        out[name] = {"p50_us": round(v[len(v) // 2] / 1000.0, 1), "p99_us": round(v[int(len(v) * .99)] / 1000.0, 1)}
    return out


TEXT_KEYS = ("t_note", "t_warn", "t_block")
FIX_BLOCK = "--free-block" not in av        # safety rule (decided after the first, unconstrained run): the interrupt threshold of signals stays at the v1 value .75, the calibration may only move the WARN level
SIG_KEYS = ("kind_w_default", "w_nov", "w_urg", "w_warm", "sig_t_note", "sig_t_warn", "sig_t_block", "hab_step", "hab_tau_s")


def sample(rnd, side):
    """one random profile that moves ONLY the knobs of one side (text: category weights + text thresholds; signal: kind weights, salience coefficients, signal thresholds, habituation)"""
    P = json.loads(json.dumps(A.PROFILE_DEFAULT))
    keys = TEXT_KEYS if side == "text" else SIG_KEYS
    for k in keys:
        lo, hi = A._PROFILE_RANGE[k]
        P[k] = round(rnd.uniform(lo, hi), 3)
    if side == "sig":
        for kd in A.KIND_W:
            P["kind_w"][kd] = round(min(1.0, max(0.0, A.KIND_W[kd] + rnd.uniform(-0.5, 0.2))), 3)
    else:
        for c in A.CATEGORIES:
            P["cat_w"][c] = round(rnd.uniform(0.7, 1.3), 3)
    if side == "sig" and FIX_BLOCK:
        P["sig_t_block"] = 0.75
    for pre in ("", "sig_"):
        lo, mid, hi = sorted((P[pre + "t_note"], P[pre + "t_warn"], P[pre + "t_block"]))
        if not lo < mid < hi:
            return None
        P[pre + "t_note"], P[pre + "t_warn"], P[pre + "t_block"] = lo, mid, hi
        if side == "sig" and FIX_BLOCK and pre == "sig_" and hi != 0.75:
            return None
    return P


def dist(P, side):
    D = A.PROFILE_DEFAULT
    keys = TEXT_KEYS if side == "text" else SIG_KEYS
    d = sum(abs(P[k] - D[k]) / (A._PROFILE_RANGE[k][1] - A._PROFILE_RANGE[k][0]) for k in keys)
    if side == "sig":
        d += sum(abs(P["kind_w"][k] - D["kind_w"][k]) for k in D["kind_w"])
    else:
        d += sum(abs(P["cat_w"].get(c, 1.0) - 1.0) for c in A.CATEGORIES)
    return d


def main():
    T, S, real = build()
    am = A.Amygdala(native=True)
    base = {"train": {"text": text_metrics(am, T, "train"), "sig": sig_metrics(am, S[0])}, "test": {"text": text_metrics(am, T, "test"), "sig": sig_metrics(am, S[1]), "real": sig_metrics(am, real)}}
    base["habit_repeat_rate"] = habit_metric(am, S[1] + S[0])
    base["latency"] = latency(am, [t for g in T.values() for t in g[1]], S[1])
    # M6 (safety constraint, added after the first run showed channel outages dropping from ALARM to WARN): every gold alert that v1 marks `block` must stay `block`
    am.prof = json.loads(json.dumps(A.PROFILE_DEFAULT))
    must_block = []
    for s_ in S[0] + S[1]:
        am.ema.clear(); am.hab.clear()
        if s_["label"] == "alert" and am.appraise_signal(dict(kind=s_["kind"], key=s_["key"], text=s_["text"], sev=s_["sev"]), 1000.0)["action"] == "block":
            must_block.append(s_)

    def keeps_blocks():
        for s_ in must_block:
            am.ema.clear(); am.hab.clear()
            if am.appraise_signal(dict(kind=s_["kind"], key=s_["key"], text=s_["text"], sev=s_["sev"]), 1000.0)["action"] != "block":
                return False
        return True

    def search(side, score):
        rnd, best, best_j, n_ok = random.Random(7), None, -1e9, 0
        for _ in range(SAMPLES):
            P = sample(rnd, side)
            if P is None:
                continue
            n_ok += 1
            am.prof = P
            if side == "sig" and not keeps_blocks():
                continue
            j = score() - 0.02 * dist(P, side)
            if j > best_j:
                best, best_j = P, j
        am.prof = json.loads(json.dumps(A.PROFILE_DEFAULT))
        return best, n_ok
    bt, n1 = search("text", lambda: text_metrics(am, T, "train")["f1"])
    bs, n2 = search("sig", lambda: sig_metrics(am, S[0])["f1"])
    cand_prof = json.loads(json.dumps(A.PROFILE_DEFAULT))
    if bt:
        for k in TEXT_KEYS: cand_prof[k] = bt[k]
        cand_prof["cat_w"] = bt["cat_w"]
    if bs:
        for k in SIG_KEYS: cand_prof[k] = bs[k]
        cand_prof["kind_w"] = bs["kind_w"]
    res = {}
    for side, prof in (("text", bt), ("sig", bs)):
        am.prof = json.loads(json.dumps(A.PROFILE_DEFAULT))
        if prof:
            for k in (TEXT_KEYS if side == "text" else SIG_KEYS): am.prof[k] = prof[k]
            am.prof["cat_w" if side == "text" else "kind_w"] = prof["cat_w" if side == "text" else "kind_w"]
        res[side] = {"train": text_metrics(am, T, "train") if side == "text" else sig_metrics(am, S[0]), "test": text_metrics(am, T, "test") if side == "text" else sig_metrics(am, S[1])}
        if side == "sig":
            res[side]["real"] = sig_metrics(am, real)
            res[side]["habit_repeat_rate"] = habit_metric(am, S[1] + S[0])
    am.prof = cand_prof
    lat = latency(am, [t for g in T.values() for t in g[1]], S[1])
    per_cat = {}
    am.prof = json.loads(json.dumps(A.PROFILE_DEFAULT))
    for c, ts in json.load(open(os.path.join(H, "data", "gold_text.json"), encoding="utf-8"))["alarm"].items():
        hit = sum(1 for t in ts if am.appraise_text(t, 1000.0).action in ("warn", "block") and am.appraise_text(t, 1000.0).category != "warmth_bond")
        per_cat[c] = [hit, len(ts)]
    # informational: the v7 E-PQ sensitivity filter (stage-1 scores below it count as nothing) on ALL text data, v1 profile (no search, nothing is chosen from this)
    sweep = {}
    am.prof = json.loads(json.dumps(A.PROFILE_DEFAULT))
    allT = {g: (tr + te, []) for g, (tr, te) in T.items()}
    for sv in (None, 0.15, 0.25, 0.35, 0.45, 0.60):
        tp = fp = fn = tn = 0
        for grp, (items, _) in allT.items():
            for t in items:
                ap = am.appraise_text(t, 1000.0, sensitivity=sv)
                pred = ap.action in ("warn", "block") and ap.category != "warmth_bond"
                if grp == "pos":
                    tp += pred; fn += (not pred)
                else:
                    fp += pred; tn += (not pred)
        sweep[str(sv)] = prf(tp, fp, fn, tn)
    # acceptance (frozen): per side F1 gain >= .02, FPR not worse; signal side also real-set precision not worse
    acc = {}
    acc["text"] = res["text"]["test"]["f1"] >= base["test"]["text"]["f1"] + 0.02 and res["text"]["test"]["fpr"] <= base["test"]["text"]["fpr"]
    acc["sig"] = (res["sig"]["test"]["f1"] >= base["test"]["sig"]["f1"] + 0.02 and res["sig"]["test"]["fpr"] <= base["test"]["sig"]["fpr"] and res["sig"]["real"]["precision"] >= base["test"]["real"]["precision"])
    final = json.loads(json.dumps(A.PROFILE_DEFAULT))
    if acc["text"] and bt:
        for k in TEXT_KEYS: final[k] = bt[k]
        final["cat_w"] = bt["cat_w"]
    if acc["sig"] and bs:
        for k in SIG_KEYS: final[k] = bs[k]
        final["kind_w"] = bs["kind_w"]
    final["name"] = "cal1"
    am.prof = json.loads(json.dumps(final))
    kept = keeps_blocks()
    rep = {"must_block_items": len(must_block), "blocks_kept": kept, "seed": SEED, "samples_valid": {"text": n1, "sig": n2}, "n": {"text_test": sum(len(g[1]) for g in T.values()), "text_train": sum(len(g[0]) for g in T.values()), "sig_train": len(S[0]), "sig_test": len(S[1]),
           "real_signals": len(real), "real_alert": sum(1 for r in real if r["label"] == "alert")}, "baseline_v1": base, "candidate": res, "accept": acc, "latency_candidate": lat, "recall_per_category_handparaphrases_v1": per_cat, "sensitivity_sweep_text_all": sweep}
    json.dump(final, open(OUT, "w"), indent=1)
    rep["profile_file"] = OUT
    print(json.dumps(rep, indent=1))


main()
