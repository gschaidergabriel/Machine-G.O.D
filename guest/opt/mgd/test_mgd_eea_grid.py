#!/usr/bin/env python3
"""Acceptance tests for mgd_eea_grid.py: the six-phase pipeline of EEA spec 11.7 (Proposal, Competition, Selection, Broadcast, Uptake, Reentry).
Endogenous proposals compete with external ones; affect changes priority, never authorization; every accepted proposal carries causal event refs and an expected value;
abstention is valid; reentry is bounded and may create a new internal event; everything is logged."""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_eea_grid as G
import mgd_eea_gate as GT
import mgd_eea_store as ST


class Clock:
    def __init__(self): self.t = 100.0
    def __call__(self): self.t += 1.0; return self.t


def mk(organs=None, min_priority=0.1, max_reentry=1):
    c = Clock()
    s = ST.Store(os.path.join(tempfile.mkdtemp(), "g.db"), clock=c)
    sc = GT.Scheduler(clock=c, coalesce_s=0.0)
    return G.Grid(s, sc, organs or {}, min_priority=min_priority, max_reentry=max_reentry), s, sc


def P(id, salience=1.0, src="external", ok=True, value=0.5, refs=("e1",), affect_gain=1.0):
    return {"id": id, "salience": salience, "src": src, "authorized": ok, "expected_value": value, "event_refs": list(refs), "affect_gain": affect_gain}


def test_best_priority_wins_and_all_six_phases_are_logged():
    g, s, sc = mk({"log": lambda b: "seen"})
    r = g.run([P("ext", 0.4)], [P("endo", 0.9, src="endogenous")], affect=0.0)
    assert r["selected"] == "endo" and r["phases"] == ["proposal", "competition", "selection", "broadcast", "uptake", "reentry"]
    assert len(s.rows("workspace_broadcasts")) == 1 and len(s.rows("organ_uptake")) == 1 and s.rows("workspace_broadcasts")[0]["body"]["id"] == "endo"


def test_affect_changes_priority_but_never_authorization():
    g, s, sc = mk()
    loud = P("loud", 5.0, ok=False, affect_gain=10.0)
    quiet = P("quiet", 0.3)
    r = g.run([loud, quiet], [], affect=1.0)
    assert r["selected"] == "quiet"                                     # unauthorized never wins, however high its priority
    a = g.run([P("a", 1.0, affect_gain=0.0), P("b", 0.8, affect_gain=1.0)], [], affect=0.9)
    b = g.run([P("a", 1.0, affect_gain=0.0), P("b", 0.8, affect_gain=1.0)], [], affect=0.0)
    assert a["selected"] == "b" and b["selected"] == "a"                # a causal effect of the affect intervention on selection


def test_abstention_is_a_valid_outcome():
    g, s, sc = mk(min_priority=0.5)
    r = g.run([P("weak", 0.2)], [], affect=0.0)
    assert r["selected"] is None and r["abstained"] is True and len(s.rows("workspace_broadcasts")) == 0
    assert g.run([], [], affect=0.0)["abstained"] is True


def test_accepted_endogenous_proposals_need_causal_refs_and_expected_value():
    g, s, sc = mk()
    r = g.run([], [P("endo", 1.0, src="endogenous", refs=())], affect=0.0)
    assert r["selected"] is None and "no_causal_refs" in r["rejected"]["endo"]
    r = g.run([], [P("endo", 1.0, src="endogenous", value=0.0)], affect=0.0)
    assert r["selected"] is None and "no_expected_value" in r["rejected"]["endo"]


def test_reentry_creates_a_bounded_internal_event_and_depth_is_limited():
    g, s, sc = mk({"learn": lambda b: "changed"}, max_reentry=1)
    r1 = g.run([], [P("e1", 1.0, src="endogenous")], affect=0.0, depth=0)
    assert r1["reentry"] == "queued" and len(sc) == 1 and sc.q[0]["type"] == "WORKSPACE_REENTRY"
    assert len(s.rows("reentry_edges")) == 1 and s.rows("reentry_edges")[0]["parent"].startswith("workspace_broadcasts:")
    r2 = g.run([], [P("e2", 1.0, src="endogenous")], affect=0.0, depth=1)
    assert r2["reentry"] == "depth_limit" and len(s.rows("reentry_edges")) == 1


def test_uptake_failure_of_an_organ_is_recorded_and_does_not_stop_the_pipeline():
    def bad(b): raise RuntimeError("organ down")
    g, s, sc = mk({"bad": bad, "good": lambda b: "ok"})
    r = g.run([P("x", 1.0)], [], affect=0.0)
    ups = {u["body"]["organ"]: u["body"] for u in s.rows("organ_uptake")}
    assert r["selected"] == "x" and ups["bad"]["ok"] is False and ups["good"]["ok"] is True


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
