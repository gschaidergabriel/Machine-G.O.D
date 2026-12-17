#!/usr/bin/env python3
"""gridv2/sweep.py -- single-hypothesis sweeps on TUNE seeds 1..10 (never the test seeds). usage: sweep.py '<json list of [name, cfg]>' [seeds]"""
import json, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench, engines

def run(items, seeds):
    base = {p: bench.evaluate(lambda: engines.Engine(), seeds, p) for p in "ABC"}
    print("%-34s %7s %7s %7s | ratio A  B  C | recA  precA  recB  precB flickB" % ("variant", "S_A", "S_B", "S_C"))
    for name, cfg in [("base", {})] + items:
        r = {p: bench.evaluate(lambda: engines.Engine(**cfg), seeds, p) for p in "ABC"}
        print("%-34s %7.2f %7.2f %7.2f | %5.2f %5.2f %5.2f | %.3f %.3f %.3f %.3f %.3f" % (
            name, r["A"]["S"], r["B"]["S"], r["C"]["S"], r["A"]["S"] / base["A"]["S"], r["B"]["S"] / base["B"]["S"], r["C"]["S"] / base["C"]["S"],
            r["A"]["recall"], r["A"]["prec"], r["B"]["recall"], r["B"]["prec"], r["B"]["flicker_per100"]))

if __name__ == "__main__":
    items = json.loads(sys.argv[1])
    seeds = bench.parse_seeds(sys.argv[2]) if len(sys.argv) > 2 else list(range(1, 11))
    run(items, seeds)
