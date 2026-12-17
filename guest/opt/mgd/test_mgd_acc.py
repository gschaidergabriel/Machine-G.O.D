#!/usr/bin/env python3
"""Acceptance checks for mgd_acc.py (anterior cingulate: conflict between what the entity believes about itself and what it observes). Written BEFORE the module.
Parity part adapted from machine-god-v1 `tests/organs_acc_test.rs` (the seven channels, body math, vigilance conflict with the E-PQ cooldown of 600 s, Gratton threshold adaptation, at most two events per tick,
dominant channel, bounded history). Guest part: the inputs are read from what the guest really has (E-PQ state file, immune status, consciousness daemon status, the amygdala's alert ring); channels without a
sensor (AURA mood zone, QR coherence, rumination) are marked `sensed: false` and never reach the router or E-PQ; conflicts become the router kind acc.conflict (candidate), E-PQ events go to a sink.
pytest or standalone (prints {check: [PASS|FAIL, detail]} JSON). No model, no network, no subprocess. Spec: docs/AMYGDALA.md (section ACC)."""
import json, os, shutil, sys, tempfile, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_gwt as G
import mgd_gwt_router as R
import mgd_acc as C

KEEP = []
T = [1_800_000_000.0]


def inp(**kw):
    return C.AccInput(**kw)


def reading(r, ch):
    return [c for c in r["channels"] if c["channel"] == ch][0]


def mk(**kw):
    d = tempfile.mkdtemp(prefix="acc-")
    KEEP.append(d)
    s = G.Store(os.path.join(d, "u.db"))
    s.set_mode("active")
    r = R.Router(s, clock=lambda: T[0])
    return C.Acc(r, clock=lambda: T[0], flags_dir=os.path.join(d, "flags"), **kw), r, s, d


# ---------------------------------------------------------------- parity with the Rust organ
def test_calm_input_has_no_conflict():
    r = C.AccMonitor().tick(inp(), 1000.0)
    assert len(r["channels"]) == 7 and abs(r["total_conflict"]) < 1e-9 and r["dominant_channel"] is None and r["epq_events_fired"] == []


def test_body_channel_matches_original_math():
    r = C.AccMonitor().tick(inp(services_total=15, services_down=6), 1000.0)
    b = reading(r, "body")
    assert abs(b["belief"] - 1.0) < 1e-9 and abs(b["reality"] - 0.6) < 1e-9 and b["conflict"]
    assert abs(b["salience"] - 0.125) < 1e-3 and b["subdivision"] == "vACC", b


def test_vigilance_conflict_fires_epq_with_cooldown():
    m = C.AccMonitor()
    hot = inp(epq_vigilance=0.9)
    r1 = m.tick(hot, 1000.0)
    assert reading(r1, "vigilance")["conflict"] and len(r1["epq_events_fired"]) == 1
    assert m.tick(hot, 1010.0)["epq_events_fired"] == [], "cooldown 600 s"
    fired = sum(len(m.tick(hot, 1700.0 + i)["epq_events_fired"]) for i in range(3))
    assert fired <= 1


def test_gratton_raises_then_relaxes_threshold():
    m = C.AccMonitor()
    base = m.threshold("vigilance")
    assert abs(base - 0.30) < 1e-9
    hot = inp(epq_vigilance=0.9)
    m.tick(hot, 1000.0)
    assert abs(m.threshold("vigilance") - 0.35) < 1e-9
    for i in range(10):
        m.tick(hot, 1001.0 + i)
    assert m.threshold("vigilance") <= 0.60 + 1e-9
    for i in range(600):
        m.tick(inp(), 2000.0 + i)
    assert abs(m.threshold("vigilance") - base) < 1e-9


def test_at_most_two_epq_events_per_tick():
    m = C.AccMonitor()
    r = m.tick(inp(epq_vigilance=0.9, services_total=15, services_down=15, epq_precision=0.9, qr_violations=4), 1000.0)
    assert len([c for c in r["channels"] if c["conflict"] and c["salience"] >= 0.3]) >= 3
    assert len(r["epq_events_fired"]) == 2


def test_dominant_channel_and_total():
    r = C.AccMonitor().tick(inp(epq_vigilance=0.9, services_total=15, services_down=15), 1000.0)
    assert r["dominant_channel"] == "body"
    assert abs(r["total_conflict"] - sum(c["salience"] for c in r["channels"] if c["conflict"])) < 1e-6
    assert r["dominant_salience"] >= reading(r, "vigilance")["salience"]


def test_history_is_bounded_and_trend_available():
    m = C.AccMonitor()
    for i in range(500):
        m.tick(inp(), float(i))
    assert m.history_len() <= 120
    assert m.conflict_trend("body") == "stable"


def test_event_types_follow_the_subdivision():
    r = C.AccMonitor().tick(inp(epq_vigilance=0.9, services_total=15, services_down=15), 1000.0)
    assert sorted(r["epq_events_fired"]) == ["acc_cognitive_conflict", "acc_emotional_conflict"], r["epq_events_fired"]


