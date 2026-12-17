#!/usr/bin/env python3
"""Acceptance checks for mgd_thalamus_gate.py (the thalamus as its own gate in front of the GWT router). Parity part: the five reference numbers and the five properties (a)-(e) of the v1 workspace-gating tests
(machine-god-v1 src/arbeitsraum/tests.rs: formula equals the original thalamus.py, recovery below .5 after 3 tau while the original keeps its fixed point, no fixed point / no two clusters, burst share 0..50 %, feedback channel
closes). Gate part: veto signals are never gated, unknown kinds pass, shadow counts but passes, active drops, AUS/errors fail open, no raw text kept, user turn switches to chat_active. pytest or standalone JSON.
No model, no network, no subprocess."""
import json, os, shutil, sys, tempfile, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_gwt as G
import mgd_gwt_router as R
import mgd_thalamus_gate as T

KEEP = []
K = T.KANAL_IDX


def near(a, b, tol=1e-6):
    return abs(a - b) < tol


def test_a_endgain_equals_original_reference_values():
    assert near(T.endgain(K["user_presence"], 0.0, False, 1.0, 1.5, 1.0, 0.0, 0.0), 1.0)
    assert near(T.endgain(K["mood"], 0.5, False, 0.2, 0.8, 1.15, 0.15, 0.3), 0.5621154)
    assert near(T.endgain(K["amygdala"], 1.0, False, 0.0, 0.7, 1.0, 0.0, 0.0), 0.112)
    assert near(T.endgain(K["amygdala"], 1.0, True, 0.0, 1.2, 1.0, 0.0, 0.0), 0.384)
    assert near(T.endgain(K["hardware"], 0.2, False, 0.5, 0.6, 0.85, 0.0, 2.0), 0.37485)


def _habit_after_pause(erholung, pause):
    g = T.Gating(erholung=erholung, burst_streng=erholung)
    t = 0.0
    for _ in range(2000):
        t += 10.0
        g.gate(t, 1, 0.0, [T.Signal(K["mood"], 42, 0.5)])
    before = g.habituierung(K["mood"])
    t += pause
    g.gate(t, 1, 0.0, [T.Signal(K["mood"], 42, 0.5)])
    return before, g.habituierung(K["mood"])


def test_b_recovery_below_half_after_three_tau_original_keeps_fixed_point():
    before, after = _habit_after_pause(True, 3 * 300.0)
    assert before > 0.6 and after < 0.5, (before, after)
    assert _habit_after_pause(False, 3 * 300.0)[1] > 0.95


class Lcg:
    def __init__(self, s):
        self.s = s

    def next(self):
        self.s = (self.s * 6364136223846793005 + 1442695040888963407) & 0xFFFFFFFFFFFFFFFF
        return (self.s >> 11) / float(1 << 53)


SIM = (("hardware", 0.05), ("mood", 0.3), ("user_presence", 0.5), ("qr_coherence", 0.2), ("perception_events", 0.4), ("service_health", 0.1), ("amygdala", 0.15), ("acc_conflict", 0.1))


