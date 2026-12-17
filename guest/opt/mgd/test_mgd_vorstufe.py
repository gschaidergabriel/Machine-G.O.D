#!/usr/bin/env python3
"""Acceptance checks for mgd_vorstufe.py: the pre-stage that takes cognitive load off the thinker by pre-filtering (ported from FranKenstein's vorraum/vorstufe.py).
Written BEFORE the module. pytest or standalone (prints {check: [PASS|FAIL, detail]} JSON, used by /api/gwt/selftest). Spec: docs/VORSTUFE_OKULUS.md.
Omnipool only: the module gets an `llm(model, system, prompt)` and a `picker()`; it must contain no provider URL of its own."""
import json, os, sys, tempfile, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_gwt as G
import mgd_gwt_router as R
import mgd_vorstufe as V

CANDS = [{"id": "c%d" % i, "text": "memory row %d about gwt router calibration and the omnipool" % i} for i in range(1, 9)]


def env(**kw):
    e = {"user_intent": "tune the router", "hypotheses": [{"text": "raise claude_min_sig", "refs": ["c1", "c2", "zz"]}],
         "counter_hypotheses": [{"text": "leave it", "refs": ["c3"]}], "broadcast_ids": ["c1", "c2", "c3", "c4", "c5", "nope"],
         "tool_selection": ["Read", "Grep", "Teleport"], "epistemik": {"known": ["a"], "unknown": ["b"]}, "self_queries": [],
         "watch_out": "none", "directive": "Read c1 and c2. Measure before changing.",
         "world_facts": [{"text": "router is live", "domain": "FACT", "refs": ["c1"]}, {"text": "mixed", "domain": "GOSSIP", "refs": []}],
         "self_state": "calm", "impact": {"touches": "router", "changes": "nothing", "for_me": "low", "meaning": "tuning"}}
    e.update(kw)
    return json.dumps(e)


def mk(replies, search=None, picker=None, lessons=None):
    calls = []
    q = list(replies)

    def llm(model, system, prompt):
        calls.append({"model": model, "system": system, "prompt": prompt})
        r = q.pop(0) if q else "{}"
        if isinstance(r, Exception):
            raise r
        return r
    return V.Vorstufe(llm, picker or (lambda: ["m1", "m2", "m3"]), search=search, lessons=lessons), calls


def test_envelope_is_cleaned():
    v, _ = mk([env()])
    r = v.run("tune the router", CANDS)
    assert r["ok"], r
    e = r["env"]
    assert e["broadcast_ids"] == ["c1", "c2", "c3"], e["broadcast_ids"]          # at most 3, only ids that exist
    assert e["tool_selection"] == ["Read", "Grep"], e["tool_selection"]          # an invented tool is dropped
    assert e["hypotheses"][0]["refs"] == ["c1", "c2"], e["hypotheses"]            # refs must exist
    assert [w["domain"] for w in e["world_facts"]] == ["FACT"], e["world_facts"]  # domains are never mixed or invented


def test_cognitive_load_is_measured():
    v, _ = mk([env()])
    r = v.run("tune the router", CANDS)
    m = r["entlastung"]
    assert m["in_chars"] > m["out_chars"] > 0 and 0.0 < m["share"] < 1.0, m       # what the thinker reads is much less than what retrieval found
    assert len(r["block"]) <= V.BLOCK_MAX and r["block"].count("c") >= 1, r["block"]
    assert m["picked"] == 3 and m["of"] == len(CANDS), m


def test_secrets_never_leave():
    v, calls = mk([env()])
    v.run("use sk-ABCDEF1234567890XYZ and password=hunter2 now", [{"id": "c1", "text": "Bearer abcdef0123456789abcdef0123456789"}])
    p = calls[0]["prompt"]
    assert "sk-ABCDEF" not in p and "hunter2" not in p and "abcdef0123456789abcdef" not in p, p


