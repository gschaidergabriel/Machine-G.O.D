#!/usr/bin/env python3
"""Acceptance tests for mgd_eea_hyper.py: the hyperposition field of EEA spec 11.4: weighted semantic activation over memories WITHOUT collapsing to one averaged embedding;
keeps references, individual activations, provenance, uncertainty, pairwise and higher-order interaction candidates. Stdlib only."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_eea_hyper as H


def fld():
    f = H.Field()
    f.add("m1", [1.0, 0.0], act=1.0, prov="obs:cpu", unc=0.1)
    f.add("m2", [0.9, 0.1], act=0.8, prov="obs:load", unc=0.2)
    f.add("m3", [0.0, 1.0], act=0.5, prov="reflection:7", unc=0.4)
    return f


def test_items_keep_their_identity_and_provenance():
    f = fld()
    top = f.top(3, q=[0.0, 0.0, 0.0], mu=[[0.0, 0.0]] * 3, x=[0.0, 0.0])
    assert [t["ref"] for t in top] == ["m1", "m2", "m3"] or {t["ref"] for t in top} == {"m1", "m2", "m3"}
    assert all({"ref", "w", "act", "prov", "unc"} <= set(t) for t in top) and abs(sum(t["w"] for t in top) - 1.0) < 1e-9
    assert next(t for t in top if t["ref"] == "m3")["prov"] == "reflection:7"


def test_state_changes_the_weights_not_the_items():
    f = fld()
    mu = [[2.0, 0.0], [0.0, 0.0], [0.0, 2.0]]
    a = {t["ref"]: t["w"] for t in f.top(3, [0, 0, 0], mu, [1.0, 0.0])}
    b = {t["ref"]: t["w"] for t in f.top(3, [0, 0, 0], mu, [0.0, 1.0])}
    assert a["m1"] > b["m1"] and a["m3"] < b["m3"] and set(a) == set(b)


def test_superposition_exists_but_never_replaces_the_items():
    f = fld()
    z = f.z([0, 0, 0], [[0.0, 0.0]] * 3, [0.0, 0.0])
    assert len(z) == 2 and len(f.items) == 3 and f.items[0]["vec"] == [1.0, 0.0]


def test_pairwise_and_higher_order_interaction_candidates():
    f = fld()
    p = f.pairs(2, [0, 0, 0], [[0.0, 0.0]] * 3, [0.0, 0.0])
    assert p[0]["refs"] == ("m1", "m2") and p[0]["score"] > p[1]["score"] and len(p) == 2
    t = f.triples(1, [0, 0, 0], [[0.0, 0.0]] * 3, [0.0, 0.0])
    assert t[0]["refs"] == ("m1", "m2", "m3") and t[0]["score"] > 0


def test_activation_decays_continuously_and_uncertainty_widens():
    f = fld()
    f.decay(dt=21600.0, factor=0.9, cycle_s=21600.0)                    # the daemon's consolidation constant
    assert abs(f.items[0]["act"] - 0.9) < 1e-12 and f.items[0]["unc"] >= 0.1
    f.decay(dt=21600.0 * 100, factor=0.9, cycle_s=21600.0)
    assert f.items[0]["act"] < 0.01 and all(0.0 <= i["unc"] <= 1.0 for i in f.items)


def main():
    import json, traceback
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn(); res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1; res[name[5:]] = ["FAIL", traceback.format_exc()[-600:]]
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
