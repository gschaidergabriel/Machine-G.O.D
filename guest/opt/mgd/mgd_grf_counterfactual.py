#!/usr/bin/env python3
"""Counterfactual self-simulation for GRF self-model. Runs REAL organ code on deep copies, never writes real state/DB/log. Stdlib only."""
import copy
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_grf as GRF
import mgd_grf_data as DA
import mgd_grf_agenda as AG


def _run_step(payload, conn, t, perturb=None):
    """Create GRF from payload, apply perturb, run one step, return (summary_dict, grf_instance)."""
    g = GRF.GRF()
    g.restore(copy.deepcopy(payload))

    # Apply perturbation before step
    if perturb:
        # features perturbation: override raw features before standardisation
        if "features" in perturb:
            orig_vector = g.vector

            def patched_vector(c, t_vec=None, emb=None, learn_std=True):
                f, flags, _, _ = orig_vector(c, t_vec, emb, learn_std=False)   # learn the standardizer once, on the perturbed values
                for k, v in perturb["features"].items():
                    if k in f:
                        f[k] = float(v)
                    else:
                        raise ValueError(f"unknown feature key: {k}")
                # Re-standardise with modified features
                x = [f[k] for k in DA.X]
                u = [f[k] for k in DA.USER]
                if learn_std:
                    g.std_x.update(x)
                    g.std_u.update(u)
                return f, flags, g.std_x.z(x), g.std_u.z(u)

            g.vector = patched_vector

        # world_surprise perturbation: force S_w ("what if the world became unpredictable")
        if "world_surprise" in perturb:
            if g.world is None:
                raise ValueError("world organ is off")
            orig_world_step = g.world.step

            def patched_world_step(u, now=None):
                res = orig_world_step(u, now)
                res["S_w"] = float(perturb["world_surprise"])
                return res

            g.world.step = patched_world_step

        # regime perturbation: wrap nar.step to force regime
        if "regime" in perturb:
            orig_nar_step = g.nar.step

            def patched_nar_step(z):
                res = orig_nar_step(z)
                res["regime"] = perturb["regime"]
                # Also update the narrative object's regime for consistency
                if res.get("S"):
                    res["S"]["regime"] = perturb["regime"]
                return res

            g.nar.step = patched_nar_step

        # tonic_da perturbation: force valence output
        if "tonic_da" in perturb:
            orig_val_step = g.val.step

            def patched_val_step(F, z_self, z_world4, z_goal):
                res = orig_val_step(F, z_self, z_world4, z_goal)
                res["tonic_da"] = float(perturb["tonic_da"])
                g.val.tonic_da = float(perturb["tonic_da"])
                return res

            g.val.step = patched_val_step

    # Run one step with all optional args None/False
    rec = g.step(conn, cw=None, sd=None, t=t, probes=None, post=None, llm=None, fetch=None, act=False)
    return _make_summary(g, rec), g


def _make_summary(g, rec):
    """Build summary dict from GRF instance and step record."""
    parts = rec.get("parts", {})
    sm = parts.get("self_model", {})
    val = parts.get("valence", {})
    nar = parts.get("narrative", {})
    meta = parts.get("meta_grid", {})
    agenda = parts.get("agenda", {})

    # Compute agenda choice without running probes
    z_self = sm.get("z_self", [0.0] * 4)
    z_goal = g.prev.get("z_goal", [0.0] * 4)
    confidence_self = meta.get("confidence_self", 0.5)
    explore = meta.get("explore", False)
    explore_boost = parts.get("explore_boost", meta.get("explore_boost", 2.0 if explore else 1.0))   # world-adjusted when the world organ is on

    efe_table = {}
    for action in AG.ACTIONS:
        risk, ambiguity, epistemic = g.ag._compute_efe(action, z_self, z_goal, confidence_self, explore_boost)
        efe = risk + ambiguity - epistemic
        efe_table[action] = round(efe, 4)

    best_action = min(efe_table, key=efe_table.get) if efe_table else "noop"

    # Weakest meta cell
    cells = meta.get("cells", {})
    weakest = None
    if cells:
        weakest = min(cells.items(), key=lambda kv: kv[1].get("mean", 1.0))
        weakest = f"{weakest[0]} (mean {weakest[1].get('mean', 0.0):.3f})"

    return {
        "z_self": sm.get("z_self", [0.0] * 4),
        "F": sm.get("F", 0.0),
        "recon_loss": sm.get("recon_loss", 0.0),
        "r": val.get("r", 0.0),
        "V": val.get("V", 0.0),
        "tonic_da": val.get("tonic_da", 0.5),
        "regime": nar.get("regime", "steady"),
        "explore": meta.get("explore", False),
        "explore_boost": explore_boost,
        "confidence_self": confidence_self,
        "weakest_meta_cell": weakest,
        "agenda_action": best_action,
        "efe_table": efe_table,
    }


def _delta(baseline, counterfactual):
    """Compute numeric differences between two summaries."""
    keys = ["z_self", "F", "recon_loss", "r", "V", "tonic_da", "confidence_self", "explore_boost"]
    out = {}
    for k in keys:
        bv = baseline.get(k)
        cv = counterfactual.get(k)
        if k == "z_self" and isinstance(bv, list) and isinstance(cv, list):
            out[k] = [round(cv[i] - bv[i], 6) for i in range(len(bv))]
        elif isinstance(bv, (int, float)) and isinstance(cv, (int, float)):
            out[k] = round(cv - bv, 6)
    return out


