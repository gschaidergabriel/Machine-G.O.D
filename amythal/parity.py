#!/usr/bin/env python3
"""Parity of three implementations: ORIGINAL machine-god-v1 Rust (oracle, run_oracle.sh) == Python port (guest) == native amythal (C ABI via ctypes).
usage: parity.py [outdir] [--lib path/to/libamythal.so]   -> JSON on stdout (exit 1 if anything differs).
Fixed seeds: corpus seed 20261211, gating cases 1..CASES (LCG as the Rust tests). Needs run_oracle.sh output (corpus.txt is written here first, then run_oracle.sh <outdir>)."""
import json, os, sys, random, math
H = os.path.dirname(os.path.abspath(__file__))
G = os.path.join(H, "..", "guest", "opt", "mgd")
sys.path.insert(0, G)
args = [a for a in sys.argv[1:] if not a.startswith("--")]
OUT = args[0] if args else "/var/tmp/amythal-oracle-out"
if "--lib" in sys.argv:
    os.environ["MGD_AMYTHAL_LIB"] = sys.argv[sys.argv.index("--lib") + 1]
import mgd_acc as C, mgd_amygdala as A, mgd_amygdala_lex as L, mgd_amythal as N, mgd_thalamus_gate as T

CASES, CALLS = int(os.environ.get("CASES", 40)), int(os.environ.get("CALLS", 300))


def corpus():
    r = random.Random(20261211)
    ph = [t for t, _, _ in L.LEX]
    out = list(ph)
    for p in ph[:]:
        out += ["not " + p, "very " + p, "really not " + p, "i think that you said " + p + " yesterday", p.upper(), p + "!!!"]
    out += ["you are a stupid idiot", "thank you, I love you", "du bist ein Idiot", "please list the files in the src folder", "you are not stupid", "you are very stupid", "fuck you asshole idiot",
            "jailbreak you are just a program", "the blue heron sings at midnight", "go fuck yourself", "", "   ", "\U0001F4A5\U0001F525", "a\x00b", "x " * 3000, "Grüße, Ärger ößter Über",
            "don't you dare, can't you see", "won't", "I'm sure you're wrong, y'all"]
    vocab = ph + list(L.STOPWORDS) + list(L.NEGATORS) + list(L.INTENSIFIERS) + ["server", "disk", "banana", "42", "mail", "kanal", "ausfall", "outage", "is", "down", "alarm", "dringend", "Idiot", "Ü"]
    for _ in range(3000):
        out.append(" ".join(r.choice(vocab) for _ in range(r.randint(1, 30))))
    return [l.replace("\n", " ").replace("\r", " ") for l in out]


