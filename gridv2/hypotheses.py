#!/usr/bin/env python3
"""gridv2/hypotheses.py -- every hypothesis measured ALONE vs baseline on TUNE seeds 1..10 (output: hyp_results.txt)."""
import json, subprocess, sys, os
os.chdir(os.path.dirname(os.path.abspath(__file__)))
H = [
 ["H1a z_floor 0.03->0.015", {"z_floor": 0.015}], ["H1a z_floor 0.03->0.008", {"z_floor": 0.008}],
 ["H1b sigma warm-up (alpha=max(0.02,1/n))", {"sig_warm": 1}],
 ["H1c z_eps=0.01 (small z-floor only in z)", {"z_eps": 0.01}],
 ["H2a fatigue off", {"fatigue_alpha": 0.0}], ["H2b fatigue 0.8", {"fatigue_alpha": 0.8}],
 ["H3a zabs 3.5", {"zabs": 3.5}], ["H3b zabs 5", {"zabs": 5.0}],
 ["H3c cold-start threshold boost k=2", {"cold_k": 2.0}],
 ["H3d materiality |e|>=0.08", {"mat": 0.08}],
 ["H3e offset_weight 1.0 (symmetric)", {"offset_weight": 1.0}],
 ["H4a lateral inhibition 0.5", {"li": 0.5}], ["H4b winner margin 1.5x", {"margin": 1.5}],
 ["H4c common-mode rejection 1.0", {"cm": 1.0}],
 ["H5a WTA hysteresis 0.3", {"hys": 0.3}], ["H5b WTA hysteresis 0.6", {"hys": 0.6}],
 ["H6 baseline hold 1 step + 2-step evidence + rebaseline (hold_k 3, zabs 5)", {"acc": 1, "hold_n": 1, "hold_k": 3.0, "zabs": 5.0}],
 ["H7 refractory 1 step (on FINAL, see below)", {}],
]
H = [h for h in H if not h[0].startswith("H7")]
sys.path.insert(0, ".")
import engines
H += [["FINAL v2x (all of the above combined)", engines.FINAL],
      ["FINAL minus H6", {k: v for k, v in engines.FINAL.items() if k not in ("acc",)}],
      ["FINAL minus H1b sig_warm", {k: v for k, v in engines.FINAL.items() if k != "sig_warm"}],
      ["FINAL minus H3c cold_k", {k: v for k, v in engines.FINAL.items() if k != "cold_k"}],
      ["FINAL minus H3d mat", {k: v for k, v in engines.FINAL.items() if k != "mat"}],
      ["FINAL minus H3e offset_weight=1", {k: v for k, v in engines.FINAL.items() if k != "offset_weight"}],
      ["FINAL minus H1c z_eps", {k: v for k, v in engines.FINAL.items() if k != "z_eps"}],
      ["FINAL + refractory 1", dict(engines.FINAL, refr=1)],
      ["FINAL + fatigue off", dict(engines.FINAL, fatigue_alpha=0.0)],
      ["FINAL + lateral inhib 0.5", dict(engines.FINAL, li=0.5)],
      ["FINAL + hysteresis 0.3", dict(engines.FINAL, hys=0.3)]]
out = subprocess.run([sys.executable, "sweep.py", json.dumps(H)], capture_output=True, text=True)
print(out.stdout + out.stderr)
open("hyp_results.txt", "w").write(out.stdout)
