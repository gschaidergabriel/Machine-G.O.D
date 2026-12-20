#!/usr/bin/env python3
"""Acceptance checks for mgd_fasgwt_selfmodel.py (draft: Claude Code + FranKenstein + MGD as one entity, measured not narrated). pytest or standalone JSON."""
import json, os, sys, tempfile, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_fasgwt_selfmodel as S
import mgd_fasgwt as F

ORG = {"epq": "ok", "amygdala": "ok", "gwt": "ok"}


def body(hooks=60, rules="abc", db="u1", organs=ORG, routes="omnipool,codex", voice="v1", skills=12):
    return {"hooks": hooks, "rules_hash": rules, "memory_db": db, "routes": routes, "voice": voice, "skills": skills, "organs": dict(organs), "befinden": {"mood": 0.0}}


def test_equal_bodies_are_one_entity():
    snap = {"host": body(), "guest": body()}
    assert S.unity(snap)["score"] == 1.0 and S.entity_state(snap)["test"]["status"] == "pass" and S.organs_down(snap) == []
    assert S.entity_signal(snap)["value"] == "ok" and S.entity_signal(snap)["severity"] == 0.0


def test_differences_are_named_and_make_the_state_fail():
    snap = {"host": body(), "guest": body(hooks=41, organs={"epq": "ok", "gwt": "down"})}
    u = S.unity(snap)
    assert u["facets"]["hooks"] == "differs" and u["score"] < 1 and S.organs_down(snap) == ["guest:gwt"] and S.organs_missing(snap) == ["amygdala"]
    assert S.entity_state(snap)["test"]["status"] == "fail" and S.entity_signal(snap)["value"] == "bad" and S.entity_signal(snap)["severity"] > 0


def test_missing_data_is_unknown_not_agreement():
    snap = {"host": body(), "guest": dict(body(), hooks=None, voice=None)}
    u = S.unity(snap)
    assert u["unknown"] == 2 and u["facets"]["hooks"] == "unknown"
    assert S.unity({"host": {}, "guest": {}})["score"] is None and S.entity_state({"host": {}, "guest": {}})["test"]["status"] == "unknown"


def test_state_is_a_valid_fas_state():
    from fas.runtime import validate_state
    for snap in ({"host": body(), "guest": body()}, {"host": body(), "guest": body(hooks=1)}, {}):
        validate_state(S.entity_state(snap))


def test_report_claims_verify_and_forgery_is_caught():
    snap = {"host": body(), "guest": body(hooks=41)}
    rep = S.self_report(snap)
    assert S.verify(rep, snap) == []
    forged = [dict(c, value=1.0) if c["id"] == "unity_score" else c for c in rep]
    assert S.verify(forged, snap) == ["unity_score"]
    assert S.verify(rep, {"host": body(), "guest": body()}) != [], "stale claims must be detected when the world moved"
    st = {c["id"]: c["status"] for c in rep}
    assert st["same_answers"] == "UNKNOWN" and st["experience"] == "UNMEASURABLE" and st["host_reads_this_model"] == "UNKNOWN"
    assert S.self_report(snap, True)[-3]["status"] == "OBSERVED"


def test_collect_local_counts_and_hashes_only():
    with tempfile.TemporaryDirectory() as d:
        sp, rp = os.path.join(d, "settings.json"), os.path.join(d, "CLAUDE.md")
        json.dump({"hooks": {"Stop": [{"hooks": [{"command": "a"}, {"command": "b"}]}], "PreToolUse": [{"matcher": "*", "hooks": [{"command": "c"}]}]}}, open(sp, "w"))
        open(rp, "w").write("Regel   eins\n\nGEHEIM-INHALT")
        snap = S.collect_local(sp, rp)
        assert snap["hooks"] == 3 and len(snap["rules_hash"]) == 16 and "GEHEIM" not in json.dumps(snap)
        open(rp, "w").write("Regel eins GEHEIM-INHALT")
        assert S.collect_local(sp, rp)["rules_hash"] == snap["rules_hash"], "whitespace-only changes must not count as a difference"
        assert S.collect_local(os.path.join(d, "nope"), None)["hooks"] is None


def test_gap_reaches_the_workspace_as_a_conflict_broadcast():
    with tempfile.TemporaryDirectory() as d:
        f = F.FasGwt(d, clock=lambda: 1000.0)
        snap = {"host": body(), "guest": body(hooks=41, rules="zzz", organs={"epq": "down"})}
        r = f.signal(t=1000.0, **S.entity_signal(snap))
        assert r["observed"] and r["concept"] == "conflict", r
        b = f.cycle(now=1010.0)["broadcasts"]
        assert b and b[0]["concept"] == "conflict" and "sig:selbst.zustand:entity" in b[0]["signals"]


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