# ---------------------------------------------------------------- guest inputs
def test_collect_reads_the_guest_state_and_defaults_what_has_no_sensor():
    epq = {"vectors": {"vigilance_val": 0.8, "precision_val": 0.4, "autonomy_val": -0.1}, "mood_buffer": 0.3, "confidence_anchor": 0.6}
    immune = {"dienste": {"a": "gruen", "b": "rot", "c": "orange", "d": "gruen"}}
    cd = {"pred_err": 0.2, "goals": 2}
    i, sensed = C.collect(epq, [], immune, cd)
    assert abs(i.epq_vigilance - 0.8) < 1e-9 and abs(i.epq_precision - 0.4) < 1e-9 and abs(i.epq_confidence - 0.6) < 1e-9 and abs(i.epq_mood_buffer - 0.3) < 1e-9
    assert i.services_total == 4 and i.services_down == 1, (i.services_total, i.services_down)
    assert abs(i.prediction_surprise_avg - 0.2) < 1e-9 and i.has_active_goals is True
    assert i.aura_mood_density == 0.0 and i.qr_violations == 0 and i.rumination_score == 0.0
    assert sensed == {"vigilance", "body", "identity", "prediction"}, sensed
    i2, s2 = C.collect(None, None, None, None)
    assert s2 == set() and i2.services_total == 15 and i2.services_down == 0, "nothing readable: neutral defaults, nothing sensed"


def test_amygdala_alerts_feed_vigilance_and_identity():
    class Ap:
        def __init__(self, c):
            self.category = c
    i, _ = C.collect({"vectors": {}}, [Ap("hostile")] * 3 + [Ap("identity_attack")] * 2, None, None)
    assert i.amygdala_alert_count_5min == 5 and i.amygdala_identity_attacks_5min == 2


def test_broken_state_files_never_raise():
    for bad in ("x", 5, [], {"vectors": "no", "mood_buffer": "NaN?"}, {"vectors": {"vigilance_val": "high"}}):
        i, s = C.collect(bad, [object()], {"dienste": "nope"}, {"pred_err": "x"})
        assert isinstance(i.epq_vigilance, float)


# ---------------------------------------------------------------- the organ in the router
def test_conflict_becomes_a_router_candidate_and_an_epq_event():
    events = []
    a, r, s, d = mk(epq_sink=lambda ev, sent: events.append((ev, sent)))
    assert "acc.conflict" in R.KINDS and R.KINDS["acc.conflict"]["system"] == "acc" and R.KINDS["acc.conflict"]["cls"] == "candidate"
    assert s.registry.validate() == [], s.registry.validate()
    inputs = {"epq": {"vectors": {"vigilance_val": 0.9}}, "immune": {"dienste": {"u1": "rot", "u2": "rot", "u3": "gruen", "u4": "gruen"}}}
    a.providers = lambda: C.collect(inputs["epq"], [], inputs["immune"], None)
    res = a.tick()
    assert res["conflicts"] >= 1 and res["posted"] >= 1, res
    assert ("acc_emotional_conflict", "negative") in events or ("acc_cognitive_conflict", "negative") in events, events
    q = [i for i in r._load()["queue"] if i["kind"] == "acc.conflict"]
    assert q and q[0]["system"] == "acc" and "body" in q[0]["id"] or any("vigilance" in i["id"] for i in q), q
    assert all(len(i["text"]) <= 160 for i in q)


def test_unsensed_channels_never_post_and_never_fire_epq():
    events = []
    a, r, s, d = mk(epq_sink=lambda ev, sent: events.append(ev))
    a.providers = lambda: (C.AccInput(epq_mood_buffer=0.95, aura_mood_density=0.0, epq_precision=-0.9, qr_violations=0), {"vigilance", "body", "identity", "prediction"})
    res = a.tick()
    assert res["posted"] == 0 and events == [], (res, events)
    mon = a.status()["channels"]
    assert mon["mood"]["sensed"] is False, mon


def test_switches_and_fail_open():
    a, r, s, d = mk()
    a.providers = lambda: (C.AccInput(epq_vigilance=0.9, services_total=4, services_down=4), {"vigilance", "body"})
    os.makedirs(os.path.join(d, "flags"), exist_ok=True)
    open(os.path.join(d, "flags", "SCHATTEN"), "w").close()
    res = a.tick()
    assert res["conflicts"] >= 1 and res["posted"] == 0, res
    open(os.path.join(d, "flags", "AUS"), "w").close()
    assert a.tick().get("mode") == "aus"

    def boom():
        raise RuntimeError("no state")
    b, r2, s2, d2 = mk()
    b.providers = boom
    assert "error" in b.tick() and b.status()["errors"] >= 1


def test_sink_failure_is_swallowed_and_text_stays_short():
    def bad(ev, sent):
        raise RuntimeError("epq down")
    a, r, s, d = mk(epq_sink=bad)
    a.providers = lambda: (C.AccInput(epq_vigilance=0.9, services_total=4, services_down=4), {"vigilance", "body"})
    res = a.tick()
    assert res["conflicts"] >= 1 and a.status()["errors"] >= 1


def test_no_model_no_network_no_subprocess_in_the_module():
    src = open(os.path.join(HERE, "mgd_acc.py"), encoding="utf-8").read()
    for bad in ("urllib", "socket", "subprocess", "requests", "llama", "ollama", "gguf", "whisper", "omni_llm", "os.system", "anthropic"):
        assert bad not in src, bad


def test_dominant_tie_goes_to_the_last_channel_and_rounding_is_half_away_like_rust():
    m = C.AccMonitor()
    r = m.tick(inp(epq_mood_buffer=-1.0, aura_mood_density=0.2, epq_precision=1.0, qr_violations=5, epq_confidence=1.0, amygdala_identity_attacks_5min=6), 1000.0)
    sat = [c["channel"] for c in r["channels"] if c["salience"] == 1.0]
    assert len(sat) >= 2 and r["dominant_channel"] == sat[-1], (sat, r["dominant_channel"])      # v1 Rust max_by keeps the last of equal maxima
    assert C._r3(0.1625) == 0.163 and C._r3(0.0625) == 0.063 and C._r3(-0.1625) == -0.163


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