def test_self_queries_trigger_one_reflection_round_only():
    asked = []
    v, calls = mk([env(self_queries=["router calibration", "omnipool rank", "third", "fourth"]), env(self_queries=["again"], broadcast_ids=["c1", "n1"])],
                  search=lambda q: asked.append(q) or [{"id": "n1", "text": "new row for " + q}])
    r = v.run("tune", CANDS)
    assert r["rounds"] == ["r1", "reflection"], r["rounds"]
    assert len(calls) == 2 and len(asked) <= V.MAX_QUERIES, (len(calls), asked)    # never a round 3
    assert r["env"]["self_queries"] == [] and "n1" in {c["id"] for c in r["cands"]}, r["env"]
    assert r["env"]["broadcast_ids"] == ["c1", "n1"], r["env"]                     # the new candidate can be chosen


def test_reflection_failure_keeps_round_one():
    v, calls = mk([env(self_queries=["x"]), RuntimeError("boom")], search=lambda q: [{"id": "n1", "text": "t"}])
    r = v.run("tune", CANDS)
    assert r["ok"] and r["rounds"] == ["r1", "reflection_failed"], r
    assert r["env"]["broadcast_ids"][:2] == ["c1", "c2"], r["env"]


def test_model_rotation_and_total_failure_never_raises():
    v, calls = mk([RuntimeError("429"), "not json at all", env()])
    r = v.run("tune", CANDS)
    assert r["ok"] and [c["model"] for c in calls] == ["m1", "m2", "m3"] and r["model"] == "m3", (r.get("model"), calls)
    v2, _ = mk([RuntimeError("a"), RuntimeError("b"), RuntimeError("c")])
    r2 = v2.run("tune", CANDS)
    assert r2["ok"] is False and r2["error"] and r2["block"] == "", r2                # fail open: the thinker simply gets no package
    v3, _ = mk([env()], picker=lambda: [])
    assert v3.run("tune", CANDS)["error"] == "no_model"


def test_needle_flags_effects_mechanically():
    v, calls = mk([env(), env()])
    a = v.run("please delete the old backups and restart the service", CANDS)
    b = v.run("what is the router doing right now", CANDS)
    assert a["needle"]["effect"] is True and b["needle"]["effect"] is False, (a["needle"], b["needle"])
    assert '"NEEDLE"' in calls[0]["prompt"] or "NEEDLE" in calls[0]["prompt"]


def test_negotiation_once_only():
    v, calls = mk([env(), env(broadcast_ids=["c5"]), env(broadcast_ids=["c6"])])
    r = v.run("tune", CANDS)
    n = v.negotiate(r, "not enough about the omnipool")
    assert n["ok"] and n["rounds"][-1] == "negotiation" and n["env"]["broadcast_ids"] == ["c5"], n
    n2 = v.negotiate(n, "still not enough")
    assert n2["ok"] is False and n2["error"] == "no_round_3" and len(calls) == 2, (n2, len(calls))


def test_lessons_are_learned_and_bounded():
    store = []
    v, calls = mk([env(), env()], lessons=store)
    v.feedback("fail", "thinker had to re-ask for the omnipool row")
    v.run("tune", CANDS)
    assert "re-ask for the omnipool row" in calls[0]["prompt"], calls[0]["prompt"]
    for i in range(40):
        v.feedback("fail", "lesson %d" % i)
    assert len(store) <= V.LESSONS_MAX, len(store)
    v.feedback("ok", "fine")
    assert len(store) <= V.LESSONS_MAX


def test_no_provider_of_its_own():
    src = open(os.path.join(HERE, "mgd_vorstufe.py")).read().lower()
    for bad in ("integrate.api.nvidia", "api.openai", "api.anthropic", "groq", "openrouter", "ollama", "llama.cpp"):
        assert bad not in src, bad                                                  # LLM calls only via the omnipool


def test_package_reaches_the_router_as_a_typed_signal():
    with tempfile.TemporaryDirectory() as d:
        s = G.Store(os.path.join(d, "u.db"))
        s.set_mode("active")
        rt = R.Router(s)
        v, _ = mk([env()])
        r = v.run("tune the router", CANDS)
        res = v.post(rt, r)
        assert res["accepted"], res
        assert rt.post("epq", "vorstufe.package", "pkg", "spoof", 0.9)["reason"] == "wrong_producer"
        assert any(i["id"] == "sig:vorstufe.package:pkg" for i in rt._load()["queue"])
        assert v.post(rt, {"ok": False, "block": ""}) is None                       # nothing to say = nothing posted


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
