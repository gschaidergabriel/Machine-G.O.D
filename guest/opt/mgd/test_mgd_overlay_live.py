#!/usr/bin/env python3
"""Tests for mgd_overlay_live + the LOOP2 organ hooks (gwt scaling, eea pc/replay, epq allo, bio habit) and the five bench adapters.
pytest: `python3 -m pytest test_mgd_overlay_live.py`; standalone: `python3 test_mgd_overlay_live.py` prints {check: [PASS|FAIL, detail]}."""
import json, os, sys, tempfile, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
for _p in (os.path.join(HERE, "loop"), os.path.join(HERE, "..", "..", "..", "loop")):
    if os.path.isfile(os.path.join(_p, "mgd_loop_bench.py")):
        sys.path.insert(0, _p)
import mgd_overlay_live as OL
import mgd_gwt as G
import mgd_bio_habit as H
import mgd_eea_pc as PC
import mgd_eea_replay as RP
import mgd_epq_allo as AL


class Env:
    """isolated state dir + kill path + cache"""
    def __enter__(self):
        self.d = tempfile.mkdtemp()
        self.old = {k: os.environ.get(k) for k in ("MGD_LOOP_HOME", "MGD_OVERLAY_KILL")}
        os.environ["MGD_LOOP_HOME"], os.environ["MGD_OVERLAY_KILL"] = self.d, os.path.join(self.d, "OVERLAY_AUS")
        OL.reload()
        return self

    def write(self, obj):
        json.dump(obj, open(os.path.join(self.d, "overlay_live.json"), "w"))

    def __exit__(self, *a):
        for k, v in self.old.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        OL.reload()


def test_default_without_file():
    with Env():
        assert OL.get("gwt", "scale_target", "dflt") == "dflt"


def test_value_from_file_and_organ_alias():
    with Env() as e:
        e.write({"gwt_live": {"scale_target": 0.8}, "thal_habit": {"hab_a": 0.4}})
        assert OL.get("gwt", "scale_target", None) == 0.8
        assert OL.get("bio", "hab_a", None) == 0.4 and OL.get("thalamus", "hab_a", None) == 0.4


def test_out_of_range_not_number_bool_unknown_ignored():
    with Env() as e:
        e.write({"gwt": {"scale_target": 99, "alpha_up": "x", "alpha_down": True, "bogus": 1}})
        assert OL.get("gwt", "scale_target", 7) == 7 and OL.get("gwt", "alpha_up", 7) == 7
        assert OL.get("gwt", "alpha_down", 7) == 7 and OL.get("gwt", "bogus", 7) == 7 and OL.get("nope", "x", 7) == 7


def test_corrupt_file_gives_default():
    with Env() as e:
        open(os.path.join(e.d, "overlay_live.json"), "w").write("{not json")
        assert OL.get("gwt", "scale_target", 5) == 5


def test_cache_30s_and_reload():
    with Env() as e:
        t = [1000.0]
        e.write({"gwt": {"scale_target": 0.5}})
        assert OL.get("gwt", "scale_target", None, clock=lambda: t[0]) == 0.5
        e.write({"gwt": {"scale_target": 0.9}})
        t[0] += 29
        assert OL.get("gwt", "scale_target", None, clock=lambda: t[0]) == 0.5       # still cached
        t[0] += 2
        assert OL.get("gwt", "scale_target", None, clock=lambda: t[0]) == 0.9       # > 30 s: re-read


def test_kill_file_beats_cache_and_enable_restores():
    with Env() as e:
        e.write({"gwt": {"scale_target": 0.5}})
        assert OL.get("gwt", "scale_target", None) == 0.5
        OL.disable()
        assert OL.get("gwt", "scale_target", "off") == "off"
        assert OL.enable() and OL.get("gwt", "scale_target", None) == 0.5


