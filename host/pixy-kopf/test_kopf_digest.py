"""tests for kopf_digest.py: synthetic kopf.db + blick/protokoll.jsonl in a temp dir, no daemon, no camera; stdlib unittest"""
import datetime
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kopf_digest as kd  # noqa: E402

SCHEMA = """
CREATE TABLE person(id INTEGER PRIMARY KEY, kind TEXT, label TEXT, name TEXT, profile_id INTEGER, created REAL, last_seen REAL, n_face INT DEFAULT 0, n_stimme INT DEFAULT 0, note TEXT);
CREATE TABLE facevec(id INTEGER PRIMARY KEY, person_id INT, ts REAL, vec BLOB, yaw REAL, qual REAL, quelle TEXT, geschuetzt INT DEFAULT 0);
CREATE TABLE stimmlink(rself_name TEXT PRIMARY KEY, rself_id INT, person_id INT, ja INT DEFAULT 0, nein INT DEFAULT 0, ts REAL, status TEXT DEFAULT 'offen');
CREATE TABLE stimmvote(id INTEGER PRIMARY KEY, utt_id INT UNIQUE, ts REAL, rself_name TEXT, person_id INT, art TEXT);
CREATE TABLE profilzuordnung(person_id INTEGER PRIMARY KEY, profile_id INT, profil_name TEXT, quelle TEXT, ts REAL);
CREATE TABLE ereignis(id INTEGER PRIMARY KEY, ts REAL, art TEXT, person_id INT, text TEXT);
"""
VEC = bytes(range(256)) * 2   # a fake face vector: must never show up in any output


def um(tag, h, m=0):
    """local epoch of tag (date) at h:m"""
    return datetime.datetime.combine(tag, datetime.time(h, m)).timestamp()


class DigestTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / "pixy-kopf"
        (self.data / "blick").mkdir(parents=True)
        self.out = Path(self.tmp.name) / "mind"
        self.heute = datetime.date(2026, 12, 22)
        self.jetzt = um(self.heute, 21, 30)
        c = sqlite3.connect(self.data / "kopf.db")
        c.executescript(SCHEMA)
        t0 = um(self.heute, 8)
        c.execute("INSERT INTO person VALUES(1,'owner','Andreas','Andreas',NULL,?,?,0,0,NULL)", (t0 - 7 * 86400, self.jetzt))
        c.execute("INSERT INTO person VALUES(2,'auto','Person unbekannt 1',NULL,NULL,?,?,0,0,NULL)", (t0 - 86400, um(self.heute, 15, 10)))
        c.execute("INSERT INTO person VALUES(3,'auto','Person unbekannt 2',NULL,NULL,?,?,0,0,NULL)", (um(self.heute, 16), um(self.heute, 16, 5)))
        c.execute("INSERT INTO person VALUES(4,'auto','Person unbekannt 3',NULL,NULL,?,?,0,0,NULL)", (t0 - 3 * 86400, t0 - 3 * 86400))   # not seen today
        # Andreas: 08:00-12:00 every 10 min, 14:00-18:00 every 10 min, today; and on 6 earlier days at 09-11 and 15-17
        for h in list(range(8, 12)) + list(range(14, 18)):
            for m in range(0, 60, 10):
                c.execute("INSERT INTO facevec(person_id,ts,vec,quelle) VALUES(1,?,?,'passiv')", (um(self.heute, h, m), VEC))
        for d in range(1, 7):
            tag = self.heute - datetime.timedelta(days=d)
            for h in (9, 10, 15, 16):
                c.execute("INSERT INTO facevec(person_id,ts,vec,quelle) VALUES(1,?,?,'passiv')", (um(tag, h, 30), VEC))
        # Andreas speaks 15:00-15:14 each minute; Person unbekannt 1 is seen 15:00-15:10 and speaks 15:02-15:08 -> a conversation
        for m in range(0, 15):
            c.execute("INSERT INTO stimmvote(utt_id,ts,rself_name,person_id,art) VALUES(?,?,'andreas',1,'mund')", (1000 + m, um(self.heute, 15, m)))
        for m in range(0, 11, 2):
            c.execute("INSERT INTO facevec(person_id,ts,vec,quelle) VALUES(2,?,?,'passiv')", (um(self.heute, 15, m), VEC))
        for m in range(2, 9, 2):
            c.execute("INSERT INTO ereignis(ts,art,person_id,text) VALUES(?,'stimme',2,'Stimme passt zu Gesicht')", (um(self.heute, 15, m),))
        # Person unbekannt 2 is new today at 16:00 (one face), says nothing
        c.execute("INSERT INTO ereignis(ts,art,person_id,text) VALUES(?,'neu',3,'neue Person angelegt')", (um(self.heute, 16),))
        c.execute("INSERT INTO facevec(person_id,ts,vec,quelle) VALUES(3,?,?,'auto')", (um(self.heute, 16), VEC))
        c.commit()
        c.close()
        # gaze protocol: an old line before the window, a corrupt line, then today's decisions
        zeilen = [json.dumps({"t": um(self.heute - datetime.timedelta(days=9), 12), "grund": "nachsehen", "ziel": {"pan": 0.0, "tilt": 0.0}, "ausloeser": "takt", "dwell": 3.0}),
                  "{kaputt"]
        for i in range(100):
            zeilen.append(json.dumps({"t": um(self.heute, 9) + i * 60, "zeit": "x", "absicht": "nachsehen", "grund": "nachsehen", "ausloeser": "takt",
                                      "dwell": 4.0, "ziel": {"pan": -30.0 + i * 0.5, "tilt": 5.0}}))
        for i in range(10):
            zeilen.append(json.dumps({"t": um(self.heute, 15, i), "absicht": "zum Gespraechspartner", "grund": "Gespraechspartner", "ausloeser": "stimme",
                                      "dwell": 20.0, "ziel": {"track": 7, "person_id": 2}}))
        for i in range(5):
            zeilen.append(json.dumps({"t": um(self.heute, 16, i), "absicht": "Pause", "grund": "Pause", "ausloeser": "muede", "dwell": 60.0, "ziel": {"pan": 0.0, "tilt": 0.0}}))
        zeilen.append(json.dumps({"t": um(self.heute, 17), "absicht": "Video", "grund": "Video auf Schirm 2", "ausloeser": "retina", "dwell": 30.0, "ziel": {"schirm": 2, "text": "Video"}}))
        zeilen.append(json.dumps({"t": um(self.heute, 10, 30), "absicht": "zu Andreas", "grund": "nachsehen", "ausloeser": "takt", "dwell": 5.0, "ziel": {"track": 1, "person_id": 1}}))
        (self.data / "blick" / "protokoll.jsonl").write_text("\n".join(zeilen) + "\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_sitzungen_minuten_bereiche(self):
        self.assertEqual(kd.sitzungen([10, 20, 30, 5000, 5010]), [(10, 30), (5000, 5010)])
        self.assertEqual(kd.minuten([(0, 1800), (5000, 5000)]), 31)
        self.assertEqual(kd.bereiche([8, 9, 10, 11, 14, 15]), "08-12, 14-16 Uhr")
        self.assertEqual(kd.bereiche([]), "")
        self.assertEqual(kd.bereiche([23]), "23-24 Uhr")

    def test_protokoll_rueckwaerts_mit_fenster_und_kaputter_zeile(self):
        p = self.data / "blick" / "protokoll.jsonl"
        rec = kd.lade_protokoll(str(p), um(self.heute, 0))
        self.assertEqual(len(rec), 117, "old line and corrupt line are left out")
        self.assertEqual(rec[0]["t"], um(self.heute, 9), "chronological order restored")
        self.assertTrue(all(r["t"] >= um(self.heute, 0) for r in rec))
        self.assertEqual(len(kd.lade_protokoll(str(p), um(self.heute - datetime.timedelta(days=30), 0))), 118)
        self.assertEqual(kd.lade_protokoll(str(p), 1e12), [])
        self.assertEqual(kd.lade_protokoll(str(p) + ".fehlt", 0), [])
        # small blocks force several backwards reads
        self.assertEqual(len(kd.lade_protokoll(str(p), um(self.heute, 0), block=200)), 117)

    def test_digest_synthetisch(self):
        d = kd.digest(str(self.data), self.jetzt, 24, "test")
        self.assertEqual(d["tag"], "2026-12-22")
        self.assertEqual(d["owner"], "Andreas")
        namen = {r["bezeichnung"]: r for r in d["personen"]}
        self.assertEqual(list(namen)[0], "Andreas", "the owner comes first")
        self.assertNotIn("Person unbekannt 3", namen, "not seen in the window")
        a = namen["Andreas"]
        self.assertEqual(a["minuten"], 460, "08:00-11:50 + 14:00-17:50")
        self.assertEqual((a["von"], a["bis"]), ("08:00", "17:50"))
        self.assertEqual(len(a["sitzungen"]), 2, "08-12 and 14-18")
        self.assertEqual(a["sprach_min"], 15)
        p1 = namen["Person unbekannt 1"]
        self.assertEqual(p1["minuten"], 10)
        self.assertEqual(p1["sprach_min"], 4)
        self.assertFalse(p1["benannt"])
        self.assertFalse(p1["neu"])
        self.assertTrue(namen["Person unbekannt 2"]["neu"])
        self.assertEqual(d["neu"], ["Person unbekannt 2"])
        self.assertEqual(d["unbenannt"], ["Person unbekannt 1", "Person unbekannt 2"])
        self.assertEqual(d["gespraeche"], [["Andreas", "Person unbekannt 1", 2]], "15:00-15:14 overlaps two 5-minute windows")
        self.assertEqual(d["tisch_stunden"], [9, 10, 15, 16], "hours seen on >= half of the 7 days")
        self.assertEqual(d["tisch_basis_tage"], 7)
        b = d["blick"]
        self.assertEqual(b["entscheidungen"], 117)
        self.assertEqual(b["grund"]["nachsehen"], 101)
        self.assertEqual(b["grund"]["Pause"], 5)
        self.assertEqual(b["ziele"]["person"], 11)
        self.assertEqual(b["ziele"]["schirm 2"], 1)
        self.assertEqual(b["ziele"]["pause"], 5)
        self.assertEqual(b["ziele"]["position"], 100)
        self.assertEqual(b["dwell_min"]["pause"], 5)
        self.assertEqual(b["personen_verfolgt"], {2: 10, 1: 1})
        self.assertEqual(b["pan"], [-30, 20])
        k = d["kurz"]
        self.assertLessEqual(len(k), kd.KURZ_MAX)
        for s in ("Andreas", "Person unbekannt 1", "Ohne Namen", "frag Andreas", "am Tisch meist 09-11, 15-17 Uhr", "Blick: 117 Entscheidungen", "Gespraeche: Andreas mit Person unbekannt 1 (2 Fenster)"):
            self.assertIn(s, k)
        md = d["md"]
        self.assertTrue(md.startswith("# Kopf-Digest 2026-12-22\n"))
        for s in ("## Wer war da", "## Wer sprach mit wem", "## Neu oder ohne Namen", "## Andreas am Tisch", "## Wohin der Kopf schaute", "NEU in diesem Fenster", "(ohne Namen)", k):
            self.assertIn(s, md)

    def test_kein_bild_kein_vektor_in_der_ausgabe(self):
        d = kd.digest(str(self.data), self.jetzt, 24, "test")
        md, js = kd.schreibe(str(self.out), d)
        text = Path(md).read_text() + Path(js).read_text()
        self.assertNotIn("vec", text.lower().replace("verfolgt", ""))
        self.assertNotIn("Stimme passt zu Gesicht", text, "event texts stay in the db")
        import base64
        self.assertNotIn(base64.b64encode(VEC[:48]).decode()[:20], text)
        self.assertNotIn("data:image", text)
        self.assertLess(len(Path(md).read_text()), 6000)

    def test_schreibe_letzter_lauf_und_auto(self):
        self.assertIsNone(kd.letzter_lauf(str(self.out)))
        d = kd.digest(str(self.data), self.jetzt, 24, "timer")
        kd.schreibe(str(self.out), d)
        kd.schreibe(str(self.out), d)
        self.assertEqual(len((self.out / "kopf_digest.jsonl").read_text().splitlines()), 2, "one line per run")
        self.assertEqual(kd.letzter_lauf(str(self.out)), round(self.jetzt, 1))
        self.assertEqual(json.loads((self.out / "kopf_digest.jsonl").read_text().splitlines()[-1])["quelle"], "timer")
        self.assertNotIn("md", json.loads((self.out / "kopf_digest.jsonl").read_text().splitlines()[-1]))
        mk = lambda h, m=0: datetime.datetime.combine(self.heute, datetime.time(h, m))  # noqa: E731
        self.assertTrue(kd.quiet_now(mk(23)) and kd.quiet_now(mk(6, 59)) and not kd.quiet_now(mk(7)) and not kd.quiet_now(mk(21, 59)))
        self.assertIn("quiet hours", kd.auto_grund(str(self.out), mk(23)))
        self.assertIn("younger than", kd.auto_grund(str(self.out), mk(21, 30) + datetime.timedelta(hours=10)), "07:30 next day: last digest 10 h old -> skip")
        self.assertIsNone(kd.auto_grund(str(self.out), mk(21, 45)), "the 21 h slot always runs")
        self.assertIsNone(kd.auto_grund(str(self.out), mk(21, 30) + datetime.timedelta(hours=34)), "catch-up when the last digest is stale")
        (self.out / "kopf_digest.off").touch()
        self.assertIn("off", kd.auto_grund(str(self.out), mk(21, 45)))

    def test_main_cli_json_und_dateien(self):
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = kd.main(["--data", str(self.data), "--out", str(self.out), "--jetzt", str(self.jetzt), "--json"])
        self.assertEqual(rc, 0)
        o = json.loads(buf.getvalue())
        self.assertEqual(sorted(k for k in ("tag", "personen", "blick", "kurz", "gespraeche", "tisch_stunden") if k in o), ["blick", "gespraeche", "kurz", "personen", "tag", "tisch_stunden"])
        self.assertNotIn("md", o)
        self.assertEqual(o["quelle"], "manuell")
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["kopf_digest.jsonl", "kopf_digest.md"])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = kd.main(["--data", str(self.data), "--out", str(self.out), "--jetzt", str(self.jetzt), "--auto", "--force"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(buf.getvalue())["tag"], "2026-12-22")
        self.assertEqual(json.loads((self.out / "kopf_digest.jsonl").read_text().splitlines()[-1])["quelle"], "timer")

    def test_auto_skip_schreibt_nichts(self):
        import io, contextlib
        (self.out).mkdir()
        (self.out / "kopf_digest.off").touch()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = kd.main(["--data", str(self.data), "--out", str(self.out), "--auto"])
        self.assertEqual(rc, 0)
        self.assertIn("skipped", json.loads(buf.getvalue()))
        self.assertFalse((self.out / "kopf_digest.md").exists())

    def test_leere_stores(self):
        leer = Path(self.tmp.name) / "leer"
        leer.mkdir()
        d = kd.digest(str(leer), self.jetzt, 24, "test")
        self.assertEqual(d["personen"], [])
        self.assertEqual(d["gespraeche"], [])
        self.assertEqual(d["tisch_stunden"], [])
        self.assertEqual(d["blick"]["entscheidungen"], 0)
        self.assertIn("Niemand gesehen", d["kurz"])
        self.assertIn("kein Protokoll", d["kurz"])
        self.assertIn("- niemand", d["md"])
        self.assertIn("noch kein Muster", d["md"])

    def test_kurz_wird_gekuerzt(self):
        d = kd.digest(str(self.data), self.jetzt, 24, "test")
        d["personen"] = d["personen"] + [dict(d["personen"][0], bezeichnung="Person mit sehr langem Namen Nummer %d" % i) for i in range(12)]
        d["unbenannt"] = ["Person unbekannt %d" % i for i in range(12)]
        k = kd.kurz(d)
        self.assertLessEqual(len(k), kd.KURZ_MAX)
        self.assertTrue(k.endswith("..."))
        self.assertIn("(+10 weitere)", k)


if __name__ == "__main__":
    unittest.main(verbosity=1)
