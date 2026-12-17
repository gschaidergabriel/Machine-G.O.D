#!/usr/bin/env python3
"""Acceptance checks for mgd_gwt_router.py: every guest system posts typed signals into the GWT; the router decides WHO gets WHAT, HOW, WHEN and WHY.
Written BEFORE the module. pytest or standalone (prints {check: [PASS|FAIL, detail]} JSON, used by /api/gwt/selftest)."""
import json, os, sys, tempfile, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_gwt as G
import mgd_gwt_router as R

T = [1000.0]


def mk(d, mode="active"):
    s = G.Store(os.path.join(d, "t.db"))
    s.set_mode(mode)
    return s, R.Router(s, clock=lambda: T[0])


def sig(system="immune", kind="immune.unit_down", key="mgd-gui", text="mgd-gui is down", sev=0.9, value="rot"):
    return dict(system=system, kind=kind, key=key, text=text, severity=sev, value=value)


def test_kinds_are_registered_and_the_registry_stays_valid():
    with tempfile.TemporaryDirectory() as d:
        s, r = mk(d)
        assert s.registry.validate() == [], s.registry.validate()
        assert s.registry.allows("immune.unit_down", "immune") and not s.registry.allows("immune.unit_down", "epq")
        assert r.post(**sig(kind="nope.kind"))["reason"] == "unknown_kind"
        assert r.post(**sig(system="epq"))["reason"] == "wrong_producer"


def test_unchanged_and_flapping_signals_are_gated():
    with tempfile.TemporaryDirectory() as d:
        s, r = mk(d)
        T[0] = 1000
        assert r.post(**sig())["accepted"]
        T[0] += 5
        assert r.post(**sig())["reason"] == "unchanged"
        T[0] += 5
        assert r.post(**sig(value="orange", sev=0.6, text="x restarting"))["reason"] == "rate"   # min_interval 20 s
        T[0] += 30
        assert r.post(**sig(value="orange", sev=0.6, text="x restarting"))["accepted"]


def test_news_free_baseline_is_not_routed():
    with tempfile.TemporaryDirectory() as d:
        s, r = mk(d)
        assert r.post(**sig(value="gruen", sev=0.0, text="ok"))["reason"] == "baseline"      # first look at a healthy unit = no news
        T[0] += 60
        assert r.post(**sig(value="rot", sev=0.9))["accepted"]                                  # a change from the baseline is news
        assert r.inbox("gui")["items"][0]["kind"] == "immune.unit_down"


def test_alarm_interrupts_once_without_matching_the_prompt():
    with tempfile.TemporaryDirectory() as d:
        s, r = mk(d)
        T[0] = 2000
        r.post(**sig())
        out = r.cycle("wo liegt das verzeichnis fuer artikel bilder", [])
        assert out["injected"] and "immune" in out["line"] and "mgd-gui is down" in out["line"], out
        assert out["line"].startswith("GWT:") and len(out["line"]) <= 260
        again = r.cycle("wo liegt das verzeichnis fuer artikel bilder", [])
        assert "mgd-gui is down" not in again["line"], again   # told once; only a new change tells again


def test_shadow_decides_and_records_but_injects_nothing():
    with tempfile.TemporaryDirectory() as d:
        s, r = mk(d, "shadow")
        T[0] = 3000
        r.post(**sig())
        out = r.cycle("irgendwas", [])
        assert not out["injected"] and out["line"] == "" and [x["decision"] for x in r.why(5) if x["consumer"] == "claude"] == ["shadow"], r.why(5)


def test_ambient_state_does_not_reach_claude_but_reaches_subscribers():
    with tempfile.TemporaryDirectory() as d:
        s, r = mk(d)
        T[0] = 4000
        r.post(system="omnipool", kind="omni.backend", key="backend", text="omnipool backend down: model calls will fail", severity=0.5, value="down")
        out = r.cycle("verzeichnis artikel bilder", [])
        assert not out["injected"], out
        why = [(x["consumer"], x["decision"], x["reason"]) for x in r.why(10)]
        assert ("claude", "dropped", "not_interrupt") in why, why
        assert [i["kind"] for i in r.inbox("immune")["items"]] == ["omni.backend"]
        assert [i["kind"] for i in r.inbox("gui")["items"]] == ["omni.backend"]