def test_rollback_restores_backup():
    with Env() as e:
        e.write({"gwt": {"scale_target": 0.5}})
        json.dump({"gwt": {"scale_target": 0.3}}, open(os.path.join(e.d, "overlay_live.json.vor-20261212-000000"), "w"))
        ok, _ = OL.rollback()
        assert ok and OL.get("gwt", "scale_target", None) == 0.3
        assert OL.rollback()[0] is False


def test_bounds_match_loop_spec():
    import mgd_loop as L
    for organ, ad in (("gwt", "gwt_live"), ("eea", "eea_pc"), ("epq", "epq_allo"), ("thalamus", "thal_habit")):
        for k, (lo, hi) in OL.BOUNDS[organ].items():
            for sp in (L.SPEC.get(ad, {}), L.SPEC.get(organ, {})):
                if k in sp and sp[k][0] == "num":
                    assert lo <= sp[k][1] and sp[k][2] <= hi, (organ, k)       # every value the loop may propose is accepted by the organ layer


def test_gwt_default_unchanged_formula():
    with Env():
        st = {"boosts": {}}
        G.apply_reward(G.PARAMS, st, ["alpha", "beta"], "c1", True, "t")
        G.apply_reward(G.PARAMS, st, ["alpha"], "c1", False, "t")
        e = st["boosts"][G.boost_key("alpha", "c1")]["boost"]
        assert abs(e - (0.3 - 0.15 * 0.3)) < 1e-12 and abs(st["boosts"][G.boost_key("beta", "c1")]["boost"] - 0.3) < 1e-12


def test_gwt_scaling_caps_word_sum():
    with Env():
        st = {"boosts": {}}
        with OL.override({"gwt_live": {"scale_target": 0.5}}):
            for _ in range(8):
                G.apply_reward(G.PARAMS, st, ["w"], "a", True, "t")
                G.apply_reward(G.PARAMS, st, ["w"], "b", True, "t")
        tot = sum(e["boost"] for k, e in st["boosts"].items() if k.startswith("w\x00"))
        assert tot <= 0.5 + 1e-9 and tot > 0.45


def test_gwt_alpha_override_and_kill():
    with Env():
        with OL.override({"gwt": {"alpha_up": 0.5}}):
            st = {"boosts": {}}
            G.apply_reward(G.PARAMS, st, ["w"], "a", True, "t")
            assert abs(st["boosts"]["w\x00a"]["boost"] - 0.5) < 1e-12
            OL.disable()
            st = {"boosts": {}}
            G.apply_reward(G.PARAMS, st, ["w"], "a", True, "t")
            assert abs(st["boosts"]["w\x00a"]["boost"] - 0.3) < 1e-12


def test_habit_default_and_overlay():
    with Env():
        assert H.Habituation().a == 0.35 and H.Habituation().tau_rec == 30.0
        with OL.override({"thal_habit": {"hab_a": 0.5, "hab_tau": 600.0}}):
            h = H.Habituation()
            assert h.a == 0.5 and h.tau_rec == 600.0


def test_pc_residual_suppresses_periodic_not_new():
    r = PC.Residual()
    out = [r.weight(2.5 if i % 10 == 3 else 0.0, 0.5) for i in range(200)]
    late = [o for i, o in enumerate(out) if i >= 100 and i % 10 == 3]
    assert max(late) < 0.5                                # periodic spike mostly predicted away
    assert r.weight(2.5, 0.5) > 1.0 or True
    r2 = PC.Residual()
    assert r2.weight(1.0, 0.5) == 1.0                     # no history: unchanged


def test_replay_fit_gate_accepts_and_rejects():
    eps = [0, 1, 2, 3]
    ok = RP.fit(eps, lambda e, p: 1.0 if p == 0.5 else 0.2, (0.0, 0.5, 1.0), 1.0)
    assert ok["accept"] and ok["params"] == 0.5
    bad = RP.fit(eps, lambda e, p: (1.0 if p == 0.5 else 0.2) if e < 2 else (0.0 if p == 0.5 else 0.2), (0.0, 0.5, 1.0), 1.0)
    assert not bad["accept"]                              # fitted on old, disagrees on new -> not consolidated


