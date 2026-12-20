#!/usr/bin/env python3
"""Acceptance: ARMED per playbook (Gabriel's order "then ARMED per playbook"). Written before the code; never edited to pass.
With ARMED plus a file ARMED_ONLY (one playbook id per line), only the listed playbooks act; every other sign stays 'planned'
as in shadow. The escalation ladder counts as playbook "ladder". Without ARMED_ONLY, ARMED keeps its old meaning (all armed)."""
import json, os, sqlite3, sys, tempfile, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_immune_host as H  # noqa: E402
from test_mgd_immune_host import FakeEnv, GOOD  # noqa: E402

CRASH = {"vm_running": False, "health": False, "stopped_on_purpose": False}
SICK_GUI = {"vm_running": True, "health": False}


def mk(only=None):
    d = tempfile.mkdtemp()
    open(os.path.join(d, "ARMED"), "w").close()
    if only is not None:
        open(os.path.join(d, "ARMED_ONLY"), "w").write("".join(x + "\n" for x in only))
    return H.Immune(d), d


def q(d, sql):
    c = sqlite3.connect(os.path.join(d, "unified.db"))
    try:
        return c.execute(sql).fetchall()
    finally:
        c.close()


def kinds(env):
    return [a.get("kind") for a in env.ran]


def test_listed_playbook_acts():
    im, d = mk(["vm_down", "journal_dirty"])
    env = FakeEnv(CRASH, after=GOOD)
    im.tick(env)
    assert "vm_up" in kinds(env), env.ran


def test_unlisted_playbook_only_plans():
    im, d = mk(["vm_down", "journal_dirty"])
    env = FakeEnv(SICK_GUI)
    for _ in range(4):
        im.tick(env)
    assert "vm_restart" not in kinds(env), env.ran
    assert ("planned",) in q(d, "SELECT state FROM incidents WHERE playbook='gui_unhealthy'")


def test_armed_without_list_keeps_old_meaning():
    im, d = mk(None)
    env = FakeEnv(SICK_GUI, after=GOOD)
    for _ in range(3):
        im.tick(env)
    assert "vm_restart" in kinds(env), env.ran


def test_ladder_needs_its_own_line():
    class Fx:
        calls = []
        def attempt(self, step, request): self.calls.append(step); return None
        def gate(self, fix): return False
        def deploy(self, fix): return {}
        def check(self, request): return False
        def rollback(self, handle): pass
    im, d = mk(["vm_down"])
    rid = im.report_fault("x", evidence="y", priority=2)
    fx = Fx()
    assert im.escalate(rid, fx) == "planned" and fx.calls == []
    im2, d2 = mk(["vm_down", "ladder"])
    rid2 = im2.report_fault("x", evidence="y", priority=2)
    fx2 = Fx(); fx2.calls = []
    im2.escalate(rid2, fx2)
    assert fx2.calls[:1] == ["smallh"], fx2.calls


def test_status_shows_what_is_armed():
    im, d = mk(["vm_down", "journal_dirty"])
    s = im.status()
    assert s["mode"] == "armed" and s["armed_only"] == ["journal_dirty", "vm_down"], s
    im2, d2 = mk(None)
    assert im2.status().get("armed_only") is None


if __name__ == "__main__":
    res, rc = {}, 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); res[name[5:]] = ["PASS", ""]
            except Exception:
                rc = 1; res[name[5:]] = ["FAIL", traceback.format_exc()[-700:]]
    print(json.dumps(res, indent=1)); print("IMMUNE_ARM_OK" if rc == 0 else "IMMUNE_ARM_FAIL"); sys.exit(rc)