def test_each_consumer_only_gets_its_subscription():
    with tempfile.TemporaryDirectory() as d:
        s, r = mk(d)
        T[0] = 5000
        r.post(**sig())
        r.post(system="connectors", kind="connector.changed", key="grok", text="connector grok switched on", severity=0.6, value="on")
        assert {i["kind"] for i in r.inbox("gui")["items"]} == {"immune.unit_down", "connector.changed"}
        assert {i["kind"] for i in r.inbox("epq")["items"]} == {"immune.unit_down"}
        assert r.inbox("immune")["items"] == []
        try:
            r.inbox("nobody")
            assert False
        except KeyError:
            pass


def test_pull_cursor_returns_only_newer_items():
    with tempfile.TemporaryDirectory() as d:
        s, r = mk(d)
        T[0] = 6000
        r.post(**sig(key="a"))
        first = r.inbox("gui")
        T[0] += 60
        r.post(**sig(key="b"))
        nxt = r.inbox("gui", since=first["cursor"])
        assert [i["key"] for i in nxt["items"]] == ["b"] and nxt["cursor"] > first["cursor"]


def test_competing_percept_wins_only_when_relevant_and_losses_are_explained():
    with tempfile.TemporaryDirectory() as d:
        s, r = mk(d)
        T[0] = 7000
        r.post(system="epq", kind="epq.mood", key="mood", text="Stimmung angespannt: viele Fehler bei Leihmich Artikel Bilder", severity=0.7, value="tense")
        out = r.cycle("tabellen ueber wetter und sonne", [])
        assert not out["injected"], out
        T[0] += 100
        out = r.cycle("fehler bei leihmich artikel bilder", [])
        assert out["injected"] and "Stimmung" in out["line"], out
        T[0] += 2000
        r.post(system="epq", kind="epq.mood", key="mood", text="Stimmung ruhig", severity=0.7, value="calm")
        T[0] += 2000   # past the 900 s ttl without ever being relevant
        r.cycle("etwas ganz anderes", [])
        assert any(x["reason"].startswith("stale") and x["consumer"] == "claude" for x in r.why(20)), r.why(20)


def test_budget_keeps_the_line_short_and_says_what_it_dropped():
    with tempfile.TemporaryDirectory() as d:
        s, r = mk(d)
        T[0] = 8000
        for i in range(4):
            r.post(**sig(key="u%d" % i, text="unit u%d is down " % i + "x" * 100))
        out = r.cycle("egal", [], budget_chars=120)
        assert out["injected"] and len(out["line"]) <= 120, out
        assert any(x["reason"] == "budget" for x in r.why(20)), r.why(20)


def test_secrets_are_redacted_and_text_is_bounded():
    with tempfile.TemporaryDirectory() as d:
        s, r = mk(d)
        T[0] = 9000
        r.post(**sig(text="login failed with sk-ant-api03-ABCDEFGHIJKLMNOPQRSTUV and password=hunter2 " + "y" * 400))
        it = r.inbox("gui")["items"][0]
        assert "sk-ant" not in it["text"] and "hunter2" not in it["text"] and "[redacted]" in it["text"] and len(it["text"]) <= 160, it


def test_calibration_raises_the_bar_for_a_system_whose_signals_go_unused_and_lowers_it_for_a_useful_one():
    with tempfile.TemporaryDirectory() as d:
        s, r = mk(d)
        base = r.eff_min("claude", "epq.mood")
        assert r.calibration()["claude|epq.mood"]["trust"] is None and base == R.CONSUMERS["claude"]["min_sig"]   # < 8 observations = UNKNOWN, no change
        for _ in range(10):
            r.outcome({"cited": [], "uncited": ["sig:epq.mood:mood"]}, only_kinds=None)
        assert r.eff_min("claude", "epq.mood") > base + 0.1
        assert r.eff_min("claude", "epq.mood") <= R.CEIL
        for _ in range(40):
            r.outcome({"cited": ["sig:retina.percept:cam"], "uncited": []}, only_kinds=None)
        assert R.FLOOR <= r.eff_min("claude", "retina.percept") < base


def test_outcome_only_counts_signals_that_were_delivered_this_turn():
    with tempfile.TemporaryDirectory() as d:
        s, r = mk(d)
        T[0] = 10000
        r.post(**sig())
        r.cycle("irgendwas", [])
        pc = r.pending_cands()
        assert [c["id"] for c in pc] == ["sig:immune.unit_down:mgd-gui"] and "mgd-gui" in pc[0]["payload"], pc
        n = r.outcome({"cited": ["rl2:1", "sig:immune.unit_down:mgd-gui"], "uncited": ["sig:epq.mood:mood"]})
        assert n == 1 and r.calibration()["claude|immune.unit_down"]["used"] == 1 and r.pending_cands() == []


