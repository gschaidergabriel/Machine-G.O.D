import os, sys, tempfile, unittest, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["MG_TIEFE_DIR"] = tempfile.mkdtemp()
import mgd_tiefe as T

def db():
    c = T.connect(os.path.join(tempfile.mkdtemp(), "t.db"))
    c.execute("CREATE TABLE durable_memory(memory_id TEXT PRIMARY KEY,kind TEXT,subject TEXT,value TEXT,source_turn_id TEXT,user_id TEXT,ts REAL,provenance TEXT)")
    return c

class Wege(unittest.TestCase):
    def test_weak_path_gains_more_and_decays(self):
        c = db(); T.befahren(c, [("a", "b", "x")], "session:u")
        g1 = c.execute("SELECT guete FROM mg_weg").fetchone()[0]; T.befahren(c, [("a", "b", "x")], "session:u")
        g2 = c.execute("SELECT guete FROM mg_weg").fetchone()[0]
        self.assertAlmostEqual(g1, 0.12); self.assertLess(g2 - g1, 0.12)       # diminishing gain
        T.verfallen(c); self.assertAlmostEqual(c.execute("SELECT guete FROM mg_weg").fetchone()[0], g2 * 0.94)
    def test_tunnel_needs_three_real_sessions(self):
        c = db()
        for s in ["diag", "unbekannt", "latenzmessung"] * 8: T.befahren(c, [("a", "b", "x")], s)
        self.assertEqual(c.execute("SELECT tunnel FROM mg_weg").fetchone()[0], 0)   # labels are not independent
        for s in ["session:a", "session:b", "session:c"]:
            for _ in range(4): T.befahren(c, [("a", "b", "x")], s)
        self.assertEqual(c.execute("SELECT tunnel FROM mg_weg").fetchone()[0], 1)
    def test_pruefung_honest(self):
        c = db(); self.assertIn("zu wenige", T.pruefung(c)["urteil"])
        for i in range(12): T.befahren(c, [("a%d" % i, "b", "x")], "session:u")
        self.assertTrue(T.pruefung(c)["urteil"].startswith("GLEICHVERTEILT"))     # all equal -> says so
        for _ in range(30): T.befahren(c, [("a0", "b", "x")], "session:u")
        c.execute("UPDATE mg_weg SET guete=0.02 WHERE von!='a0'"); self.assertTrue(T.pruefung(c)["urteil"].startswith("HIERARCHIE"))

class Eintritt(unittest.TestCase):
    def test_capital_moves_with_reward(self):
        c = db(); T.credit(c, ["cue:x"], 1.0); up = c.execute("SELECT capital FROM mg_eintritt").fetchone()[0]
        T.credit(c, ["cue:y"], -1.0); dn = c.execute("SELECT capital FROM mg_eintritt WHERE entry_key='cue:y'").fetchone()[0]
        self.assertGreater(up, 0); self.assertLess(dn, 0)
    def test_retrieval_prefers_credited_entry(self):
        c = db()
        for i, v in enumerate(["alpha beta gamma path", "alpha beta gamma route"]):
            c.execute("INSERT INTO durable_memory VALUES(?,?,?,?,NULL,NULL,?,?)", ("m%d" % i, "fact", "s", v, 1.0, "t"))
        first = T.retrieve(c, "alpha gamma", 2); self.assertEqual(len(first), 2)
        T.credit(c, [k for k in first[1][3] if k.startswith("cue:")] * 1, 1.0)    # credit keys shared by both...
        c.execute("INSERT INTO mg_eintritt VALUES('cue:'||'zzz',0,0,0,0)")
        # credit only the lower-ranked item's unique cue
        low = first[1]; uniq = [k for k in low[3] if k not in first[0][3]]
        for _ in range(20): T.credit(c, uniq or low[3], 1.0)
        self.assertEqual(T.retrieve(c, "alpha gamma", 2)[0][0], low[0]) if uniq else None

class Denken(unittest.TestCase):
    def test_money_fitness_zero(self):
        self.assertEqual(T.fitness("buy bitcoin on binance now please", "note", "x", []), 0.0)
    def test_shadow_no_reflect_and_recurrence(self):
        c = db(); c.execute("INSERT INTO durable_memory VALUES('m1','fact','path memory','the path hierarchy keeps strong entry points',NULL,NULL,1.0,'t')"); c.commit()
        out = json.dumps({"text": "the path hierarchy and entry points deserve a closer look at memory", "kind": "plan", "action": "recall", "arg": ""})
        r = T.generation(c, ask=lambda p, *a, **k: out)
        self.assertEqual(r["mode"], "shadow")
        self.assertEqual(c.execute("SELECT COUNT(*) FROM mg_gedanke WHERE state='queued'").fetchone()[0], 1)  # recall result re-enters
        T.generation(c, ask=lambda p, *a, **k: "")                                                          # consumed next generation
        self.assertEqual(c.execute("SELECT COUNT(*) FROM mg_gedanke WHERE state='consumed'").fetchone()[0], 1)
        self.assertGreaterEqual(c.execute("SELECT COUNT(*) FROM mg_eintritt").fetchone()[0], 1)             # entry keys got credit
    def test_active_reflect_runs(self):
        c = db(); open(os.path.join(T.STATE_DIR, "ACTIVE"), "w").close()
        try:
            tid = T.add_thought(c, 1, {"text": "why is it so", "kind": "x", "action": "reflect", "f": .6}, "winner")
            T.act(c, tid, {"text": "why", "action": "reflect"}, 1, False, ask=lambda p, m, n: "deeper")
            self.assertEqual(c.execute("SELECT src FROM mg_gedanke WHERE state='queued'").fetchone()[0], "reflect")
        finally: os.remove(os.path.join(T.STATE_DIR, "ACTIVE"))
if __name__ == "__main__": unittest.main()