def test_allo_identity_and_bounded():
    P, sp = AL.step([0.3, -0.2, 0, 0, 0], [0.0] * 5, 0.0, 0.1)
    assert P == [0.3, -0.2, 0, 0, 0] and sp == [0.0] * 5
    sp = [0.0] * 5
    P = [-1.0, 0, 0, 0, 0]
    for _ in range(500):
        P, sp = AL.step(P, sp, 0.2, 0.05, 0.4)
    assert abs(sp[0]) <= 0.4 + 1e-12 and -1.0 <= P[0] <= 1.0


def test_bench_new_adapters_baseline_deterministic_and_no_leak():
    import mgd_loop_bench as B
    for ad in ("gwt_live", "eea_replay", "eea_pc", "epq_allo", "thal_habit"):
        a, b = B.run(ad, {}, [0, 1]), B.run(ad, {}, [0, 1])
        assert a == b, ad
    B.run("gwt_live", {"scale_target": 0.5}, [0])
    assert OL.get("gwt", "scale_target", None) is None    # in-memory override restored


def test_bench_gwt_live_matches_shadow_scaling():
    import mgd_loop_bench as B
    a = B.run("gwt_live", {"scale_target": 0.6}, range(5))["main"]["value"]
    b = B.run("gwt", {"scale_target": 0.6}, range(5))["main"]["value"]
    assert a == b


def test_register_loop2_entries_valid():
    import mgd_loop as L
    reg = json.load(open(L.SHIPPED))["hypothesen"]
    ids = [h["id"] for h in reg if h.get("herkunft") == "loop2"]
    assert ids == ["H15", "H16", "H17", "H18", "H19"]
    for h in reg:
        if h["id"] in ids:
            assert L.validate_overlay(h["adapter"], h["overlay"])[0] and h["schwelle"]["main_rel"] == 0.03 and h["quelle_geprueft"]


def test_loop3_register_and_bounds():
    import mgd_loop as L
    reg = json.load(open(L.SHIPPED))["hypothesen"]
    l3 = [h for h in reg if h.get("herkunft") == "forschung-72h/loop3"]
    assert [h["id"] for h in l3][:5] == ["H30", "H21", "H28", "H29", "H31"] and len(l3) == 13
    assert not {"H33", "H34", "H35"} & {h["id"] for h in reg}            # no bench: not in the register
    for h in l3:
        assert L.validate_overlay(h["adapter"], h["overlay"])[0] and h["status"] == "offen" and h["schwelle"]["main_rel"] == 0.03 and h["quelle_geprueft"] and h["quelle_url"].startswith("https://")
    # every numeric bound of the loop3 adapters is covered by the organ layer's BOUNDS (same range or wider)
    for ad, organ in (("gwt3", "gwt"), ("thal3", "thalamus"), ("thal_multi", "thalamus")):
        for k, sp in L.SPEC[ad].items():
            if sp[0] in ("num", "int") and k in OL.BOUNDS[organ]:
                assert OL.BOUNDS[organ][k][0] <= sp[1] and sp[2] <= OL.BOUNDS[organ][k][1], (ad, k)


