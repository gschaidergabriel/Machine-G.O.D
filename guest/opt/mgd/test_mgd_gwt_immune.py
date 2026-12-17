#!/usr/bin/env python3
"""Acceptance checks for mgd_gwt_immune.py: the GWT's own immune system (observer, equilibrium, frozen persona, best coding model via the omnipool, daily improver, own separate DB).
Written BEFORE the module. pytest or standalone (prints {check: [PASS|FAIL, detail]} JSON, used by /api/gwt/selftest). Spec: docs/GWT_IMMUNE.md."""
import json, os, shutil, sqlite3, sys, tempfile, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_gwt as G
import mgd_gwt_router as R
import mgd_gwt_immune as I

T = [10000.0]


def mk(d, armed=False, armed_code=False, llm=None, picker=None, halted=False, runner=None, mode="active"):
    s = G.Store(os.path.join(d, "unified.db"))
    s.set_mode(mode)
    r = R.Router(s, clock=lambda: T[0])
    fl = os.path.join(d, "flags")
    os.makedirs(fl, exist_ok=True)
    for name, on in (("ARMED", armed), ("ARMED_CODE", armed_code), ("AUS", halted)):
        if on:
            open(os.path.join(fl, name), "w").close()
    code = os.path.join(d, "code")
    if not os.path.isdir(code):
        os.makedirs(code)
        for f in ("mgd_gwt.py", "mgd_gwt_router.py", "mgd_gwt_hook.py", "test_mgd_gwt.py", "test_mgd_gwt_router.py", "test_mgd_gwt_hook.py"):
            shutil.copy(os.path.join(HERE, f), code)
    im = I.Immune(s, r, os.path.join(d, "gwt-immune", "immune.db"), clock=lambda: T[0], llm=llm, picker=picker, flags_dir=fl,
                  persona_path=os.path.join(HERE, "gwt_immune_persona.txt"), code_dir=code, test_runner=runner or (lambda d_: (True, "stub")))
    return s, r, im


def seed(r, outcomes=None, ledger=None, queue=None):
    st = r._load()
    if outcomes is not None:
        st["outcomes"] = outcomes
    if ledger is not None:
        st["ledger"] = ledger
    if queue is not None:
        st["queue"] = queue
    r._save(st)


def outs(n, used_ratio, sig=0.5, kind="omni.backend"):
    k = int(n * used_ratio)
    return [{"t": T[0] - n + i, "kind": kind, "sig": sig, "used": 1 if i < k else 0} for i in range(n)]


def row(im, table):
    return im.history(table, 100)


def test_own_separate_database_with_bounded_tables():
    with tempfile.TemporaryDirectory() as d:
        s, r, im = mk(d)
        c = sqlite3.connect(os.path.join(d, "gwt-immune", "immune.db"))
        have = {x[0] for x in c.execute("select name from sqlite_master where type='table'")}
        assert {"obs", "actions", "builds", "models", "persona", "lessons", "kv"} <= have, have
        c2 = sqlite3.connect(os.path.join(d, "unified.db"))
        assert not ({"obs", "actions", "builds", "models", "persona", "lessons"} & {x[0] for x in c2.execute("select name from sqlite_master where type='table'")})
        I.OBS_MAX, old = 5, I.OBS_MAX
        try:
            for _ in range(12):
                T[0] += 1
                im.observe()
        finally:
            I.OBS_MAX = old
        assert len(row(im, "obs")) == 5


def test_persona_is_frozen_and_a_changed_file_is_refused():
    with tempfile.TemporaryDirectory() as d:
        s, r, im = mk(d)
        sha = im.persona_sha
        assert len(sha) == 64 and im.persona_text() and "smallH" in im.persona_text()
        p = os.path.join(d, "persona.txt")
        open(p, "w").write("another personality")
        im2 = I.Immune(s, r, os.path.join(d, "gwt-immune", "immune.db"), clock=lambda: T[0], flags_dir=os.path.join(d, "flags"), persona_path=p, code_dir=os.path.join(d, "code"))
        assert im2.persona_sha == sha and im2.persona_text() == im.persona_text() and im2.status()["persona_changed"] is True


