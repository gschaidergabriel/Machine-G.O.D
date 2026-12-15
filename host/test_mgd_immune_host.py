#!/usr/bin/env python3
"""Acceptance for host/mgd_immune_host.py (docs/IMMUNE_ENTITY.md, P1 contract). Written before the code; never edited to pass.
Nothing here touches the real VM: probes, commands and the omnipool go through an injected FakeEnv."""
import json, os, sqlite3, sys, tempfile, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_immune_host as H  # noqa: E402

GOOD = {"vm_running": True, "health": True, "stopped_on_purpose": False, "needs_recovery": [],
        "brain_rows": {"fehler": 4, "artikel_suchtext": 8, "durable_memory": 7}, "selftest_error": "", "bridge_failures": 0}


class FakeEnv:
    def __init__(self, signs=None, run_ok=True, after=None):
        self.signs = dict(GOOD, **(signs or {}))
        self.after = after            # signs after a run (what the check sees)
        self.ran, self.asked, self.run_ok = [], [], run_ok

    def probe(self):
        return dict(self.signs)

    def run(self, action):
        self.ran.append(action)
        if self.after is not None:
            self.signs = dict(GOOD, **self.after)
        return self.run_ok

    def ask(self, prompt):
        self.asked.append(prompt)
        return "smallH: looks like a stuck service, restart it"


def mk(armed=False, extra=()):
    d = tempfile.mkdtemp()
    if armed:
        open(os.path.join(d, "ARMED"), "w").close()
    for f in extra:
        open(os.path.join(d, f), "w").close()
    return H.Immune(d), d


def rows(d, sql):
    c = sqlite3.connect(os.path.join(d, "unified.db"))
    try:
        return c.execute(sql).fetchall()
    finally:
        c.close()


