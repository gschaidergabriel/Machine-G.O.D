#!/usr/bin/env python3
"""Parity Python Gating == Rust (amythal cdylib) on the thal2 replay (profile off and on, both scenarios): decisions and gains must be identical (1e-9). usage: thal2_parity.py"""
import json, os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
PROF = os.path.join(HERE, "..", "guest", "opt", "mgd", "profiles", "thalamus-cal2.json")
res, ok = {}, True
for scen in (["--calm"], ["--calm", "--dense"]):
    for pname, pargs in (("off", []), ("cal2", ["--profile", PROF])):
        g = {}
        for nat in ("py", "rust"):
            out = "/var/tmp/thal2/par_%s.json" % nat
            subprocess.run([sys.executable, os.path.join(HERE, "thal2_replay.py")] + scen + pargs + (["--native"] if nat == "rust" else []) + ["--gains", out], check=True, stdout=subprocess.DEVNULL)
            g[nat] = json.load(open(out))
        n = len(g["py"])
        md = max(abs(a - b) for a, b in zip(g["py"], g["rust"]))
        dec = sum(1 for a, b in zip(g["py"], g["rust"]) if (a >= 0.25) != (b >= 0.25))
        key = "%s/%s" % (" ".join(scen), pname)
        res[key] = {"n": n, "equal_len": len(g["py"]) == len(g["rust"]), "max_abs_diff": md, "decision_diffs": dec}
        ok &= len(g["py"]) == len(g["rust"]) and md < 1e-9 and dec == 0
print(json.dumps({"parity_ok": ok, "runs": res}, indent=1))
sys.exit(0 if ok else 1)
