#!/usr/bin/env python3
"""Latency of the hot paths, Python vs native (microseconds, per call, time.perf_counter_ns). Fixed seeds. usage: bench.py [--lib path] [N] -> JSON"""
import json, os, random, statistics, sys, time
G = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "guest", "opt", "mgd")
sys.path.insert(0, G)
if "--lib" in sys.argv:
    os.environ["MGD_AMYTHAL_LIB"] = sys.argv[sys.argv.index("--lib") + 1]
import mgd_amygdala as A, mgd_amythal as N, mgd_thalamus_gate as T, mgd_amygdala_lex as L
nums = [a for a in sys.argv[1:] if a.isdigit()]
NN = int(nums[0]) if nums else 3000


def pct(v, p):
    v = sorted(v)
    return round(v[min(len(v) - 1, int(len(v) * p))] / 1000.0, 2)


def timeit(fn, args):
    out = []
    for a in args:
        t = time.perf_counter_ns(); fn(*a); out.append(time.perf_counter_ns() - t)
    return {"p50_us": pct(out, .5), "p99_us": pct(out, .99), "mean_us": round(statistics.mean(out) / 1000.0, 2)}


r = random.Random(11)
words = [t for t, _, _ in L.LEX][:200] + list(L.STOPWORDS)[:60] + ["server", "disk", "mail", "banana"]
short = [(" ".join(r.choice(words) for _ in range(r.randint(3, 12))),) for _ in range(NN)]
long_ = [(" ".join(r.choice(words) for _ in range(r.randint(150, 250))),) for _ in range(NN // 5)]
res = {"native": N.why(), "n": NN}
py, nat = A.Amygdala(native=False), A.Amygdala(native=True)
for name, data in (("short_msg", short), ("long_msg", long_)):
    res["appraise_text_" + name] = {"python": timeit(lambda t: py.appraise_text(t, 1000.0), data), "native": timeit(lambda t: nat.appraise_text(t, 1000.0), data) if N.available() else None}
    tk = [(A.normalize(t[0]).split(),) for t in data]
    res["stage1_only_" + name] = {"python": timeit(lambda t: (py._stage1(t, py.lexicon), A.fingerprint(t, py.stop)), tk), "native": timeit(lambda t: N.scan(t, False), data) if N.available() else None}
# gate: one signal per call (as the Gate does) and 6 signals per call
def gate_args(per):
    t, out = 0.0, []
    for i in range(NN):
        t += 5.0 + r.random() * 50
        out.append((t, i % 2, 0.0, [(k, 1 + r.randint(0, 3), r.random(), 1 if r.random() < .3 else 0) for k in r.sample(range(12), per)]))
    return out
for per in (1, 6):
    ga = gate_args(per)
    pg = T.Gating(); ng = N.Gating() if N.available() else None
    res["gate_%d_signal" % per] = {"python": timeit(lambda t, m, v, s: pg.gate(t, m, v, [T.Signal(k, h, w, bool(f & 1), "x" if f & 2 else None) for k, h, w, f in s]), ga),
                                   "native": timeit(lambda t, m, v, s: ng.gate(t, m, v, s), ga) if ng else None}
print(json.dumps(res, indent=1))
