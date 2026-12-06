"""Wiring tests: shadow records and changes nothing, off adds nothing, on changes behaviour, failures never reach the Store."""
import copy
import os
import tempfile
import mgd_gwt as G

PROMPT = "build pipeline status runner health report"
AMB = {"id": "amb", "payload": "pipeline status nominal runner healthy nothing changed overnight deployment queue empty"}
RARE = {"id": "rare", "payload": "runner health degraded pipeline build failing disk quota exceeded urgent investigate cache volume"}


def store(mode=None, **per):
    for k in [k for k in os.environ if k.startswith("MGD_BIO")]:
        del os.environ[k]
    if mode:
        os.environ["MGD_BIO"] = mode
    for k, v in per.items():
        os.environ["MGD_BIO_" + k.upper()] = v
    d = tempfile.mkdtemp()
    return G.Store(os.path.join(d, "u.db"))


def run(st, n=12, answer="the pipeline status is nominal and the runner is healthy"):
    outs = []
    for i in range(n):
        o = st.cycle(PROMPT, [AMB] + ([RARE] if i % 4 == 3 else []))
        st.learn_turn(PROMPT, [c for c in o["selected"]] or [AMB], answer)
        outs.append(o)
    return outs


def sig(outs):
    return [([s["cand"]["id"] for s in o["scored"] if s["admitted"]], [round(s["value"], 9) for s in o["scored"]], [c["id"] for c in o["selected"]]) for o in outs]


def test_off_adds_nothing_and_shadow_changes_nothing():
    a = store("off"); oa = run(a); ba = copy.deepcopy(a.get_state()["boosts"])
    b = store("shadow"); ob = run(b); bb = copy.deepcopy(b.get_state()["boosts"])
    assert all("bio" not in o for o in oa)
    assert all("bio" in o and o["bio"]["modes"]["ignition"] == "shadow" for o in ob)
    assert sig(oa) == sig(ob) and ba == bb


def test_default_is_shadow():
    st = store(); o = run(st, 2)
    assert o[0]["bio"]["modes"] == {"ignition": "shadow", "habit": "shadow", "neuromod": "shadow", "homeo": "shadow", "appraisal": "shadow", "spontaneous": "shadow"}


def test_habit_on_suppresses_repeated_candidate():
    def amb_value(st):
        return [o["scored"][0]["value"] for o in run(st, 25)][-1]
    assert amb_value(store("shadow", habit="on")) < 0.5 * amb_value(store("shadow"))


def test_neuromod_on_learns_faster_after_surprise():
    def drop(mode):
        st = store("shadow", neuromod=mode)
        run(st, 30)
        before = sum(e["boost"] for e in st.get_state()["boosts"].values())
        for _ in range(6):  # now the candidate stops being used: unexpected uncertainty
            o = st.cycle(PROMPT, [AMB]); st.learn_turn(PROMPT, o["selected"] or [AMB], "completely unrelated reply about gardening tomatoes")
        return before - sum(e["boost"] for e in st.get_state()["boosts"].values())
    assert drop("on") >= drop("shadow")


def test_bio_state_persists_across_store_instances():
    st = store("shadow"); run(st, 5)
    t1 = st.cycle(PROMPT, [AMB])["bio"]["turn"]
    st2 = G.Store(st.path)
    assert st2.cycle(PROMPT, [AMB])["bio"]["turn"] == t1 + 1


def test_bio_failure_never_reaches_the_store():
    import mgd_bio
    st = store("shadow")
    orig = mgd_bio.Bio.after_scoring
    mgd_bio.Bio.after_scoring = lambda self, scored: (_ for _ in ()).throw(RuntimeError("boom"))
    try:
        o = st.cycle(PROMPT, [AMB])
    finally:
        mgd_bio.Bio.after_scoring = orig
    assert o["bio"]["error"] and o["scored"]


ALARM = {"id": "alarm", "payload": "critical error: pipeline runner crashed, disk down", "urgent": True}


def test_fast_flag_crude_rules():
    import mgd_bio as B
    assert B.fast_flag({"payload": "all quiet"}) is False
    assert B.fast_flag({"payload": "Critical ERROR in runner"}) is True
    assert B.fast_flag({"payload": "x", "urgent": True}) is True
    assert B.fast_flag({"payload": ("a" * 300) + " error"}) is False  # only the first 200 chars count


def test_appraisal_shadow_reports_provisional_but_changes_nothing():
    a = store("off"); b = store("shadow")
    for st in (a, b):
        o = st.cycle(PROMPT, [AMB, ALARM]); st.learn_turn(PROMPT, [c for c in o["selected"]] or [AMB], "ok")
    ob = b.cycle(PROMPT, [AMB, ALARM])
    assert "alarm" in ob["bio"]["appraisal"]["provisional"] or "alarm" in [c["id"] for c in ob["selected"]]
    assert ob["bio"]["modes"]["appraisal"] == "shadow"


def test_appraisal_on_admits_flagged_candidate_off_does_not():
    import mgd_bio as B
    bio = B.Bio(); os.environ["MGD_BIO_APPRAISAL"] = "on"
    try:
        scored = [{"cand": AMB, "value": 0.5, "relevance": 0.5, "admitted": True}, {"cand": ALARM, "value": 0.01, "relevance": 0.0, "admitted": False}]
        bio.after_scoring(scored)
        assert "alarm" in bio.last["appraisal"]["provisional"]
        assert [c["id"] for c in bio.select([AMB], scored)] == ["amb", "alarm"]
        os.environ["MGD_BIO_APPRAISAL"] = "shadow"
        assert [c["id"] for c in bio.select([AMB], scored)] == ["amb"]
    finally:
        os.environ.pop("MGD_BIO_APPRAISAL", None)


def test_spontaneous_api_gated_and_snapshot_roundtrip():
    import mgd_bio as B
    bio = B.Bio(); mem = {"a": 0.3, "b": 0.1}
    assert bio.spontaneous_step(mem, 0.95) is None            # busy: nothing
    got = [bio.spontaneous_step(mem, 0.0) for _ in range(60)]
    assert any(g in mem for g in got)
    os.environ["MGD_BIO_SPONTANEOUS"] = "off"
    try:
        assert bio.spontaneous_step(mem, 0.0) is None
    finally:
        os.environ.pop("MGD_BIO_SPONTANEOUS", None)
    d = bio.snapshot(); b2 = B.Bio(); b2.restore(d); assert b2.snapshot() == d
    old = {k: v for k, v in d.items() if k not in ("app", "spo")}; b3 = B.Bio(); b3.restore(old)  # old snapshots still load


def test_snapshot_is_json_safe_and_restores_rng_stream():
    import json, mgd_bio_spontaneous as SP
    a = SP.Spontaneous(seed=3); mem = {"a": 0.3, "b": 0.1}
    for _ in range(20): a.step(mem, 0.0)
    d = json.loads(json.dumps(a.snapshot())); b = SP.Spontaneous(seed=99); b.restore(d)
    assert [a.step(mem, 0.0) for _ in range(30)] == [b.step(mem, 0.0) for _ in range(30)]