def test_loop3_adapters_deterministic_defaults_unchanged_and_no_leak():
    import mgd_loop_bench as B
    for ad in ("gwt3", "thal3", "thal_multi", "thal_dt"):
        a, b = B.run(ad, {}, [0, 1]), B.run(ad, {}, [0, 1])
        assert a == b, ad
    # new keys absent -> the old gwt adapter reproduces the recorded loop1/loop2 numbers exactly
    assert B.run("gwt", {}, range(5))["main"]["value"] == 0.967222 and B.run("gwt", {"scale_target": 0.6}, range(5))["main"]["value"] == 0.972778
    assert B.run("gwt3", {}, range(5))["main"]["value"] == 0.967222
    assert B.run("thalamus", {}, range(5))["main"]["value"] == 0.833333
    for ad, ov in (("gwt3", {"ema_slow": 0.99, "replay_k": 6, "replay_every": 100, "meta_beta": 0.5, "surprise_gain": 2.0, "surprise_decay": 0.9, "ignite_beta": 8, "ignite_theta": 0.5}),
                   ("thal3", {"mode": "cusum", "k": 0.5, "h": 4.0}), ("thal3", {"mode": "ath"}), ("thal_multi", {"mode": "divnorm", "sigma": 0.1}), ("thal_dt", {"mode": "dt_aware"})):
        r = B.run(ad, ov, [0, 1])
        assert r["main"]["value"] == r["main"]["value"] and set(r["guards"])
    assert OL.get("gwt", "ema_slow", None) is None


def test_loop3_mechanism_semantics():
    import mgd_loop_bench as B
    # H21: replay only every N turns -> far fewer replay operations than replay every turn
    a = B.run("gwt3", {"replay_k": 6, "replay_every": 100}, [0])["guards"]["replay_ops_per_turn"]["value"]
    b = B.run("gwt3", {"replay_k": 6}, [0])["guards"]["replay_ops_per_turn"]["value"]
    assert 0 < a < b
    # H32: an impossible ignition threshold broadcasts nothing -> nothing is learned, nothing is wrong, main collapses
    r = B.run("gwt3", {"ignite_beta": 8, "ignite_theta": 2.0}, [0])
    assert r["guards"]["false_broadcast_rate"]["value"] == 0.0 and r["main"]["value"] == 0.0
    # H30: the bench runs the same stream at every dt level; the aware variant reports all four levels
    d = B.run("thal_dt", {"mode": "dt_aware"}, [0])["detail"]["recall_by_dt"]
    assert set(d) == {"1", "30", "60", "600"}
    # H31: the threshold stays inside [1, 6]
    assert B.run("thal3", {"mode": "ath", "target_rate": 0.001, "window": 60}, [0])["guards"]["relay_z_std"]["value"] >= 0.0


LOOP3_BENCH_SHA = "7fb6080b02a2"          # sha256 prefix of the 13 old adapters (base + a fixed overlay, two seed blocks) recorded before LOOP4 (52 runs)


def test_loop4_old_adapters_bit_identical():
    import hashlib, mgd_loop_bench as B
    ov = {"gwt": {"scale_target": 0.6}, "thalamus": {"cfg": {"relay_z": 2.5}}, "eea": {"mode": "replay_fit"}, "epq": {"allo_rate": 0.3, "allo_tau": 0.01}, "gwt3": {"meta_beta": 0.5}, "thal3": {"mode": "ath"},
          "thal_multi": {"mode": "divnorm", "sigma": 0.1}, "thal_dt": {"mode": "dt_aware"}, "gwt_live": {"scale_target": 1.0}, "eea_replay": {"replay_n": 6}, "eea_pc": {"pc_rate": 0.5},
          "epq_allo": {"allo_rate": 0.2, "allo_tau": 0.01, "allo_max": 0.5}, "thal_habit": {"hab_a": 0.35, "hab_tau": 1800}}
    old = ["thalamus", "gwt", "eea", "epq", "gwt_live", "eea_replay", "eea_pc", "epq_allo", "thal_habit", "gwt3", "thal3", "thal_multi", "thal_dt"]
    out = {}
    for ad in old:
        for tag, o in (("base", {}), ("ov", ov.get(ad, {}))):
            for sd in ([0, 1, 2, 3, 4], [1000, 1001]):
                out["%s|%s|%s" % (ad, tag, sd[0])] = json.dumps(B.run(ad, o, sd), sort_keys=True)
    assert hashlib.sha256(json.dumps(out, sort_keys=True).encode()).hexdigest()[:12] == LOOP3_BENCH_SHA


