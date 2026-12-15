#!/usr/bin/env python3
"""gridv2/parity.py -- Python engine vs Rust process, bit-exact (winner, max_score, thresh) on fixed seeds. usage: parity.py [rust-binary]"""
import json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engines, scen

BIN = sys.argv[1] if len(sys.argv) > 1 else "/var/tmp/mgd-target-gridv2/release/gridv2rs"


def run(cfgname, pyfactory, seeds, profiles, T=3000):
    p = subprocess.Popen([BIN, "serve", "--cfg", cfgname], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
    n = bad = 0
    for sd in seeds:
        for prof in profiles:
            xs, _ = scen.gen_stream(sd, T, prof, True)
            p.stdin.write("reset\n"); p.stdin.flush(); p.stdout.readline()
            e = pyfactory()
            for k0 in range(0, len(xs), 200):
                chunk = xs[k0:k0 + 200]
                p.stdin.write("".join(("nil\n" if x is None else " ".join(repr(v) for v in x) + "\n") for x in chunk)); p.stdin.flush()
                for x in chunk:
                    w = e.step(x)
                    r = json.loads(p.stdout.readline())
                    n += 1
                    if r["w"] != w or r["max"] != e.max_score or r["th"] != e.thresh:
                        bad += 1
                        if bad < 4:
                            print("MISMATCH", cfgname, sd, prof, r, w, e.max_score, e.thresh)
    p.stdin.close(); p.wait()
    return n, bad


if __name__ == "__main__":
    tot_bad = 0
    for name, fac in (("base", lambda: engines.make("base")), ("v2x", lambda: engines.make("v2x")), ("v2xd", lambda: engines.make("v2xd"))):
        n, bad = run(name, fac, list(range(1, 21)) + list(range(101, 111)), "ABC")
        print("parity %s steps=%d mismatches=%d %s" % (name, n, bad, "PASS" if bad == 0 else "FAIL"))
        tot_bad += bad
    sys.exit(1 if tot_bad else 0)
