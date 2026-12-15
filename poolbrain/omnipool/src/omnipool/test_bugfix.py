"""Regression tests for the 2026-12-01 omnipool bug fixes (fd leak, stable ranking, stub provider, cached ranking, breaker).
Run in their own process (core reads OMNIPOOL_HOME at import), e.g.:  PYTHONPATH=bin/API-OMNI-BRAIN.pyz python3 -m unittest omnipool.test_bugfix"""
import os
import sys
import tempfile
import threading
import time
import unittest

_TMP = tempfile.mkdtemp(prefix="omnipool-test-")
os.environ["OMNIPOOL_HOME"] = _TMP
os.environ["OMNIPOOL_STATE"] = os.path.join(_TMP, "state")

from omnipool import core, gehirn  # noqa: E402

if core.DATA != _TMP:
    raise unittest.SkipTest("omnipool.core was imported before OMNIPOOL_HOME was set; run this file in its own process")


def nfd():
    return len(os.listdir("/proc/self/fd"))


class DbLeak(unittest.TestCase):
    def test_close_thread_dbs_frees_fds(self):
        before = nfd()
        for _ in range(40):
            core.db().execute("SELECT 1").fetchone()
        self.assertGreater(nfd(), before + 30)              # the leak this fixes: connections are not freed by refcount (python 3.14)
        self.assertEqual(core.close_thread_dbs(), 40)
        self.assertLessEqual(nfd(), before + 2)

    def test_dead_thread_connections_are_reaped(self):
        before = nfd()
        t = threading.Thread(target=lambda: [core.db() for _ in range(10)])
        t.start()
        t.join()
        core.db()                                           # the next db() closes what the dead thread left
        core.close_thread_dbs()
        self.assertLessEqual(nfd(), before + 2)


def seed(c):
    c.execute("INSERT OR REPLACE INTO modell(provider, model, status, gone, n_try) VALUES(?,?,?,0,5)", ("nvidia", "a", "ok"))
    c.execute("INSERT OR REPLACE INTO modell(provider, model, status, gone, n_try) VALUES(?,?,?,0,5)", ("nvidia", "b", "ok"))
    c.execute("INSERT OR REPLACE INTO modell(provider, model, status, gone, n_try) VALUES(?,?,?,0,5)", ("nvidia", "c", "fehler"))
    c.execute("INSERT OR REPLACE INTO modell(provider, model, status, gone, n_try) VALUES(?,?,?,0,5)", ("t", "stub", "ok"))
    for p, m, ok, n in (("nvidia", "a", 9, 10), ("nvidia", "b", 5, 10), ("nvidia", "c", 10, 10), ("t", "stub", 10, 10)):
        c.execute("INSERT OR REPLACE INTO klasse(provider, model, klasse, ok_n, n, lat_sum, last_ts) VALUES(?,?,?,?,?,?,?)", (p, m, "code", ok, n, n * 2.0, time.time()))
    c.commit()


class Ranking(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        c = core.db()
        seed(c)

    def test_stable_best_first_and_no_stub(self):
        c = core.db()
        firsts = {gehirn.waehle_fuer(c, "code")["rang"][0]["model"] for _ in range(30)}
        core.close_thread_dbs()
        self.assertEqual(firsts, {"a"})
        r = gehirn.waehle_fuer(core.db(), "code")
        core.close_thread_dbs()
        self.assertNotIn("t", {x["provider"] for x in r["rang"] + r["fehler"]})
        self.assertEqual([x["model"] for x in r["fehler"]], ["c"])      # failed-probe model is listed apart, not in the rank
        self.assertFalse(r["explore"])
        self.assertFalse(r["cached"])

    def test_old_behaviour_on_request(self):
        c = core.db()
        r = gehirn.waehle_fuer(c, "code", mit_fehlern=True)
        core.close_thread_dbs()
        self.assertEqual(r["rang"][-1]["model"], "c")                   # failed-probe models last, as before
        self.assertEqual(r["fehler"], [])

    def test_cached_ranking_when_live_computation_fails(self):
        c = core.db()
        good = gehirn.waehle_fuer(c, "code")
        core.close_thread_dbs()

        class Broken:
            def execute(self, *a, **k):
                raise RuntimeError("database is locked")
        r = gehirn.waehle_fuer(Broken(), "code")
        self.assertTrue(r["cached"])
        self.assertEqual(r["rang"], good["rang"])
        with self.assertRaises(RuntimeError):                            # nothing cached for this request -> the error stays visible
            gehirn.waehle_fuer(Broken(), "json")


class Breaker(unittest.TestCase):
    def test_escalates_persists_and_resets(self):
        gehirn.BREAKER.clear()
        for _ in range(8):
            gehirn.bremse("nvidia", "x", 0)
        b = gehirn.BREAKER[("nvidia", "x")]
        self.assertGreater(b["bis"] - time.time(), 600)                 # 8 failures in a row: 1 h, not 10 min
        gehirn.BREAKER.clear()
        gehirn._bremse_laden()
        self.assertIn(("nvidia", "x"), gehirn.BREAKER)                  # survives a restart
        gehirn.gut("nvidia", "x")
        self.assertNotIn(("nvidia", "x"), gehirn.BREAKER)
        gehirn.BREAKER.clear()
        gehirn._bremse_laden()
        self.assertNotIn(("nvidia", "x"), gehirn.BREAKER)


class Settings(unittest.TestCase):
    def test_emfile_does_not_regenerate_app_key(self):
        first = core.settings()                                          # creates settings.json with an app key
        before = open(core.SETTINGS).read()

        def emfile(*a, **k):
            raise OSError(24, "Too many open files")
        core.open = emfile                                               # shadows the builtin inside core only
        try:
            again = core.settings()
        finally:
            del core.open
        self.assertEqual(again["app_key"], first["app_key"])
        self.assertEqual(open(core.SETTINGS).read(), before)             # nothing was rewritten


if __name__ == "__main__":
    unittest.main()