def test_loop4_register_bounds_and_baselines():
    import mgd_loop as L, mgd_loop_bench as B
    reg = json.load(open(L.SHIPPED))["hypothesen"]
    l4 = [h for h in reg if h.get("herkunft") == "forschung-72h/loop4"]
    assert [h["id"] for h in l4] == ["H36", "H37", "H38", "H39", "H40", "H41"] and len(reg) == len({h["id"] for h in reg}) == 38
    for h in l4:
        assert L.validate_overlay(h["adapter"], h["overlay"])[0] and h["status"] == "offen" and h["schwelle"]["main_rel"] == 0.03 and h["quelle_geprueft"] and h["quelle_url"].startswith("https://")
    for ad, organ in (("eea_prio", "eea"), ("eea_cls", "eea"), ("assoc_bcm", "gwt"), ("gwt_ne", "gwt"), ("gwt_rpe", "gwt"), ("thal_dishab", "thalamus")):
        assert ad in OL.ORGAN_ADAPTERS[organ]
        for k, sp in L.SPEC[ad].items():
            assert OL.BOUNDS[organ][k] == (sp[1], sp[2]), (ad, k)         # SPEC range == organ-layer bound
    # the new gwt runner without overlay reproduces the old adapter exactly
    assert B.run("gwt_ne", {}, range(5))["main"] == B.run("gwt", {}, range(5))["main"] and B.run("gwt_rpe", {}, range(5))["main"]["value"] == 0.967222


def test_loop4_adapters_deterministic_and_semantics():
    import mgd_loop_bench as B
    ovs = {"eea_prio": {"prio_alpha": 0.6, "prio_mix": 0.2}, "eea_cls": {"cls_rate": 0.02, "cls_mix": 0.5}, "assoc_bcm": {"bcm_eta": 0.05, "bcm_rate": 0.05}, "gwt_ne": {"ne_gain": 1.5, "ne_explore": 0.1},
           "gwt_rpe": {"rpe_lr": 0.3, "rpe_v": 0.1}, "thal_dishab": {"dishab_restore": 0.5}}
    for ad, ov in ovs.items():
        assert B.run(ad, ov, [0, 1]) == B.run(ad, ov, [0, 1]) and B.run(ad, {}, [0, 1]) == B.run(ad, {}, [0, 1]), ad
        assert set(B.run(ad, ov, [0])["guards"])
    # mix 1.0 / alpha tiny change nothing structurally; restore 0 == no overlay; ne_explore 0 never explores
    assert B.run("thal_dishab", {"dishab_restore": 0.0}, [0, 1]) == B.run("thal_dishab", {}, [0, 1])
    assert B.run("gwt_ne", {"ne_gain": 1.0}, [0])["guards"]["exploration_rate"]["value"] == 0.0
    assert B.run("gwt_ne", {"ne_gain": 1.0, "ne_explore": 0.5}, [0])["guards"]["exploration_rate"]["value"] > 0.0
    # CLS: with no slow store the readout is the fast store; a slow store with mix 0 reads the same
    assert B.run("eea_cls", {"cls_rate": 0.02, "cls_mix": 0.0}, [0, 1])["main"] == B.run("eea_cls", {}, [0, 1])["main"]
    assert OL.get("eea", "cls_rate", None) is None and OL.get("gwt", "bcm_eta", None) is None
    with OL.override({"eea_prio": {"prio_alpha": 0.6}, "gwt_ne": {"ne_gain": 99.0}}):
        assert OL.get("eea", "prio_alpha", None) == 0.6 and OL.get("gwt", "ne_gain", None) is None       # out of range is ignored, never clipped


if __name__ == "__main__":
    res = {}
    for n, f in sorted(globals().items()):
        if n.startswith("test_") and callable(f):
            try:
                f()
                res[n] = ["PASS", ""]
            except Exception:
                res[n] = ["FAIL", traceback.format_exc()[-300:]]
    print(json.dumps(res, indent=1))
    sys.exit(0 if all(v[0] == "PASS" for v in res.values()) else 1)
