#!/usr/bin/env python3
"""Acceptance for wiring the P3 ladder into loop() in host/mgd_immune_host.py. Written before the code; never edited to pass.
loop(immune, env, ticks, interval, fixer=..., retry_after=...) escalates open repair_requests each tick. Claude is used as little as possible:
a request that failed is not retried before retry_after seconds; shadow mode plans once and calls no fixer; a crashing fixer never kills the loop."""
import json, os, sqlite3, sys, tempfile, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_immune_host as H  # noqa: E402


class QuietEnv:
    def probe(self):
        return {"vm_alive": True, "gui_ok": True, "journal_dirty": [], "brain_counts": {}, "selftest_disk_full": False, "bridge_init_failed": False, "unknown_signs": []}

    def run(self, action):
        return True

    def ask(self, prompt):
        return ""


class Fixer:
    def __init__(self, good=(), boom=False):
        self.good, self.boom, self.calls, self.cleaned = set(good), boom, [], 0

    def attempt(self, step, request):
        if self.boom:
            raise RuntimeError("worker crashed")
        self.calls.append(step)
        return {"step": step} if step in self.good else None

    def gate(self, fix):
        return True

    def deploy(self, fix):
        return {"rollback": "rb"}

    def check(self, request):
        return True

    def rollback(self, handle):
        pass

    def cleanup(self):
        self.cleaned += 1


def mk(armed=True):
    d = tempfile.mkdtemp()
    if armed:
        open(os.path.join(d, "ARMED"), "w").close()
    im = H.Immune(d)
    return im, d, im.report_fault("okulus endpoint 500", evidence="3x", priority=2)


def q(d, sql):
    c = sqlite3.connect(os.path.join(d, "unified.db"))
    try:
        return c.execute(sql).fetchall()
    finally:
        c.close()


def test_loop_escalates_an_open_request_until_closed():
    im, d, rid = mk()
    fx = Fixer(good={"pool_code"})
    H.loop(im, QuietEnv(), ticks=2, interval=0, fixer=fx)
    assert q(d, "SELECT state FROM repair_requests WHERE id=%d" % rid) == [("closed",)]
    assert fx.calls == ["smallh", "pool_code"], fx.calls            # second tick: closed, not escalated again
    assert fx.cleaned >= 1


def test_failed_request_is_not_retried_before_retry_after():
    im, d, rid = mk()
    fx = Fixer(good=())
    H.loop(im, QuietEnv(), ticks=3, interval=0, fixer=fx, retry_after=3600)
    assert fx.calls == ["smallh", "pool_code", "claude"], fx.calls    # one ladder run, not three
    assert q(d, "SELECT count(*) FROM budget_ledger WHERE kind='claude'")[0][0] == 1


def test_failed_request_is_retried_after_retry_after():
    im, d, rid = mk()
    fx = Fixer(good=())
    H.loop(im, QuietEnv(), ticks=2, interval=0, fixer=fx, retry_after=0)
    assert fx.calls.count("smallh") == 2, fx.calls


def test_shadow_plans_once_and_calls_no_fixer():
    im, d, rid = mk(armed=False)
    fx = Fixer(good={"smallh"})
    H.loop(im, QuietEnv(), ticks=4, interval=0, fixer=fx)
    assert fx.calls == []
    n = q(d, "SELECT count(*) FROM incidents WHERE playbook='request:%d' AND state='planned'" % rid)[0][0]
    assert n <= 1, n


def test_crashing_fixer_does_not_kill_the_loop():
    im, d, rid = mk()
    H.loop(im, QuietEnv(), ticks=2, interval=0, fixer=Fixer(boom=True))
    assert q(d, "SELECT state FROM repair_requests WHERE id=%d" % rid) == [("open",)]


def test_loop_without_fixer_is_unchanged():
    im, d, rid = mk()
    H.loop(im, QuietEnv(), ticks=1, interval=0)
    assert q(d, "SELECT state FROM repair_requests WHERE id=%d" % rid) == [("open",)]


if __name__ == "__main__":
    res, rc = {}, 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); res[name[5:]] = ["PASS", ""]
            except Exception:
                rc = 1; res[name[5:]] = ["FAIL", traceback.format_exc()[-700:]]
    print(json.dumps(res, indent=1)); print("IMMUNE_LOOP_OK" if rc == 0 else "IMMUNE_LOOP_FAIL"); sys.exit(rc)
