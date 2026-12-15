#!/usr/bin/env python3
"""Acceptance for the P3 escalation ladder (Immune.escalate in host/mgd_immune_host.py). Written before the code; never edited to pass.
Cheapest first: smallh -> pool_code -> claude (budget 5/day). Every fix: own worktree patch -> test gate -> deploy with rollback -> live check.
A FakeFixer stands in for the omnipool, frank-agent, Claude Code, the tests and patch_image."""
import json, os, sqlite3, sys, tempfile, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_immune_host as H  # noqa: E402


class FakeFixer:
    def __init__(self, good=(), gate_ok=True, check_ok=True):
        self.good, self.gate_ok, self.check_ok = set(good), gate_ok, check_ok
        self.calls = []

    def attempt(self, step, request):
        self.calls.append(("attempt", step))
        return {"step": step, "patch": "diff-from-" + step} if step in self.good else None

    def gate(self, fix):
        self.calls.append(("gate", fix["step"])); return self.gate_ok

    def deploy(self, fix):
        self.calls.append(("deploy", fix["step"])); return {"rollback": "rb-" + fix["step"]}

    def check(self, request):
        self.calls.append(("check", None)); return self.check_ok

    def rollback(self, handle):
        self.calls.append(("rollback", handle["rollback"]))


def mk(armed=True, extra=()):
    d = tempfile.mkdtemp()
    for f in (("ARMED",) if armed else ()) + tuple(extra):
        open(os.path.join(d, f), "w").close()
    im = H.Immune(d)
    return im, d, im.report_fault("okulus endpoint 500", evidence="3x", priority=2, worker="frankenstein")


def q(d, sql):
    c = sqlite3.connect(os.path.join(d, "unified.db"))
    try:
        return c.execute(sql).fetchall()
    finally:
        c.close()


def steps(fx, kind="attempt"):
    return [s for k, s in fx.calls if k == kind]


def test_cheapest_step_that_works_wins_and_claude_is_not_called():
    im, d, rid = mk()
    fx = FakeFixer(good={"pool_code", "claude"})
    assert im.escalate(rid, fx) == "fixed"
    assert steps(fx) == ["smallh", "pool_code"], fx.calls
    assert q(d, "SELECT state FROM repair_requests WHERE id=%d" % rid) == [("closed",)]
    assert q(d, "SELECT count(*) FROM budget_ledger")[0][0] == 0


def test_claude_is_the_last_step_and_costs_budget():
    im, d, rid = mk()
    fx = FakeFixer(good={"claude"})
    assert im.escalate(rid, fx) == "fixed"
    assert steps(fx) == ["smallh", "pool_code", "claude"]
    assert q(d, "SELECT kind FROM budget_ledger") == [("claude",)]


def test_no_daily_cap_by_default_but_every_claude_call_is_ledgered():
    # Spec change by Gabriel 2026-12-15 ("NO CAP BUT AS LESS AS POSSIBLE"): no hard cap; Claude stays the last rung.
    im, d, rid = mk()
    for _ in range(20):
        assert im.budget_take("claude", "earlier")
    fx = FakeFixer(good={"claude"})
    assert im.escalate(rid, fx) == "fixed"
    assert q(d, "SELECT count(*) FROM budget_ledger WHERE kind='claude'")[0][0] == 21


def test_optional_cap_file_still_stops_before_claude():
    im, d, rid = mk()
    open(os.path.join(d, "CLAUDE_CAP"), "w").write("5\n")
    for _ in range(5):
        im.budget_take("claude", "earlier")
    fx = FakeFixer(good={"claude"})
    assert im.escalate(rid, fx) == "budget_exhausted"
    assert "claude" not in steps(fx)
    assert q(d, "SELECT state FROM repair_requests WHERE id=%d" % rid) == [("open",)]


def test_gate_failure_is_never_deployed():
    im, d, rid = mk()
    fx = FakeFixer(good={"smallh"}, gate_ok=False)
    im.escalate(rid, fx)
    assert steps(fx, "deploy") == [], fx.calls


def test_failed_live_check_rolls_back_and_keeps_the_request_open():
    im, d, rid = mk()
    fx = FakeFixer(good={"smallh", "pool_code", "claude"}, check_ok=False)
    assert im.escalate(rid, fx) == "failed"
    assert steps(fx, "rollback") == ["rb-smallh", "rb-pool_code", "rb-claude"], fx.calls
    assert q(d, "SELECT state FROM repair_requests WHERE id=%d" % rid) == [("open",)]
    assert ("rolled_back",) in q(d, "SELECT state FROM incidents WHERE playbook='request:%d'" % rid)


def test_every_step_is_logged_as_its_own_worker():
    im, d, rid = mk()
    im.escalate(rid, FakeFixer(good={"claude"}))
    workers = [r[0] for r in q(d, "SELECT worker FROM repair_attempts ORDER BY id")]
    assert workers[:3] == ["smallh", "pool_code", "claude"], workers


def test_shadow_only_plans_no_fix_attempts():
    im, d, rid = mk(armed=False)
    fx = FakeFixer(good={"smallh"})
    assert im.escalate(rid, fx) == "planned"
    assert fx.calls == []


def test_hold_and_kill_files_stop_escalation():
    for f in ("HOLD", "AUS"):
        im, d, rid = mk(extra=(f,))
        fx = FakeFixer(good={"smallh"})
        assert im.escalate(rid, fx) in ("held", "off"), f
        assert fx.calls == []


def test_closed_request_is_not_escalated_again():
    im, d, rid = mk()
    im.escalate(rid, FakeFixer(good={"smallh"}))
    fx = FakeFixer(good={"smallh"})
    assert im.escalate(rid, fx) == "closed" and fx.calls == []


if __name__ == "__main__":
    res, rc = {}, 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); res[name[5:]] = ["PASS", ""]
            except Exception:
                rc = 1; res[name[5:]] = ["FAIL", traceback.format_exc()[-700:]]
    print(json.dumps(res, indent=1)); print("IMMUNE_LADDER_OK" if rc == 0 else "IMMUNE_LADDER_FAIL"); sys.exit(rc)