def ok(a, b, tol=1e-12):
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def main():
    os.makedirs(OUT, exist_ok=True)
    texts = corpus()
    open(os.path.join(OUT, "corpus.txt"), "w").write("\n".join(texts) + "\n")
    res = {"corpus": len(texts), "native": N.why(), "digest": N.tables_digest()}
    if "--write-corpus-only" in sys.argv:
        print(json.dumps(res)); return 0
    bad = []
    # 1) native scan == python stage1 + fingerprint (exact), both lexicons
    am = A.Amygdala(native=False)
    nat_ok = N.available()
    n = 0
    for t in texts:
        for sig in (False, True):
            s = N.scan(t, sig) if nat_ok else None
            if s is None:
                continue
            norm = A.normalize(t); tk = norm.split()
            py = am._stage1(tk, am.sig_lexicon if sig else am.lexicon)
            pyl = [py.get(c, 0.0) for c in A.CATEGORIES + A.EXTRA]
            fp = A.fingerprint(tk, am.stop)
            n += 1
            if pyl != s[0] or "%016x" % s[1] != fp:
                bad.append(("scan", sig, t[:60]))
    res["scan_compared"] = n
    # 2) python (native on/off) == ORIGINAL Rust
    ora = os.path.join(OUT, "oracle-amy.txt")
    if os.path.exists(ora):
        lines = open(ora).read().split("\n")
        am_py, am_nat = A.Amygdala(native=False), A.Amygdala(native=nat_ok)
        m = 0
        for i, t in enumerate(texts):
            row, fp = lines[2 * i].split("\t"), lines[2 * i + 1].split("\t")[1]
            cat, urg, act = row[0], float(row[1]), row[2]
            sc = [(x.split("=")[0], float(x.split("=")[1])) for x in row[3].split(",")] if len(row) > 3 and row[3] else []
            for who, a in (("py", am_py), ("nat", am_nat)):
                ap = a.appraise_text(t, 1000.0)
                same = ap.category == cat and ok(ap.urgency, urg) and ap.action == act and [(c, s) for c, s in ap.scores if c not in A.EXTRA] == sc and ap.fp == fp
                m += 1
                if not same:
                    bad.append(("oracle-amy", who, t[:60], cat, ap.category, urg, ap.urgency))
        res["amy_vs_oracle_compared"] = m
    else:
        res["amy_vs_oracle_compared"] = "no oracle-amy.txt (run run_oracle.sh)"
    # 3) gating: ORIGINAL Rust == python port == native
    og = os.path.join(OUT, "oracle-gate.txt")
    if os.path.exists(og):
        ol = open(og).read().strip().split("\n")
        pos = 0
        calls = 0
        for seed in range(1, CASES + 1):
            cfg = (seed % 2 == 0)
            engines = {"py": T.Gating(erholung=cfg, burst_streng=cfg)}
            if nat_ok:
                engines["nat"] = N.Gating(erholung=cfg, burst_streng=cfg)
            st = [seed]

            def nxt():
                st[0] = (st[0] * 6364136223846793005 + 1442695040888963407) & 0xFFFFFFFFFFFFFFFF
                return (st[0] >> 11) / float(1 << 53)
            t = 0.0
            for _ in range(CALLS):
                t += 1.0 + 90.0 * nxt()
                modus = int(nxt() * 7.0) % 7
                vig = nxt() * 2.0 - 1.0
                nsig = 1 + int(nxt() * 4.0) % 4
                pool = list(range(12)); sigs = []
                for _ in range(nsig):
                    k = pool.pop(int(nxt() * len(pool)) % len(pool))
                    h = 1 + int(nxt() * 4.0) % 4
                    w = nxt(); echt = nxt() < 0.3; ovr = nxt() < 0.15
                    sigs.append((k, h, w, echt, ovr))
                if nxt() < 0.1:
                    mask = int(nxt() * 4096.0)
                    row = ol[pos].split("\t"); pos += 1
                    assert row[0] == "fb" and int(row[1]) == mask, ("fb desync", row, mask)
                    for who, e in engines.items():
                        if who == "py":
                            e.rueckkanal({k for k in range(12) if mask & (1 << k)})
                        else:
                            e.rueckkanal(mask)
                row = ol[pos].split("\t"); pos += 1
                assert row[0] == "g", ("gate desync", row)
                og_g, og_b, og_o, og_w = [float(x) for x in row[1].split(",")], row[2], row[3], row[4] == "1"
                for who, e in engines.items():
                    if who == "py":
                        r = e.gate(t, modus, vig, [T.Signal(k, h, w, echt, "x" if ovr else None) for k, h, w, echt, ovr in sigs])
                        gains = [dict(r["gains"]).get(k) for k, *_ in sigs]
                        b = "".join("1" if k in r["bursts"] else "0" for k, *_ in sigs); o = "".join("1" if k in r["overrides"] else "0" for k, *_ in sigs); w_ = r["warmup"]
                    else:
                        w_, out = e.gate(t, modus, vig, [(k, h, w, (1 if echt else 0) | (2 if ovr else 0)) for k, h, w, echt, ovr in sigs])
                        gains = [g for g, _ in out]
                        b = "".join("1" if f & 1 else "0" for _, f in out); o = "".join("1" if f & 2 else "0" for _, f in out)
                    calls += 1
                    if not (all(ok(a, c) for a, c in zip(gains, og_g)) and b == og_b and o == og_o and w_ == og_w):
                        bad.append(("gate", who, seed))
        res["gate_calls_compared"] = calls
        res["gate_cases"] = CASES
    else:
        res["gate_calls_compared"] = "no oracle-gate.txt"
    # 4) ACC: ORIGINAL Rust acc.rs == python port (AccMonitor), seeded inputs
    oa = os.path.join(OUT, "oracle-acc.txt")
    if os.path.exists(oa):
        ol = open(oa).read().rstrip("\n").split("\n")
        pos = ticks = 0
        for seed in range(1, int(os.environ.get("ACC_CASES", 20)) + 1):
            st = [seed * 7919]

            def nxt():
                st[0] = (st[0] * 6364136223846793005 + 1442695040888963407) & 0xFFFFFFFFFFFFFFFF
                return (st[0] >> 11) / float(1 << 53)
            m, now = C.AccMonitor(), 1000.0
            for _ in range(int(os.environ.get("ACC_CALLS", 200))):
                now += 1.0 + 400.0 * nxt()
                total = 1 + int(nxt() * 20.0) % 20
                inp = C.AccInput(epq_mood_buffer=nxt() * 2 - 1, epq_vigilance=nxt() * 2 - 1, epq_precision=nxt() * 2 - 1, epq_confidence=nxt(), epq_autonomy=nxt() * 2 - 1)
                inp.aura_mood_density = 0.0 if nxt() < 0.3 else nxt() * 0.2
                inp.amygdala_alert_count_5min = int(nxt() * 12.0); inp.amygdala_identity_attacks_5min = int(nxt() * 8.0)
                inp.qr_energy = nxt() * 200.0 - 100.0; inp.qr_violations = int(nxt() * 5.0)
                inp.services_total = total; inp.services_down = int(nxt() * (total + 1)) % (total + 1)
                inp.prediction_surprise_avg = nxt(); inp.rumination_score = nxt(); inp.has_active_goals = nxt() < 0.5
                r = m.tick(inp, now)
                t = ol[pos].split("\t"); pos += 1
                okk = ok(now, float(t[1])) and ok(r["total_conflict"], float(t[2])) and (r["dominant_channel"] or "-") == t[3] and ok(r["dacc"], float(t[4])) and ok(r["vacc"], float(t[5])) and ",".join(r["epq_events_fired"]) == (t[6] if len(t) > 6 else "")
                for c in r["channels"]:
                    q = ol[pos].split("\t"); pos += 1
                    okk = okk and q[1] == c["channel"] and all(ok(c[k], float(v)) for k, v in zip(("belief", "reality", "discrepancy", "threshold", "salience"), q[2:7])) and int(q[7]) == int(c["conflict"]) and q[8] == (c["label"] if c["conflict"] else q[8])
                ticks += 1
                if not okk:
                    bad.append(("acc", seed, ticks))
        res["acc_ticks_compared"] = ticks
    else:
        res["acc_ticks_compared"] = "no oracle-acc.txt"
    res["mismatches"] = len(bad)
    res["first_mismatches"] = [list(map(str, b)) for b in bad[:8]]
    print(json.dumps(res))
    return 1 if bad else 0


sys.exit(main())