def test_db_has_the_entity_tables_and_entity_id():
    im, d = mk()
    names = {r[0] for r in rows(d, "SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"incidents", "repair_attempts", "playbooks", "body_state", "repair_requests", "budget_ledger"} <= names, names
    im.tick(FakeEnv())
    assert rows(d, "SELECT DISTINCT entity FROM body_state") == [("mg-immune",)]


def test_healthy_body_makes_no_incident():
    im, d = mk(armed=True)
    env = FakeEnv()
    im.tick(env)
    assert rows(d, "SELECT count(*) FROM incidents")[0][0] == 0 and env.ran == []


def test_shadow_plans_but_never_runs():
    im, d = mk(armed=False)
    env = FakeEnv({"vm_running": False, "health": False})
    im.tick(env)
    assert env.ran == []
    inc = rows(d, "SELECT playbook, state FROM incidents")
    assert inc and inc[0][0] == "vm_down" and inc[0][1] == "planned", inc


def test_armed_vm_down_runs_fsck_then_up_and_checks():
    im, d = mk(armed=True)
    env = FakeEnv({"vm_running": False, "health": False}, after={})
    im.tick(env)
    kinds = [a["kind"] for a in env.ran]
    assert kinds.index("fsck") < kinds.index("vm_up"), kinds
    assert rows(d, "SELECT state FROM incidents")[-1][0] == "fixed"
    tries, ok = rows(d, "SELECT tries, successes FROM playbooks WHERE id='vm_down'")[0]
    assert (tries, ok) == (1, 1)


def test_vm_stopped_on_purpose_is_left_alone():
    im, d = mk(armed=True)
    env = FakeEnv({"vm_running": False, "health": False, "stopped_on_purpose": True})
    im.tick(env)
    assert env.ran == [] and rows(d, "SELECT count(*) FROM incidents")[0][0] == 0


def test_gui_unhealthy_needs_three_ticks_before_a_restart():
    im, d = mk(armed=True)
    env = FakeEnv({"health": False}, after=None)
    im.tick(env); im.tick(env)
    assert env.ran == []
    env.after = {}
    im.tick(env)
    assert [a["kind"] for a in env.ran][:1] == ["vm_restart"], env.ran


def test_hold_file_blocks_restarts_but_logs():
    im, d = mk(armed=True, extra=("HOLD",))
    env = FakeEnv({"vm_running": False, "health": False})
    im.tick(env)
    assert env.ran == []
    assert rows(d, "SELECT state FROM incidents")[-1][0] == "held"


def test_kill_file_stops_everything():
    im, d = mk(armed=True, extra=("AUS",))
    env = FakeEnv({"vm_running": False, "health": False})
    im.tick(env)
    assert env.ran == [] and rows(d, "SELECT count(*) FROM incidents")[0][0] == 0


def test_journal_dirty_is_replayed_when_vm_is_down():
    im, d = mk(armed=True)
    env = FakeEnv({"vm_running": False, "health": False, "stopped_on_purpose": True, "needs_recovery": ["brain.img"]}, after={"vm_running": False, "health": False, "stopped_on_purpose": True})
    im.tick(env)
    fs = [a for a in env.ran if a["kind"] == "fsck"]
    assert fs and fs[0]["image"] == "brain.img", env.ran


def test_brain_polluted_needs_its_own_arm_file_and_keeps_own_tables():
    im, d = mk(armed=True)
    bad = {"brain_rows": {"fehler": 180, "artikel_suchtext": 1451, "durable_memory": 197545}}
    env = FakeEnv(bad)
    im.tick(env)
    assert env.ran == [] and rows(d, "SELECT playbook, state FROM incidents")[-1] == ("brain_polluted", "needs_arm"), rows(d, "SELECT playbook, state FROM incidents")
    im2, d2 = mk(armed=True, extra=("ARMED_brain_rebuild",))
    env2 = FakeEnv(bad, after={})
    im2.tick(env2)
    rb = [a for a in env2.ran if a["kind"] == "brain_rebuild"]
    assert rb, env2.ran
    assert set(rb[0]["keep"]) >= {"pulse_meta", "pulse_epoch", "pulse_beat", "pulse_event", "dopamine_state", "f2_meinung", "grf_reading"}, rb[0]
    assert rb[0]["backup"] is True


def test_selftest_disk_full_links_to_brain_polluted():
    im, d = mk()
    env = FakeEnv({"selftest_error": "sqlite3.OperationalError: database or disk is full",
                   "brain_rows": {"fehler": 180, "artikel_suchtext": 1451, "durable_memory": 197545}})
    im.tick(env)
    pbs = {r[0] for r in rows(d, "SELECT playbook FROM incidents")}
    assert {"selftest_disk_full", "brain_polluted"} <= pbs, pbs


def test_bridge_failures_become_an_incident():
    im, d = mk()
    im.tick(FakeEnv({"bridge_failures": 3}))
    assert ("bridge_init",) in rows(d, "SELECT playbook FROM incidents")


def test_failed_check_is_not_fixed_and_counts_against_the_playbook():
    im, d = mk(armed=True)
    env = FakeEnv({"vm_running": False, "health": False}, after={"vm_running": False, "health": False})
    im.tick(env)
    assert rows(d, "SELECT state FROM incidents")[-1][0] == "failed"
    assert rows(d, "SELECT tries, successes FROM playbooks WHERE id='vm_down'")[0] == (1, 0)


def test_bad_playbook_stops_and_becomes_a_repair_request():
    im, d = mk(armed=True)
    for _ in range(3):
        env = FakeEnv({"vm_running": False, "health": False}, after={"vm_running": False, "health": False})
        im.tick(env)
    env = FakeEnv({"vm_running": False, "health": False})
    im.tick(env)
    assert env.ran == [], env.ran
    req = rows(d, "SELECT playbook, state FROM repair_requests")
    assert req and req[-1][0] == "vm_down" and req[-1][1] == "open", req


def test_unknown_sign_asks_smallh_and_stores_the_diagnosis():
    im, d = mk()
    env = FakeEnv({"unknown_signs": ["okulus endpoint 500"]})
    im.tick(env)
    assert env.asked and "okulus endpoint 500" in env.asked[0]
    diag = rows(d, "SELECT diagnosis FROM incidents WHERE playbook='unknown'")
    assert diag and "smallH" in diag[-1][0], diag


def test_budget_cap_only_when_the_cap_file_sets_one():
    # Spec change by Gabriel 2026-12-15 ("NO CAP BUT AS LESS AS POSSIBLE"): default no cap, every call ledgered; CLAUDE_CAP file restores a cap.
    im, d = mk()
    assert all(im.budget_take("claude", "test") for _ in range(7))
    im, d = mk()
    open(os.path.join(d, "CLAUDE_CAP"), "w").write("5")
    got = [im.budget_take("claude", "test") for _ in range(7)]
    assert got == [True] * 5 + [False] * 2, got
    assert rows(d, "SELECT count(*) FROM budget_ledger WHERE kind='claude'")[0][0] == 5


def test_repair_request_from_frankenstein_is_stored_as_same_entity():
    im, d = mk()
    rid = im.report_fault("chat answers stall", evidence="mgchat 3x timeout", priority=2, worker="frankenstein")
    r = rows(d, "SELECT entity, worker, symptom, state FROM repair_requests WHERE id=%d" % rid)[0]
    assert r == ("mg-immune", "frankenstein", "chat answers stall", "open"), r


def test_status_is_json_with_mode_and_counts():
    im, d = mk()
    im.tick(FakeEnv({"bridge_failures": 1}))
    s = im.status()
    json.dumps(s)
    assert s["mode"] == "shadow" and s["incidents_open"] >= 1 and "playbooks" in s, s


if __name__ == "__main__":
    res, rc = {}, 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); res[name[5:]] = ["PASS", ""]
            except Exception:
                rc = 1; res[name[5:]] = ["FAIL", traceback.format_exc()[-700:]]
    print(json.dumps(res, indent=1)); sys.exit(rc)