def test_observer_measures_what_the_router_did_and_says_unknown_when_thin():
    with tempfile.TemporaryDirectory() as d:
        s, r, im = mk(d)
        m = im.observe()
        assert m["used_rate"] is None and m["stale_share"] is None and m["queue_fill"] == 0.0, m
        seed(r, outcomes=outs(30, 0.2))
        led = [{"t": T[0] - 10, "id": "sig:omni.backend:b", "consumer": "claude", "decision": "dropped", "reason": "stale:x", "sig": .5}] * 4 + \
              [{"t": T[0] - 10, "id": "sig:omni.backend:b", "consumer": "claude", "decision": "delivered", "reason": "turn", "sig": .5}] * 6
        seed(r, ledger=led)
        m = im.observe()
        assert abs(m["used_rate"] - 0.2) < 1e-6 and abs(m["stale_share"] - 0.4) < 1e-6, m
        assert row(im, "obs")[-1]["t"] == T[0]


def test_shadow_only_plans_and_armed_moves_one_bounded_step_with_cooldown():
    with tempfile.TemporaryDirectory() as d:
        s, r, im = mk(d)
        seed(r, outcomes=outs(40, 0.05))                       # almost nothing is used -> send less
        out = im.tick()
        a = [x for x in row(im, "actions") if x["knob"] == "claude_min_sig"]
        assert a and a[-1]["verdict"] == "planned" and "claude_min_sig" not in r.tuning(), (out, a)
    with tempfile.TemporaryDirectory() as d:
        s, r, im = mk(d, armed=True)
        seed(r, outcomes=outs(40, 0.05))
        im.tick()
        t = r.tuning()
        assert abs(t["claude_min_sig"] - (R.CONSUMERS["claude"]["min_sig"] + I.STEP["claude_min_sig"])) < 1e-9, t
        T[0] += 10
        im.tick()
        assert r.tuning()["claude_min_sig"] == t["claude_min_sig"]  # cooldown: no second step
        assert I.BOUNDS["claude_min_sig"][1] <= 0.8


def test_a_shadow_plan_does_not_start_the_cooldown_of_the_first_armed_step():
    """found by the live armed check in the VM: after a day in shadow the latest PLANNED row put every knob on cooldown, so arming did nothing for an hour"""
    with tempfile.TemporaryDirectory() as d:
        s, r, im = mk(d)
        seed(r, outcomes=outs(40, 0.05))
        im.tick()
        assert any(x["verdict"] == "planned" for x in row(im, "actions")) and "claude_min_sig" not in r.tuning()
        open(os.path.join(im.flags_dir, "ARMED"), "w").close()
        T[0] += 10
        im.tick()
        assert r.tuning().get("claude_min_sig"), (r.tuning(), row(im, "actions"))      # applied right away
        T[0] += 10
        before = r.tuning()["claude_min_sig"]
        im.tick()
        assert r.tuning()["claude_min_sig"] == before                                    # but an APPLIED step still cools down


def test_cooldown_flag_file_overrides_the_default_and_is_read_live():
    with tempfile.TemporaryDirectory() as d:
        s, r, im = mk(d, armed=True)
        seed(r, outcomes=outs(40, 0.05))
        open(os.path.join(im.flags_dir, "COOLDOWN_S"), "w").write("0")
        im.tick()
        first = r.tuning()["claude_min_sig"]
        T[0] += 1
        seed(r, outcomes=outs(40, 0.05))
        im.tick()
        assert r.tuning()["claude_min_sig"] > first, r.tuning()          # no cooldown: a second step follows at once
        open(os.path.join(im.flags_dir, "COOLDOWN_S"), "w").write("garbage")
        assert im._cooldown_s() == im.cooldown                           # unreadable flag = the safe default


def test_settle_check_keeps_an_improvement_and_rolls_back_a_worsening():
    for good in (True, False):
        with tempfile.TemporaryDirectory() as d:
            s, r, im = mk(d, armed=True)
            seed(r, outcomes=outs(40, 0.05))
            im.tick()
            assert r.tuning().get("claude_min_sig")
            seed(r, outcomes=outs(40, 0.6 if good else 0.0))   # what happens after the change
            for _ in range(I.SETTLE_OBS):
                T[0] += 5
                im.observe()
            im.tick()
            v = [x for x in row(im, "actions") if x["knob"] == "claude_min_sig"][-1]["verdict"]
            if good:
                assert v == "kept" and r.tuning()["claude_min_sig"] > R.CONSUMERS["claude"]["min_sig"], v
            else:
                assert v == "reverted" and r.tuning().get("claude_min_sig", R.CONSUMERS["claude"]["min_sig"]) == R.CONSUMERS["claude"]["min_sig"], v