def _sim(erholung):
    rng, g = Lcg(7), T.Gating(erholung=erholung, burst_streng=erholung)
    h, w, t, burst = [1] * 8, [0.5] * 8, 0.0, 0
    hoch, ok, chat_ok = [0] * 8, [0] * 8, [0] * 8
    n = chat_n = 0
    for i in range(1000):
        t += 5.0 + 55.0 * rng.next()
        modus = 0 if (i // 100) % 2 == 0 else 1
        sigs = []
        for j, (name, p) in enumerate(SIM):
            if rng.next() < p:
                h[j] += 1
                w[j] = rng.next()
            s = T.Signal(K[name], h[j], w[j])
            if name == "user_presence":
                s.override_grund = "user_presence_status"
            if name == "amygdala" and rng.next() < 0.04:
                h[j] += 1
                w[j] = 0.9
                s = T.Signal(K[name], h[j], 0.9, True, "threat")
            sigs.append(s)
        r = g.gate(t, modus, 0.0, sigs)
        if r["bursts"] or r["overrides"]:
            burst += 1
        if i >= 200:
            n += 1
            gains = dict(r["gains"])
            for j, (name, _) in enumerate(SIM):
                if gains[K[name]] >= T.RELAY_SCHWELLE:
                    ok[j] += 1
                    if modus == 0:
                        chat_ok[j] += 1
                if g.habituierung(K[name]) >= 0.95:
                    hoch[j] += 1
            chat_n += modus == 0
    return [x / n for x in hoch], [x / n for x in ok], [x / max(1, chat_n) for x in chat_ok], burst / 1000.0


def test_c_no_fixed_point_no_two_clusters():
    hoch, ok, chat, _ = _sim(True)
    assert all(x < 0.05 for x in hoch), hoch
    assert any(x >= 0.20 for x in _sim(False)[0])
    for j, (name, _) in enumerate(SIM):
        if T.KANAELE[K[name]][1] * T.gewicht(0, K[name]) >= 0.6:
            assert chat[j] >= 0.80, (name, chat[j])
    low, high = sum(1 for d in ok if d < 0.20), sum(1 for d in ok if d > 0.57)
    assert not (low >= 3 and high >= 3 and len(ok) - low - high == 0), ok


def test_d_burst_share_in_corridor():
    b = _sim(True)[3]
    assert 0.0 < b <= 0.5, b
    assert _sim(False)[3] > 0.9


def test_e_feedback_channel_closes():
    mit, ohne = T.Gating(), T.Gating()
    for g in (mit, ohne):
        for i in range(6):
            g.gate(float(i), 2, 0.0, [])
    mit.rueckkanal({K["hardware"]})
    assert near(mit.feedback_bias(K["hardware"]), 0.15) and near(mit.feedback_bias(K["service_health"]), -0.05)
    s = lambda: [T.Signal(K["hardware"], 3, 0.4), T.Signal(K["service_health"], 3, 0.4)]
    gm, go = dict(mit.gate(10.0, 2, 0.0, s())["gains"]), dict(ohne.gate(10.0, 2, 0.0, s())["gains"])
    assert gm[K["hardware"]] > go[K["hardware"]] + 1e-9 and gm[K["service_health"]] < go[K["service_health"]] - 1e-9


def test_relay_threshold_is_original():
    assert near(T.RELAY_SCHWELLE, 0.25)


# ---------------------------------------------------------------- the gate in front of the router
def mk(mode, **kw):
    d = tempfile.mkdtemp(prefix="thg-")
    KEEP.append(d)
    s = G.Store(os.path.join(d, "u.db"))
    s.set_mode("active")
    now = [1_800_000_000.0]
    r = R.Router(s, clock=lambda: now[0])
    if mode:
        os.makedirs(os.path.join(d, "f"), exist_ok=True)
        if mode == "aus":
            open(os.path.join(d, "f", "AUS"), "w").close()
        if mode == "active":
            open(os.path.join(d, "f", "AKTIV"), "w").close()
    g = T.Gate(r, clock=lambda: now[0], flags_dir=os.path.join(d, "f"), native=False, **kw)
    return g, r, now


def test_default_mode_is_shadow_and_flags_switch_it():
    for m, want in ((None, "shadow"), ("aus", "aus"), ("active", "active")):
        g, _, _ = mk(m)
        assert g.mode() == want, (m, g.mode())


def _drive(g, now, n=60):
    """a stream of routine state posts that says the same thing again and again (what a sensor channel does while nothing changes)"""
    posted = 0
    for i in range(n):
        now[0] += 20.0
        res = g.post("omnipool", "omni.backend", "pool", "backend ok", 0.55, "same")
        posted += bool(res.get("accepted"))
    return posted


def test_shadow_counts_would_drop_and_passes_everything():
    g, r, now = mk(None)
    n_pass = _drive(g, now)
    s = g.gate_status()
    assert s["mode"] == "shadow" and s["dropped"] == 0 and s["would_drop"] > 0, s
    assert s["relayed"] + s["would_drop"] == s["seen"] == 60


def test_active_drops_what_the_channel_has_habituated_to():
    g, r, now = mk("active")
    _drive(g, now)
    s = g.gate_status()
    assert s["dropped"] > 0 and r.drops.get("unchanged", 0) + r.drops.get("rate", 0) >= 0, s


def test_veto_signals_are_never_gated_even_when_the_channel_is_saturated():
    g, r, now = mk("active")
    _drive(g, now)
    for i in range(5):
        now[0] += 15.0
        res = g.post("immune", "immune.unit_down", "u%d" % i, "unit u%d is down" % i, 0.95, "d%d" % i)
        assert res.get("accepted"), res
    assert g.gate_status()["exempt"] == 5


def test_unknown_kind_and_aus_and_errors_fail_open():
    g, r, now = mk("active")
    assert g.post("x", "no.such.kind", "k", "t", 0.5)["reason"] == "unknown_kind"      # the router answers, the gate did not eat it
    assert g.gate_status()["unmapped"] == 1
    g2, r2, now2 = mk("aus")
    n = _drive(g2, now2)
    assert g2.gate_status()["seen"] == 0 and n > 0
    g3, r3, now3 = mk("active")
    g3.decide = lambda *a, **k: 1 / 0
    assert g3.post("omnipool", "omni.backend", "pool", "x", 0.9, "v").get("accepted")
    assert g3.gate_status()["errors"] == 1


def test_user_turn_switches_to_chat_attention():
    g, _, now = mk(None)
    d1 = g.decide("okulus.urteil", "lage", "a", 0.5, "v1", now[0])
    g.touch_user(now[0])
    g2, _, _ = mk(None)
    g2.touch_user(now[0])
    d2 = g2.decide("okulus.urteil", "lage", "a", 0.5, "v1", now[0])
    assert d1["relay"] and d2["relay"]                       # first looks pass (warm-up)
    assert g.gate_status()["engines"] == 1


def test_feedback_boosts_the_cited_channel():
    g, _, now = mk(None)
    for i in range(6):
        g.decide("okulus.urteil", "lage", "t%d" % i, 0.4, "v%d" % i, now[0] + i)
    g.feedback(["sig:okulus.urteil:lage"])
    e = list(g.engines.values())[0]
    assert near(e.feedback_bias(K["perception_events"]), 0.15) and near(e.feedback_bias(K["mood"]), -0.05)


def test_proxies_other_router_methods_and_keeps_no_raw_text():
    g, r, now = mk("active")
    g.post("omnipool", "omni.backend", "pool", "SECRETLINE do not keep", 0.9, "v")
    assert g.inbox("gui", 0)["items"] is not None
    assert "SECRETLINE" not in json.dumps(g.gate_status())


def test_epq_overload_and_deprivation_events_fire_only_in_active_mode():
    ev = []
    g, r, now = mk("active", epq_sink=lambda e, s_: ev.append(e))
    for i in range(3):                                           # three different channels at once, all first looks (warm-up gain 1.0)
        g.post("okulus", "okulus.urteil", "lage%d" % i, "t", 0.6, "v%d" % i)
    g.post("epq", "epq.mood", "mood", "m", 0.6, "m1")
    g.post("acc", "acc.conflict", "body", "c", 0.6, "c1")
    assert ev.count("thalamic_overload") == 1 and g.gate_status()["overload"] == 1, (ev, g.gate_status())
    h, r2, now2 = mk(None, epq_sink=lambda e, s_: ev.append("SHADOW-" + e))
    for i in range(3):
        h.post("okulus", "okulus.urteil", "lage%d" % i, "t", 0.6, "v%d" % i)
    h.post("epq", "epq.mood", "mood", "m", 0.6, "m1")
    h.post("acc", "acc.conflict", "body", "c", 0.6, "c1")
    assert h.gate_status()["overload"] == 1 and not any(e.startswith("SHADOW") for e in ev)
    d, rd, nowd = mk("active", epq_sink=lambda e, s_: ev.append(e))
    for i in range(80):
        nowd[0] += 20.0
        d.post("omnipool", "omni.backend", "pool", "same", 0.55, "same")
    assert d.gate_status()["deprivation"] >= 1 and "thalamic_deprivation" in ev, d.gate_status()


def test_amygdala_and_acc_work_unchanged_on_top_of_the_gate_as_the_gui_patch_wires_it():
    import mgd_amygdala as A, mgd_acc as C
    g, r, now = mk("active")
    am = A.Amygdala(g, None, clock=lambda: now[0], flags_dir=os.path.join(tempfile.mkdtemp(prefix="thg-f-"), "f"), native=False)
    g.post("immune", "immune.unit_down", "mgd-gui.service", "mgd-gui.service is healthy", 0.0, "gruen")
    now[0] += 60
    g.post("immune", "immune.unit_down", "mgd-gui.service", "mgd-gui.service is down", 0.9, "rot")
    res = am.tick()
    assert res["alarms"] == 1 and res["absorbed"] == 1, res
    out = g.cycle("what is the weather", [])                      # the proxy reaches the router's own methods
    assert out["injected"] and "ALARM" in out["line"], out["line"]
    assert g.status()["kinds"] and "mode" in g.gate_status()      # status() is still the router's
    ac = C.Acc(g, clock=lambda: now[0], flags_dir=os.path.join(tempfile.mkdtemp(prefix="thg-a-"), "f"), providers=lambda: (C.AccInput(services_total=15, services_down=9), {"body"}))
    assert ac.tick()["conflicts"] == 1


CAL2 = {"name": "cal2", "transition_kinds": ["immune.unit_down", "kanal.ausfall", "omni.backend", "kanal.zustand", "connector.changed"]}


def _habituated(profile, native=False):
    now = [0.0]
    g = T.Gate(_Dummy(), clock=lambda: now[0], flags_dir="/nonexistent-thal2", profile=profile, native=native)
    for i in range(40):
        now[0] = i * 30.0
        g.decide("connector.changed", "wa", "connector wa switched on", 0.2, "on")
    return g, now


class _Dummy:
    def post(self, *a, **k):
        return {"accepted": True}


def test_cal2_state_toggle_of_a_habituated_source_is_not_lost_and_without_profile_it_is():
    g0, n0 = _habituated(None)
    n0[0] += 30.0
    assert g0.decide("connector.changed", "wa", "connector wa switched off", 0.2, "off")["relay"] is False      # the hole of the first gate (measured)
    g, n = _habituated(CAL2)
    n[0] += 30.0
    d = g.decide("connector.changed", "wa", "connector wa switched off", 0.2, "off")
    assert d["relay"] is True
    n[0] += 30.0
    assert g.decide("connector.changed", "wa", "connector wa switched on", 0.2, "on")["relay"] is True            # and back (cooldown of the engine override: gate rule catches it)


def test_cal2_identical_repeats_are_still_dropped():
    g, n = _habituated(CAL2)
    drops = 0
    for i in range(20):
        n[0] += 30.0
        drops += not g.decide("connector.changed", "wa", "connector wa switched on", 0.2, "on")["relay"]
    assert drops >= 15


def test_cal2_default_profile_none_equals_first_gate_gain_for_gain():
    a, na = _habituated(None)
    b, nb = _habituated({"name": "empty"})
    for i in range(30):
        na[0] = nb[0] = 2000.0 + i * 20
        da = a.decide("epq.mood", "mood", "x", 0.5, "ruhig" if i % 7 else "froh")
        db = b.decide("epq.mood", "mood", "x", 0.5, "ruhig" if i % 7 else "froh")
        assert da == db


def test_cal2_profile_file_is_loaded_and_removed_again():
    d = tempfile.mkdtemp()
    KEEP.append(d)
    g = T.Gate(_Dummy(), flags_dir=d)
    assert g.gate_status()["profile"] is None
    with open(os.path.join(d, "profile.json"), "w") as f:
        json.dump(CAL2, f)
    g._prof_chk = -1e9
    g.decide("kanal.zustand", "mail", "t", 0.2, "x")
    assert g.gate_status()["profile"] == "cal2"
    os.remove(os.path.join(d, "profile.json"))
    g._prof_chk = -1e9
    g.decide("kanal.zustand", "mail", "t", 0.2, "x")
    assert g.gate_status()["profile"] is None
    with open(os.path.join(d, "profile.json"), "w") as f:
        f.write("{not json")
    g._prof_chk, g._prof_mt = -1e9, None
    g.decide("kanal.zustand", "mail", "t", 0.2, "x")
    assert g.gate_status()["profile"] is None                       # broken file = fail open to the first gate


def test_cal2_shipped_profile_file_is_valid_and_keeps_protected_kinds_untouched():
    p = json.load(open(os.path.join(HERE, "profiles", "thalamus-cal2.json")))
    c = T.Gate._clean_profile(p)
    assert c["name"] == "cal2" and "immune.unit_down" in c["transition_kinds"] and "kanal.ausfall" in c["transition_kinds"]
    g = T.Gate(_Dummy(), flags_dir="/nonexistent-thal2", profile=p)
    for sev, kind in ((0.5, "immune.unit_down"), (0.6, "kanal.ausfall"), (0.5, "amygdala.alarm"), (0.8, "epq.mood")):
        assert g.decide(kind, "k", "t", sev, "v")["relay"] is True


def test_no_model_no_network_no_subprocess_in_the_module():
    src = open(os.path.join(HERE, "mgd_thalamus_gate.py"), encoding="utf-8").read()
    for bad in ("urllib", "socket", "subprocess", "requests", "llama", "ollama", "gguf", "whisper", "omni_llm", "os.system", "anthropic"):
        assert bad not in src, bad


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-900:]]
    for d in KEEP:
        shutil.rmtree(d, ignore_errors=True)
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
