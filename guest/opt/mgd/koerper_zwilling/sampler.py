"""koerper_zwilling/sampler.py -- low-priority time-series recorder (JSONL) for fitting/validating the twin.

Records fast channels every INTERVAL s, sched-latency probe, and a process-table memory sum every 30 s.
Optional --excite: harmless nice-10 CPU bursts (60 s on / 120 s off) to give the thermal fit some excitation.
"""
import json
import os
import subprocess
import sys
import time

from koerper_zwilling import sense


def latency_probe(n=40):
    """Overshoot of a 1 ms sleep in microseconds: median and p95. A scheduler-latency proxy."""
    xs = []
    for _ in range(n):
        t = time.perf_counter()
        time.sleep(0.001)
        xs.append((time.perf_counter() - t - 0.001) * 1e6)
    xs.sort()
    return {"med_us": xs[len(xs) // 2], "p95_us": xs[int(len(xs) * 0.95)]}


def proc_sums():
    ps = sense.procs()
    return {"n": len(ps), "rss_kb": sum(p["rss_kb"] for p in ps), "anon_kb": sum(p["anon_kb"] for p in ps)}


def main(minutes, interval=5.0, out=None, excite=False):
    out = out or os.path.join(os.path.dirname(__file__), "runs", "series.jsonl")
    end = time.time() + minutes * 60
    burners = []
    k = 0
    t_exc = time.time()
    with open(out, "a") as f:
        while time.time() < end:
            t0 = time.time()
            if excite:
                ph = (t0 - t_exc) % 180
                if ph < 60 and not burners:
                    burners = [subprocess.Popen(["nice", "-n", "10", "python3", "-c", "while True: pass"]) for _ in range(6)]
                if ph >= 60 and burners:
                    for b in burners:
                        b.kill()
                    burners = []
            rec = sense.fast_sample()
            rec["lat"] = latency_probe()
            rec["burn"] = len(burners)
            if k % 6 == 0:
                rec["procsum"] = proc_sums()
            f.write(json.dumps(rec) + "\n")
            f.flush()
            k += 1
            time.sleep(max(0.0, interval - (time.time() - t0)))
    for b in burners:
        b.kill()


if __name__ == "__main__":
    main(float(sys.argv[1]), float(sys.argv[2]) if len(sys.argv) > 2 else 5.0, excite="--excite" in sys.argv)