def test_hard_faults_are_alerts_and_an_armed_immune_sets_active_back_to_shadow():
    with tempfile.TemporaryDirectory() as d:
        s, r, im = mk(d, armed=True)
        s.status = lambda: {"mode": s.mode(), "registry_problems": ["x broke"], "state": {"credit_reverted": ""}}
        out = im.tick()
        assert any("registry" in a for a in out["alerts"]) and s.mode() == "shadow", (out, s.mode())
    with tempfile.TemporaryDirectory() as d:
        s, r, im = mk(d)                                        # not armed: only planned
        s.status = lambda: {"mode": s.mode(), "registry_problems": [], "state": {"credit_reverted": "mean fell"}}
        out = im.tick()
        assert any("credit" in a for a in out["alerts"]) and s.mode() == "active"


def test_halt_file_stops_everything_and_tick_never_raises():
    with tempfile.TemporaryDirectory() as d:
        s, r, im = mk(d, armed=True, halted=True)
        seed(r, outcomes=outs(40, 0.0))
        out = im.tick()
        assert out["halted"] and not r.tuning() and im.daily(force=True)["status"] == "halted"
    with tempfile.TemporaryDirectory() as d:
        s, r, im = mk(d)
        r.outcomes = lambda *a, **k: 1 / 0
        assert "error" in im.tick()


def test_best_coding_model_is_picked_from_the_omnipool_and_failed_ones_rotate_out():
    with tempfile.TemporaryDirectory() as d:
        s, r, im = mk(d, picker=lambda: ["m-best", "m-second", "m-third"], llm=lambda m, sys_, p: (_ for _ in ()).throw(RuntimeError("down")) if m == "m-best" else '{"knobs":{}}')
        assert im.pick_model() == "m-best"
        seed(r, outcomes=outs(40, 0.3))
        res = im.daily(force=True)                              # m-best fails -> recorded, next try uses the next model
        assert res["status"] in ("error", "no_llm") or res.get("model") == "m-best"
        assert any(m["model"] == "m-best" and m["fate"] == "failed" for m in row(im, "models"))
        assert im.pick_model() == "m-second"
        T[0] += 25 * 3600
        assert im.pick_model() == "m-best"                      # the 24 h penalty is over
    with tempfile.TemporaryDirectory() as d:
        s, r, im = mk(d, picker=lambda: [])
        assert im.pick_model() is None


def test_picker_order_is_stable_best_p_first_whatever_order_the_pool_returns():
    """measured live: the omnipool's own /api/waehle order is exploratory; the picker must sort (p desc, latency asc), drop stub 't', failed and resting models"""
    import io
    rang = [{"provider": "nvidia", "model": "b", "p": 0.90, "lat": 1.0, "status": "ok"}, {"provider": "t", "model": "good", "p": 0.99, "lat": 1.0, "status": "ok"},
            {"provider": "nvidia", "model": "a", "p": 0.99, "lat": 2.0, "status": "ok"}, {"provider": "nvidia", "model": "c", "p": 0.99, "lat": 1.0, "status": "ok"},
            {"provider": "nvidia", "model": "x", "p": 0.99, "lat": 1.0, "status": "fehler"}, {"provider": "nvidia", "model": "rest", "p": 0.995, "lat": 1.0, "status": "ok"}]
    real = I.urllib.request.urlopen
    I.urllib.request.urlopen = lambda rq, timeout=0: io.BytesIO(json.dumps({"rang": rang[::-1]}).encode())
    try:
        assert I.omni_picker("http://x", skip=lambda: {"rest"})() == ["c", "a", "b"]
    finally:
        I.urllib.request.urlopen = real


def test_daily_is_gated_by_data_by_time_and_by_having_a_model():
    with tempfile.TemporaryDirectory() as d:
        calls = []
        s, r, im = mk(d, picker=lambda: ["m"], llm=lambda m, sy, p: calls.append(p) or '{"knobs":{}}')
        assert im.daily()["status"] == "insufficient_data" and not calls
        seed(r, outcomes=outs(40, 0.3))
        assert im.daily()["status"] in ("planned", "applied", "rejected") and len(calls) == 1
        T[0] += 3600
        assert im.daily()["status"] == "too_soon" and len(calls) == 1
        T[0] += 24 * 3600
        assert im.daily()["status"] in ("planned", "applied", "rejected") and len(calls) == 2
    with tempfile.TemporaryDirectory() as d:
        s, r, im = mk(d)
        seed(r, outcomes=outs(40, 0.3))
        assert im.daily()["status"] == "no_llm"


def prop(**kw):
    return json.dumps(kw)


KEEP = []


