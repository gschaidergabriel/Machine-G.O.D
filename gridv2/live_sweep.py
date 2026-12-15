#!/usr/bin/env python3
"""gridv2/live_sweep.py -- GRIDV2b: Einzelvariationen von v2x auf den ECHTEN Daten (Metrik live_metric.py, Hash in GRIDV2.md). Auswahl NUR nach Tune-Haelfte,
Holdout (2. Haelfte) wird mit ausgegeben, aber nicht zum Waehlen benutzt. usage: live_sweep.py [json-out]"""
import json, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engines, live_metric as lm

GRID = [("base", None), ("v2x", {})]
for k, vals in (("offset_weight", [0.4, 0.6, 0.8]), ("zabs", [4.0, 4.5, 6.0, 8.0]), ("hold_k", [2.5, 4.0, 5.0]), ("hold_n", [0, 2, 3]), ("acc_k", [3, 4]),
                ("mat", [0.0, 0.2, 0.5]), ("cold_k", [0.0, 1.0]), ("refr", [1, 2, 3]), ("z_eps", [0.0, 0.02, 0.03]), ("alpha_base", [0.05, 0.2, 0.3]),
                ("alpha_burst", [0.3, 0.9]), ("fatigue_alpha", [0.0, 0.8]), ("sig_warm", [0]), ("acc", [0])):
    for v in vals:
        GRID.append(("%s=%s" % (k, v), {k: v}))
GRID += [("acc=0+offset0.4", dict(acc=0, offset_weight=0.4)), ("offset0.4+zabs4", dict(offset_weight=0.4, zabs=4.0)),
         ("acc=0+offset0.4+zabs4", dict(acc=0, offset_weight=0.4, zabs=4.0)),
         # GRIDV2b: gezielt gegen den Doppelalarm beim Rueckgang (Ursache: 2-Schritt-Evidenz auf Abwaerts-Ereignisse)
         ("acc_up_only=1", dict(acc_up_only=1)), ("hold_n_dn=0", dict(hold_n_dn=0)), ("hold_n_dn=2", dict(hold_n_dn=2)),
         ("acc_up_only=1+offset0.4", dict(acc_up_only=1, offset_weight=0.4)), ("acc_up_only=1+offset0.6", dict(acc_up_only=1, offset_weight=0.6)),
         ("once=1", dict(once=1)), ("once=2", dict(once=2)), ("once=1+refr1", dict(once=1, refr=1)),
         ("ret_win=2", dict(ret_win=2)), ("ret_win=4", dict(ret_win=4)), ("ret_win=8", dict(ret_win=8)), ("ret_win=4+once1", dict(ret_win=4, once=1)),
         ("acc_up_only=1+hold_n2", dict(acc_up_only=1, hold_n=2))]


def make(cfg):
    if cfg is None:
        return engines.Engine()
    return engines.Engine(**dict(engines.FINAL, **cfg))


def main():
    rows = lm.load()
    half = len(rows) // 2
    out = []
    print("%-26s | tune: S     R     P    FA | hold: S     R     P    FA | all alarms" % "variant")
    for name, cfg in GRID:
        W = lm.run_winners(rows, lambda c=cfg: make(c))
        t = lm.score(rows, W, 0, half)
        h = lm.score(rows, W, half, len(rows))
        a = lm.score(rows, W)
        out.append(dict(name=name, cfg=cfg, tune=t, hold=h, all=a))
        print("%-26s | %6.2f %.3f %.3f %3d | %6.2f %.3f %.3f %3d | %d" % (name, t["S"], t["R"], t["P"], t["fa"], h["S"], h["R"], h["P"], h["fa"], a["alarms"]))
    if len(sys.argv) > 1:
        json.dump(out, open(sys.argv[1], "w"), indent=1)


if __name__ == "__main__":
    main()