def _changed(baseline, counterfactual):
    """Human-readable list of what changed."""
    changes = []
    if baseline.get("regime") != counterfactual.get("regime"):
        changes.append(f"regime {baseline['regime']}->{counterfactual['regime']}")
    if baseline.get("explore") != counterfactual.get("explore"):
        changes.append(f"explore {baseline['explore']}->{counterfactual['explore']}")
    if baseline.get("agenda_action") != counterfactual.get("agenda_action"):
        changes.append(f"agenda {baseline['agenda_action']}->{counterfactual['agenda_action']}")
    if baseline.get("weakest_meta_cell") != counterfactual.get("weakest_meta_cell"):
        changes.append(f"weakest cell {baseline.get('weakest_meta_cell')} -> {counterfactual.get('weakest_meta_cell')}")
    # Confidence change > 0.01
    bc = baseline.get("confidence_self", 0.5)
    cc = counterfactual.get("confidence_self", 0.5)
    if abs(cc - bc) > 0.01:
        changes.append(f"confidence {bc:.3f}->{cc:.3f}")
    # Tonic change > 0.001
    bt = baseline.get("tonic_da", 0.5)
    ct = counterfactual.get("tonic_da", 0.5)
    if abs(ct - bt) > 0.001:
        changes.append(f"tonic {bt:.3f}->{ct:.3f}")
    be, ce = baseline.get("explore_boost", 1.0), counterfactual.get("explore_boost", 1.0)
    if abs(ce - be) > 0.01:
        changes.append(f"explore boost {be:.2f}->{ce:.2f}")
    return changes


def simulate(payload, conn, perturb, t=None):
    """Run baseline and counterfactual, return comparison dict."""
    t = time.time() if t is None else t
    baseline_summary, _ = _run_step(payload, conn, t, perturb=None)
    counterfactual_summary, _ = _run_step(payload, conn, t, perturb=perturb)

    return {
        "perturb": perturb,
        "baseline": baseline_summary,
        "counterfactual": counterfactual_summary,
        "delta": _delta(baseline_summary, counterfactual_summary),
        "changed": _changed(baseline_summary, counterfactual_summary),
    }


def standard_sweep(payload, conn, t=None):
    """Run standard perturbations, return list of short strings."""
    t = time.time() if t is None else t
    # Get baseline regime first
    baseline_summary, _ = _run_step(payload, conn, t, perturb=None)
    baseline_regime = baseline_summary.get("regime", "steady")

    perturbations = [
        {"regime": "steady"},
        {"regime": "drifting"},
        {"regime": "turbulent"},
        {"features": {"act_ok": 0.5}},
        {"features": {"user_n": 0.0}},
        {"features": {"grid_n": 0.0}},
    ]

    results = []
    for p in perturbations:
        # Skip regime equal to baseline
        if "regime" in p and p["regime"] == baseline_regime:
            continue
        res = simulate(payload, conn, p, t)
        b = res["baseline"]
        c = res["counterfactual"]
        parts = []
        if b.get("explore") != c.get("explore"):
            parts.append(f"explore {b['explore']}->{c['explore']}")
        if b.get("agenda_action") != c.get("agenda_action"):
            parts.append(f"agenda {b['agenda_action']}->{c['agenda_action']}")
        bc = b.get("confidence_self", 0.5)
        cc = c.get("confidence_self", 0.5)
        if abs(cc - bc) > 0.001:
            parts.append(f"confidence {bc:.3f}->{cc:.3f}")
        bt = b.get("tonic_da", 0.5)
        ct = c.get("tonic_da", 0.5)
        if abs(ct - bt) > 0.001:
            parts.append(f"tonic {bt:.3f}->{ct:.3f}")
        if not parts:
            parts.append("no significant change")
        label = ", ".join("%s=%s" % kv for kv in p["features"].items()) if "features" in p else "%s=%s" % next(iter(p.items()))
        s = "if " + label + ": " + ", ".join(parts)
        if len(s) > 200:
            s = s[:197] + "..."
        results.append(s)
    return results[:6]


def _check_kill(sd):
    kill_files = [os.path.join(sd, "KILL"), os.path.join(sd, "COUNTERFACTUAL_KILL")]
    return any(os.path.exists(f) for f in kill_files)


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--state", default=None)
    parser.add_argument("--perturb", default=None)
    parser.add_argument("--sweep", action="store_true")
    args = parser.parse_args()

    sd = args.state or GRF.state_dir(None)
    if GRF.mode() == "off" or _check_kill(sd):
        print(json.dumps({"killed": True}))
        return 0

    payload, why = GRF.load_state(sd)
    if payload is None:
        print(json.dumps({"error": f"no state: {why}"}))
        return 1

    # Check state file mtime/size before
    state_file = os.path.join(sd, "grf_state.json")
    stat_before = os.stat(state_file) if os.path.exists(state_file) else None

    c = DA.connect(args.db)
    t = time.time()

    try:
        if args.sweep:
            out = standard_sweep(payload, c, t)
        else:
            if not args.perturb:
                print(json.dumps({"error": "missing --perturb"}))
                return 1
            perturb = json.loads(args.perturb)
            out = simulate(payload, c, perturb, t)
    finally:
        c.close()

    # Verify state file unchanged
    if stat_before and os.path.exists(state_file):
        stat_after = os.stat(state_file)
        if stat_before.st_mtime != stat_after.st_mtime or stat_before.st_size != stat_after.st_size:
            print(json.dumps({"error": "state file modified"}), file=sys.stderr)
            return 1

    print(json.dumps(out, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