def run_daily(d_kw, proposal, outcomes=None):
    d = tempfile.mkdtemp()                                  # lives on: the caller inspects the immune db and the code dir afterwards
    KEEP.append(d)
    s, r, im = mk(d, picker=lambda: ["m"], llm=lambda m, sy, p: proposal, **d_kw)
    seed(r, outcomes=outcomes if outcomes is not None else outs(60, 0.15, sig=0.45))
    res = im.daily(force=True)
    return res, r.tuning(), im, row(im, "builds")


def test_replay_accepts_a_raise_that_would_have_withheld_unused_signals_and_rejects_one_that_would_not():
    res, t, im, b = run_daily(dict(armed=True), prop(knobs={"claude_min_sig": 0.4}), outcomes=outs(60, 0.0, sig=0.37) + outs(20, 1.0, sig=0.9))
    assert res["status"] == "applied" and t["claude_min_sig"] == 0.4 and b[-1]["decision"] == "applied", (res, t)
    res, t, im, b = run_daily(dict(armed=True), prop(knobs={"claude_min_sig": 0.4}), outcomes=outs(60, 1.0, sig=0.37))
    assert res["status"] == "rejected" and res["reason"] == "replay_negative" and not t, (res, t)


def test_bad_proposals_are_rejected_and_recorded_with_the_reason():
    cases = [("not json at all", "bad_json"),
             (prop(knobs={"evil_knob": 1}), "unknown_knob"),
             (prop(knobs={"claude_min_sig": 0.99}), "out_of_bounds"),
             (prop(knobs={"claude_min_sig": 0.7}), "step_too_big"),
             (prop(knobs={"render": "weird"}), "out_of_bounds"),
             (prop(vocab={"nope.kind": ["a"]}), "unknown_kind"),
             (prop(vocab={"omni.backend": ["ok word"]}), "bad_vocab"),
             (prop(vocab={"omni.backend": ["w%02d" % i for i in range(21)]}), "bad_vocab")]
    for text, why in cases:
        res, t, im, b = run_daily(dict(armed=True), text)
        assert res["status"] == "rejected" and why in res["reason"] and not t and b[-1]["decision"] == "rejected", (text, res)


def test_vocab_and_data_transfer_knobs_are_applied_as_bounded_exploration():
    res, t, im, b = run_daily(dict(armed=True), prop(knobs={"render": "terse", "budget_chars": 300, "base": {"omni.backend": 0.7}}, vocab={"omni.backend": ["model", "backend"]}))
    assert res["status"] == "applied" and t["render"] == "terse" and t["budget_chars"] == 300 and t["base"]["omni.backend"] == 0.7 and t["vocab"]["omni.backend"] == ["model", "backend"], (res, t)
    acts = {a["knob"]: a["verdict"] for a in row(im, "actions")}
    assert acts["render"] == "applied" and acts["vocab:omni.backend"] == "applied", acts   # settle check decides later
    res, t, im, b = run_daily(dict(), prop(knobs={"render": "terse"}))
    assert res["status"] == "planned" and not t                                              # shadow: nothing moves


def test_lessons_and_prior_builds_feed_the_next_prompt():
    with tempfile.TemporaryDirectory() as d:
        seen = []
        s, r, im = mk(d, armed=True, picker=lambda: ["m"], llm=lambda m, sy, p: seen.append((sy, p)) or prop(knobs={"claude_min_sig": 0.4}))
        seed(r, outcomes=outs(60, 0.0, sig=0.37))
        im.daily(force=True)
        im.add_lesson("render terse made things worse")
        im.daily(force=True)
        assert "render terse made things worse" in seen[1][1] and seen[1][0] == im.persona_text() == seen[0][0] and len(seen) == 2
        assert "claude_min_sig" in seen[1][1]                                                  # the prior build is in the digest


