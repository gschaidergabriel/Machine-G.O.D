import os
import tempfile
import time
import unittest

os.environ["OMNIPOOL_HOME"] = tempfile.mkdtemp()
from omnipool import core, schluesselwart as W  # noqa: E402

TOK = {"nv": ["tokA" * 5, "tokB" * 5, "tokA" * 5, "tokC" * 5]}      # slot 1 and 3 hold the same value


class T(unittest.TestCase):
    def setUp(self):
        W.KEYS.clear(); W.MODELREST.clear(); W.INFLIGHT.clear(); W._geladen[0] = True
        core.tokens_of = lambda p: list(TOK.get(p, []))
        W.AUS = "/nonexistent/WART_AUS"

    def test_duplicates_count_once(self):
        self.assertEqual(len(W.distinct("nv")), 3)

    def test_rotation_spreads_and_skips_rest(self):
        seen = {}
        for _ in range(30):
            t = W.select("nv", "m1")
            with W.benutzt(t):
                seen[t] = seen.get(t, 0) + 1
        self.assertEqual(len(seen), 3)
        W.merke(core.tokens_of("nv")[1], "nv", "m1", 401)             # key B dead
        for _ in range(20):
            self.assertNotEqual(W.select("nv", "m1"), core.tokens_of("nv")[1])

    def test_429_backoff_and_model_scope(self):
        a = core.tokens_of("nv")[0]
        W.select("nv", "m1")
        W.merke(a, "nv", "m1", 429, "rate limited")
        self.assertGreater(W.MODELREST[(core.token_hash(a), "m1")], time.time())
        self.assertEqual(W.KEYS[core.token_hash(a)]["rest"], 0.0)       # one model limited: key still serves other models
        W.merke(a, "nv", "m2", 429, "rate limited")                      # second model within a minute: whole key rests
        self.assertGreater(W.KEYS[core.token_hash(a)]["rest"], time.time())
        W.merke(core.tokens_of("nv")[3], "nv", "m1", 429, "You exceeded your daily quota")
        self.assertGreater(W.KEYS[core.token_hash(core.tokens_of("nv")[3])]["rest"], time.time() + 1800)

    def test_all_rest_returns_none(self):
        for t in W.distinct("nv"):
            W.merke(t, "nv", "m", 403)
        self.assertIsNone(W.select("nv", "m"))

    def test_persist_and_status_has_no_values(self):
        a = core.tokens_of("nv")[0]
        W.select("nv", "m1"); W.merke(a, "nv", "m1", 403); W.sichern(True)
        W.KEYS.clear(); W._geladen[0] = False; W._laden()
        self.assertGreater(W.KEYS[core.token_hash(a)]["rest"], time.time())
        s = str(W.status())
        for t in TOK["nv"]:
            self.assertNotIn(t, s)

    def test_keeper_probe_revives_and_ai_verdict_is_clamped(self):
        core.TC.FREE = ["nv"]; core.chat_url = lambda p: "http://x/v1/chat/completions"
        a = core.tokens_of("nv")[0]; h = core.token_hash(a)
        W.merke(a, "nv", "m", 401)
        W.KEYS[h]["sondiert"] = time.time() - 700
        W.sondiere = lambda p, t: 200
        c = core.db()
        notes = W.zyklus(c, None)
        self.assertEqual(W.KEYS[h]["rest"], 0.0)
        self.assertTrue(any("revived" in n for n in notes))
        for t in W.distinct("nv"):                                       # all rest -> AI is consulted, answer is clamped to 1800 s
            W.merke(t, "nv", "m", 429, "slow down"); W.merke(t, "nv", "m2", 429, "slow down")
            W.KEYS[core.token_hash(t)]["sondiert"] = time.time()
        W._ai_log.clear()
        ask = lambda b, k: ('[{"h8": "%s", "action": "rest", "rest_s": 99999}, {"h8": "deadbeef", "action": "rest", "rest_s": 5}]' % h, "m")
        W.zyklus(c, ask)
        self.assertLessEqual(W.KEYS[h]["rest"], time.time() + 1801)


if __name__ == "__main__":
    unittest.main()