def test_state_survives_a_restart_and_everything_is_bounded():
    with tempfile.TemporaryDirectory() as d:
        s, r = mk(d)
        T[0] = 11000
        r.post(**sig())
        r2 = R.Router(G.Store(os.path.join(d, "t.db")), clock=lambda: T[0])
        T[0] += 100
        assert r2.post(**sig())["reason"] == "unchanged"
        for i in range(400):
            T[0] += 60
            r2.post(**sig(key="k%d" % (i % 50), value="v%d" % i, text="t%d" % i))
        assert len(r2.why(1000)) <= R.LEDGER_MAX and len(r2.inbox("gui", limit=1000)["items"]) <= R.INBOX_MAX
        assert len(json.dumps(r2.store._get("router"))) < 400000


def test_collectors_turn_system_state_into_typed_signals():
    sigs = R.collect(omni_ok=False, immune={"dienste": {"mgd-gui": "gruen", "mgd-brain": "rot", "mgd-net": "orange", "x": "???"}},
                     connectors={"grok": {"on": True}, "chatgpt": {"on": False}})
    by = {(x["kind"], x["key"]): x for x in sigs}
    assert by[("omni.backend", "backend")]["severity"] >= 0.8 and by[("omni.backend", "backend")]["value"] == "down"
    assert by[("immune.unit_down", "mgd-brain")]["severity"] == 0.9 and by[("immune.unit_down", "mgd-net")]["severity"] == 0.6
    assert by[("immune.unit_down", "mgd-gui")]["severity"] == 0.0 and ("immune.unit_down", "x") not in by
    assert by[("connector.changed", "grok")]["value"] == "on" and R.collect() == []


def test_tuning_overrides_thresholds_budget_render_and_base():
    with tempfile.TemporaryDirectory() as d:
        s, r = mk(d)
        T[0] = 12000
        s._put("tuning", {"claude_min_sig": 0.6})
        assert r.eff_min("claude", "epq.mood") == 0.6
        s._put("tuning", {"claude_interrupt_sev": 0.95, "render": "terse", "base": {"omni.backend": 0.2}})
        assert r.post(**sig())["sig"] == round(0.9 * (0.4 + 0.54), 4)
        out = r.cycle("egal", [])
        assert not out["injected"] and any(x["reason"] == "not_interrupt" for x in out["dropped"]), out   # alarm level raised above 0.9
        assert r.post(system="omnipool", kind="omni.backend", key="backend", text="x", severity=0.9, value="down")["sig"] == round(0.2 * (0.4 + 0.54), 4)
        s._put("tuning", {"render": "terse"})
        T[0] += 60
        r.post(**sig(key="b", text="b is down"))
        assert r.cycle("egal", [])["line"] == "GWT: [unit_down b] b is down"


def test_vocab_widens_matching_without_showing_the_words():
    with tempfile.TemporaryDirectory() as d:
        s, r = mk(d)
        T[0] = 13000
        r.post(system="epq", kind="epq.mood", key="mood", text="Stimmung angespannt heute", severity=0.7, value="tense")
        assert not r.cycle("fehler bei leihmich artikel bilder", [])["injected"]   # no shared words
        T[0] += 100
        r.post(system="epq", kind="epq.mood", key="mood", text="Stimmung angespannt heute", severity=0.7, value="tense2")
        s._put("tuning", {"vocab": {"epq.mood": ["leihmich", "artikel", "bilder", "fehler"]}})
        out = r.cycle("fehler bei leihmich artikel bilder", [])
        assert out["injected"] and "leihmich" not in out["line"] and "Stimmung" in out["line"], out


def test_outcome_ring_keeps_what_the_replay_needs():
    with tempfile.TemporaryDirectory() as d:
        s, r = mk(d)
        T[0] = 14000
        r.post(**sig())
        r.cycle("irgendwas", [])
        assert r.outcome({"cited": ["sig:immune.unit_down:mgd-gui"], "uncited": []}) == 1
        row = r.outcomes()[-1]
        assert row["kind"] == "immune.unit_down" and row["used"] == 1 and row["sig"] == round(0.9 * 0.94, 4) and R.OUTCOME_MAX == 500, row


def test_off_mode_does_nothing():
    with tempfile.TemporaryDirectory() as d:
        s, r = mk(d, "off")
        assert r.post(**sig())["reason"] == "off" and not r.cycle("x", [])["injected"] and r.why(5) == []


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-600:]]
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