def test_code_edits_only_on_a_copy_only_for_the_router_and_only_armed_for_live():
    old = "MIN_OBS, FLOOR, CEIL, GAIN = 8, 0.05, 0.95, 0.4"
    new = "MIN_OBS, FLOOR, CEIL, GAIN = 10, 0.05, 0.95, 0.4"
    edit = [{"file": "mgd_gwt_router.py", "old": old, "new": new}]
    res, t, im, b = run_daily(dict(armed=True), prop(knobs={}, code_edits=edit))
    assert res["status"] == "planned" and "verified_on_copy" in res["reason"] and old in open(os.path.join(im.code_dir, "mgd_gwt_router.py")).read(), res
    res, t, im, b = run_daily(dict(armed=True, armed_code=True), prop(knobs={}, code_edits=edit))
    live = open(os.path.join(im.code_dir, "mgd_gwt_router.py")).read()
    assert res["status"] == "applied" and new in live and any(f.startswith("mgd_gwt_router.py.bak-") for f in os.listdir(im.code_dir)), res
    res, t, im, b = run_daily(dict(armed=True, armed_code=True, runner=lambda d_: (False, "boom")), prop(knobs={}, code_edits=edit))
    assert res["status"] == "rejected" and res["reason"] == "tests_failed" and old in open(os.path.join(im.code_dir, "mgd_gwt_router.py")).read()
    for bad in ([{"file": "mgd_gwt_immune.py", "old": "a", "new": "b"}], [{"file": "test_mgd_gwt_router.py", "old": "a", "new": "b"}],
                [{"file": "mgd_gwt_router.py", "old": "NOT THERE", "new": "x"}],
                [{"file": "mgd_gwt_router.py", "old": old, "new": new + "\nimport subprocess"}]):
        res, t, im, b = run_daily(dict(armed=True, armed_code=True), prop(knobs={}, code_edits=bad))
        assert res["status"] == "rejected" and old in open(os.path.join(im.code_dir, "mgd_gwt_router.py")).read(), (bad, res)


def test_stored_proposals_never_keep_secrets_and_status_is_complete():
    with tempfile.TemporaryDirectory() as d:
        s, r, im = mk(d, picker=lambda: ["m"], llm=lambda m, sy, p: prop(knobs={}, note="token=sk-ABCDEFGH123456789 Bearer abcdefghijklmnop"))
        seed(r, outcomes=outs(40, 0.3))
        im.daily(force=True)
        blob = json.dumps(row(im, "builds"))
        assert "sk-ABCDEFGH" not in blob and "abcdefghijklmnop" not in blob
        st = im.status()
        for k in ("mode", "armed", "armed_code", "halted", "persona_sha", "persona_changed", "last_daily", "obs", "actions", "builds", "equilibrium"):
            assert k in st, k


def test_head_of_gwt_may_edit_the_port_and_the_hook_but_never_itself_its_tests_or_secrets():
    old = "PAYLOAD_MAX"
    with tempfile.TemporaryDirectory() as d:
        s, r, im = mk(d, armed=True, armed_code=True, picker=lambda: ["m"], llm=lambda m, sy, p: "")
        port = open(os.path.join(im.code_dir, "mgd_gwt.py")).read()
        i = port.index("\n", port.index("PAYLOAD_MAX"))
        line = port[port.rindex("\n", 0, port.index("PAYLOAD_MAX")) + 1:i]
        im.llm = lambda m, sy, p: prop(knobs={}, code_edits=[{"file": "mgd_gwt.py", "old": line, "new": line + "  # tuned by the GWT immune system"}])
        seed(r, outcomes=outs(40, 0.3))
        res = im.daily(force=True)
        assert res["status"] == "applied" and "tuned by the GWT immune" in open(os.path.join(im.code_dir, "mgd_gwt.py")).read(), res
        assert any(f.startswith("mgd_gwt.py.bak-") for f in os.listdir(im.code_dir))


def test_world_is_read_only_and_chatgpt_is_consulted_when_the_omnipool_has_it_and_said_when_not():
    with tempfile.TemporaryDirectory() as d:
        seen = []
        s, r, im = mk(d, picker=lambda: ["m"], llm=lambda m, sy, p: seen.append((m, p)) or ("a second opinion" if m.startswith("chatgpt/") else prop(knobs={})))
        assert "mgd_gwt_kv" in im.world()["tables"] and im.consult("q") is None and im.status()["chatgpt_available"] is False
        im.chatgpt = lambda: ["chatgpt/gpt-x"]
        assert im.consult("q") == "a second opinion" and im.status()["chatgpt_available"] is True
        seed(r, outcomes=outs(40, 0.3))
        im.daily(force=True)
        assert "a second opinion" in seen[-1][1] and "mgd_gwt_kv" in seen[-1][1], seen[-1][1][:300]
        assert any(m["model"] == "chatgpt/gpt-x" and m["fate"] == "ok" for m in row(im, "models"))
        try:
            im.world(sql="delete from mgd_gwt_kv")
            raise AssertionError("write allowed")
        except (ValueError, sqlite3.Error):
            pass


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-600:]]
    for d in KEEP:
        shutil.rmtree(d, ignore_errors=True)
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
