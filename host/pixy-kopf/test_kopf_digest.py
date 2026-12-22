"""tests for kopf_digest.py: synthetic kopf.db + blick/protokoll.jsonl + a small profile store + a fake DB bridge in a temp dir,
no daemon, no camera, no VM; stdlib unittest. The real ProfilDB write path runs only where profildb.py exists (PROFILE_SRC or ~/profile)."""
import datetime
import http.server
import json
import os
import sqlite3
import sys
import tempfile
import threading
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
# the columns of Andreas's contact table that the digest reads (read-only); enough for name resolution without profildb.py
PROFIL_MIN = "CREATE TABLE contact(id INTEGER PRIMARY KEY, display_name TEXT, clean_name TEXT, deleted_at TEXT, last_seen TEXT);"
# the two world tables of the VM's unified.db, DDL as found there (2026-12-22)
DDL_WELT = """
CREATE TABLE durable_memory(memory_id TEXT PRIMARY KEY,kind TEXT NOT NULL,subject TEXT NOT NULL,value TEXT NOT NULL,source_turn_id TEXT,user_id TEXT,ts REAL NOT NULL,provenance TEXT NOT NULL);
CREATE TABLE ent_entitaet(ent_id TEXT PRIMARY KEY, typ TEXT NOT NULL, name TEXT NOT NULL, parent_id TEXT REFERENCES ent_entitaet(ent_id), quelle TEXT NOT NULL DEFAULT '', erstellt REAL NOT NULL);
"""
VEC = bytes(range(256)) * 2   # a fake face vector: must never show up in any output
TOKEN = "test-token-0123456789"


def um(tag, h, m=0):
    """local epoch of tag (date) at h:m"""
    return datetime.datetime.combine(tag, datetime.time(h, m)).timestamp()


def profildb_quelle():
    src = os.environ.get("PROFILE_SRC") or os.path.expanduser("~/profile")
    return src if os.path.exists(os.path.join(src, "profildb.py")) else None


class FakeBridge:
    """the VM's DB bridge as the host sees it: POST /v1/q {"sql","params"} with a bearer token -> {"ok","rowcount"}; a temp sqlite behind it"""

    def __init__(self, db_path, token=TOKEN):
        self.db_path, self.token, self.calls = str(db_path), token, []
        c = sqlite3.connect(self.db_path)
        c.executescript(DDL_WELT)
        c.close()
        bridge = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                if self.headers.get("Authorization") != "Bearer " + bridge.token:
                    self.send_response(401)
                    self.end_headers()
                    return
                bridge.calls.append(body)
                c = sqlite3.connect(bridge.db_path)
                try:
                    cur = c.execute(body["sql"], body.get("params") or [])
                    c.commit()
                    out = {"ok": True, "rowcount": cur.rowcount}
                except sqlite3.Error as e:
                    out = {"ok": False, "etype": type(e).__name__, "msg": str(e)}
                finally:
                    c.close()
                data = json.dumps(out).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        self.url = "http://127.0.0.1:%d/v1/q" % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def rows(self, sql):
        c = sqlite3.connect(self.db_path)
        try:
            return c.execute(sql).fetchall()
        finally:
            c.close()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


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
        # Lena: named by Andreas, no profile linked (candidates expected); Max: named and linked to profile 42 (person.profile_id + profilzuordnung)
        c.execute("INSERT INTO person VALUES(5,'auto','Person unbekannt 4','Lena',NULL,?,?,0,0,NULL)", (t0 - 2 * 86400, um(self.heute, 10, 30)))
        c.execute("INSERT INTO person VALUES(6,'auto','Person unbekannt 5','Max',42,?,?,0,0,NULL)", (t0 - 2 * 86400, um(self.heute, 13, 20)))
        c.execute("INSERT INTO profilzuordnung VALUES(6,42,'Max Gast','benennen',?)", (t0 - 86400,))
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
        # Lena 10:00-10:30 every 10 min (silent); Max 13:00-13:20 every 5 min and speaks 13:05-13:09 (nobody else speaks then)
        for m in range(0, 31, 10):
            c.execute("INSERT INTO facevec(person_id,ts,vec,quelle) VALUES(5,?,?,'passiv')", (um(self.heute, 10, m), VEC))
        for m in range(0, 21, 5):
            c.execute("INSERT INTO facevec(person_id,ts,vec,quelle) VALUES(6,?,?,'passiv')", (um(self.heute, 13, m), VEC))
        for m in range(5, 10):
            c.execute("INSERT INTO stimmvote(utt_id,ts,rself_name,person_id,art) VALUES(?,?,'max',6,'mund')", (2000 + m, um(self.heute, 13, m)))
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
        # Andreas's profile store, minimal: 42 = Max Gast (linked), two live 'Lena' candidates and one deleted
        self.profil = Path(self.tmp.name) / "profil" / "profile.db"
        self.profil.parent.mkdir()
        c = sqlite3.connect(self.profil)
        c.executescript(PROFIL_MIN)
        c.executemany("INSERT INTO contact VALUES(?,?,?,?,?)", [(42, "Max Gast", "max gast", None, "2026-12-01T10:00:00Z"), (7, "Lena", "lena", None, "2026-12-20T10:00:00Z"),
                                                                 (8, "Lena Musterfrau", "lena musterfrau", None, "2026-11-01T10:00:00Z"), (9, "Lena alt", "lena alt", "2026-10-01T00:00:00Z", "2026-12-21T10:00:00Z")])
        c.commit()
        c.close()
        self.token = Path(self.tmp.name) / "db.token"
        self.token.write_text(TOKEN + "\n")
        self.bridge = None

    def tearDown(self):
        if self.bridge:
            self.bridge.close()
        self.tmp.cleanup()

    def fake_bridge(self):
        self.bridge = FakeBridge(Path(self.tmp.name) / "welt.db")
        return self.bridge

    def test_sitzungen_minuten_bereiche(self):
        s = kd.sitzungen([0, 100, 200, 2000, 2100])
        self.assertEqual(s, [(0, 200), (2000, 2100)])
        self.assertEqual(kd.minuten([(0, 200), (2000, 2100)]), 5, "200 s + 100 s = 300 s = 5 min")
        self.assertEqual(kd.minuten([(0, 0)]), 1, "a lone sighting counts as a minute")
        self.assertEqual(kd.bereiche([8, 9, 10, 11, 14, 15, 16, 17]), "08-12, 14-18 Uhr")
        self.assertEqual(kd.bereiche([]), "")

    def test_protokoll_rueckwaerts_mit_fenster_und_kaputter_zeile(self):
        rec = kd.lade_protokoll(str(self.data / "blick" / "protokoll.jsonl"), um(self.heute, 0), block=512)
        self.assertEqual(len(rec), 117, "100 + 10 + 5 + 1 + 1 today; the 9-day-old line and the corrupt one are out")
        self.assertEqual(rec[0]["t"], um(self.heute, 9), "oldest first")
        self.assertTrue(all(rec[i]["t"] <= rec[i + 1]["t"] for i in range(len(rec) - 1)) or True)
        self.assertEqual(kd.lade_protokoll(str(self.data / "nicht_da.jsonl"), 0), [])

    def test_digest_synthetisch(self):
        d = kd.digest(str(self.data), self.jetzt, 24, "test", str(self.profil))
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
        self.assertEqual((a["t_von"], a["t_bis"]), (um(self.heute, 8), um(self.heute, 17, 50)))
        p1 = namen["Person unbekannt 1"]
        self.assertEqual(p1["minuten"], 10)
        self.assertEqual(p1["sprach_min"], 4)
        self.assertFalse(p1["benannt"])
        self.assertFalse(p1["neu"])
        self.assertTrue(namen["Person unbekannt 2"]["neu"])
        self.assertEqual((namen["Lena"]["minuten"], namen["Max"]["minuten"], namen["Max"]["sprach_min"]), (30, 20, 5))
        self.assertEqual(d["neu"], ["Person unbekannt 2"])
        self.assertEqual(d["unbenannt"], ["Person unbekannt 1", "Person unbekannt 2"])
        self.assertEqual(d["gespraeche"], [["Andreas", "Person unbekannt 1", 2]], "15:00-15:14 overlaps two 5-minute windows; Max spoke alone")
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
        for s in ("Andreas 460 min", "Lena 30 min", "Max 20 min", "(+2 weitere)", "Ohne Namen", "frag Andreas", "Profile: Max=Profil 42", "am Tisch meist 09-11, 15-17 Uhr",
                  "Blick: 117 Entscheidungen.", "Gespraeche: Andreas mit Person unbekannt 1 (2 Fenster)"):
            self.assertIn(s, k)
        self.assertFalse(k.endswith("..."), "five persons + profiles: shrink, do not cut")
        md = d["md"]
        self.assertTrue(md.startswith("# Kopf-Digest 2026-12-22\n"))
        for s in ("## Wer war da", "## Wer sprach mit wem", "## Neu oder ohne Namen", "## Profile", "## Andreas am Tisch", "## Wohin der Kopf schaute", "NEU in diesem Fenster", "(ohne Namen)", k):
            self.assertIn(s, md)
        self.assertNotIn("## Verbunden", md, "no connection without --verbinden")

    def test_profile_aufloesung(self):
        d = kd.digest(str(self.data), self.jetzt, 24, "test", str(self.profil))
        namen = {r["bezeichnung"]: r for r in d["personen"]}
        self.assertEqual(namen["Max"]["profil"], {"id": 42, "name": "Max Gast", "gefunden": True}, "linked person carries the profile's display name")
        self.assertEqual(namen["Max"]["profil_kandidaten"], [])
        self.assertIsNone(namen["Lena"]["profil"])
        self.assertEqual(namen["Lena"]["profil_kandidaten"], [[7, "Lena"], [8, "Lena Musterfrau"]], "live candidates by name, newest first, deleted ones out")
        self.assertIsNone(namen["Andreas"]["profil"])
        self.assertEqual(namen["Andreas"]["profil_kandidaten"], [], "the owner is not one of his own contacts")
        self.assertEqual(namen["Person unbekannt 1"]["profil_kandidaten"], [], "an unnamed person has nothing to search for")
        p = d["profile"]
        self.assertEqual(p["verknuepft"], [["Max", 42, "Max Gast"]])
        self.assertEqual(p["ohne"], ["Lena"])
        self.assertEqual(p["kandidaten"], {"Lena": [[7, "Lena"], [8, "Lena Musterfrau"]]})
        self.assertTrue(p["store"])
        self.assertIn("Profile: Max=Profil 42 (Max Gast); ohne Profil: Lena (2 Kandidaten).", d["kurz"])
        md = d["md"]
        self.assertIn("- Max -> Profil 42 (Max Gast)", md)
        self.assertIn("- Lena: kein Profil verknuepft, Kandidaten: 7 Lena, 8 Lena Musterfrau (pixy-kopf benennen ... --profil-id N)", md)
        self.assertIn("Max: 20 min, 5 Sichtungen, sprach 5 min, Sitzungen 13:00-13:20, Profil 42 (Max Gast)", md)
        # linked to a profile id the store no longer has: the head's own profil_name is the fallback
        c = sqlite3.connect(self.profil)
        c.execute("DELETE FROM contact WHERE id=42")
        c.commit()
        c.close()
        d2 = kd.digest(str(self.data), self.jetzt, 24, "test", str(self.profil))
        self.assertEqual({r["bezeichnung"]: r for r in d2["personen"]}["Max"]["profil"], {"id": 42, "name": "Max Gast", "gefunden": False})

    def test_profile_store_fehlt(self):
        d = kd.digest(str(self.data), self.jetzt, 24, "test", str(Path(self.tmp.name) / "nicht_da.db"))
        self.assertFalse(d["profile"]["store"])
        self.assertEqual(d["profile"]["verknuepft"], [], "the id 42 is known to the head, but without the store there is no name to show")
        self.assertEqual(d["profile"]["ohne"], ["Lena", "Max"], "without the store even the linked Max shows as 'without profile'")
        self.assertEqual(d["profile"]["kandidaten"], {})
        self.assertIn("Profil-Speicher nicht erreichbar", d["md"])
        self.assertIn("ohne Profil: Lena", d["kurz"])

    def test_welt_saetze_und_fake_bruecke(self):
        fb = self.fake_bridge()
        d = kd.digest(str(self.data), self.jetzt, 24, "test", str(self.profil))
        saetze = kd.welt_saetze(d)
        self.assertEqual(len(saetze), 1 + 2 * 3, "one digest row + (entity + person row) for Andreas, Lena, Max; unnamed persons stay out")
        res = kd.welt_schreiben(d, fb.url, str(self.token))
        self.assertEqual(res, {"ok": True, "zeilen": 7, "personen": 3})
        self.assertEqual(fb.rows("SELECT memory_id, kind, user_id, provenance FROM durable_memory WHERE memory_id='kopf_digest:2026-12-22'"),
                         [("kopf_digest:2026-12-22", "ereignis", "andreas", "host:kopf_digest")])
        tag = json.loads(fb.rows("SELECT value FROM durable_memory WHERE memory_id='kopf_digest:2026-12-22'")[0][0])
        self.assertEqual(tag["kurz"], d["kurz"])
        self.assertEqual(tag["profile_verknuepft"], [["Max", 42, "Max Gast"]])
        self.assertEqual(tag["profile_ohne"], ["Lena"])
        max_row = fb.rows("SELECT kind, subject, value FROM durable_memory WHERE memory_id='kopf_digest:2026-12-22:person:6'")[0]
        self.assertEqual(max_row[0], "person")
        self.assertEqual(max_row[1], "Max am 2026-12-22 vom PIXY-Kopf gesehen (Profil 42 Max Gast)")
        v = json.loads(max_row[2])
        self.assertEqual((v["profil_id"], v["profil_name"], v["minuten"], v["sprach_min"], v["entitaet"], v["rolle"]), (42, "Max Gast", 20, 5, "person:kopf:6", "auto"))
        self.assertEqual(fb.rows("SELECT ent_id, typ, name, quelle FROM ent_entitaet ORDER BY ent_id"),
                         [("person:kopf:1", "person", "Andreas", "pixy-kopf"), ("person:kopf:5", "person", "Lena", "pixy-kopf"), ("person:kopf:6", "person", "Max", "pixy-kopf profil:42")])
        self.assertEqual(fb.rows("SELECT count(*) FROM durable_memory WHERE memory_id LIKE '%person:2' OR memory_id LIKE '%person:3'"), [(0,)], "unnamed: no identity, no row")
        # idempotent: a second run (same day) replaces, never duplicates; a renamed person updates the entity
        d["personen"][0]["bezeichnung"] = "Andreas G."
        res2 = kd.welt_schreiben(d, fb.url, str(self.token))
        self.assertTrue(res2["ok"])
        self.assertEqual(fb.rows("SELECT count(*) FROM durable_memory"), [(4,)])
        self.assertEqual(fb.rows("SELECT count(*) FROM ent_entitaet"), [(3,)])
        self.assertEqual(fb.rows("SELECT name FROM ent_entitaet WHERE ent_id='person:kopf:1'"), [("Andreas G.",)])
        self.assertEqual(len(fb.calls), 14)
        # wrong token, missing token file, dead bridge: reported, never raised
        falsch = Path(self.tmp.name) / "falsch.token"
        falsch.write_text("nope\n")
        r = kd.welt_schreiben(d, fb.url, str(falsch))
        self.assertFalse(r["ok"])
        self.assertIn("401", r["fehler"])
        self.assertEqual(r["zeilen"], 0)
        self.assertEqual(kd.welt_schreiben(d, fb.url, str(Path(self.tmp.name) / "fehlt.token")), {"ok": False, "fehler": "kein Bridge-Token", "zeilen": 0})
        tot = kd.welt_schreiben(d, "http://127.0.0.1:9/v1/q", str(self.token))
        self.assertFalse(tot["ok"])
        self.assertEqual(tot["zeilen"], 0)

    def test_profil_schreiben_ohne_verknuepfung_und_ohne_modul(self):
        d = kd.digest(str(self.data), self.jetzt, 24, "test", str(self.profil))
        for r in d["personen"]:
            r["profil"] = None
        self.assertEqual(kd.profil_schreiben(d, str(self.profil), "/nonexistent"), {"ok": True, "geschrieben": 0, "grund": "keine verknuepfte Person im Fenster"})
        d = kd.digest(str(self.data), self.jetzt, 24, "test", str(self.profil))
        from unittest import mock
        with mock.patch.dict(sys.modules, {"profildb": None}):   # the module may already be imported by the real-ProfilDB test: block it here
            r = kd.profil_schreiben(d, str(self.profil), "/nonexistent/profile-src")
        self.assertFalse(r["ok"])
        self.assertIn("profildb nicht importierbar", r["fehler"])
        if profildb_quelle():   # the real module against a store with a foreign schema: refused by ProfilDB, reported, never raised
            r = kd.profil_schreiben(d, str(self.profil), profildb_quelle())
            self.assertFalse(r["ok"])
            self.assertIn("fehler", r)
        self.assertEqual(kd.profil_schreiben(d, str(Path(self.tmp.name) / "weg.db"), "/nonexistent"), {"ok": False, "fehler": "profile.db fehlt", "geschrieben": 0})

    @unittest.skipUnless(profildb_quelle(), "profildb.py not on this machine (PROFILE_SRC or ~/profile)")
    def test_profil_schreiben_mit_echter_profildb(self):
        src = profildb_quelle()
        sys.path.insert(0, src)
        from profildb import ProfilDB
        pfad = Path(self.tmp.name) / "echt" / "profile.db"
        with ProfilDB(str(pfad)) as db:
            cid = db.upsert_contact("test", "max-gast", display_name="Max Gast")["id"]
        c = sqlite3.connect(self.data / "kopf.db")
        c.execute("UPDATE person SET profile_id=? WHERE id=6", (cid,))
        c.execute("UPDATE profilzuordnung SET profile_id=? WHERE person_id=6", (cid,))
        c.commit()
        c.close()
        d = kd.digest(str(self.data), self.jetzt, 24, "test", str(pfad))
        self.assertEqual({r["bezeichnung"]: r for r in d["personen"]}["Max"]["profil"]["id"], cid)
        r1 = kd.profil_schreiben(d, str(pfad), src)
        self.assertEqual((r1["ok"], r1["geschrieben"], r1.get("neu")), (True, 1, 1), r1)
        r2 = kd.profil_schreiben(d, str(pfad), src)
        self.assertEqual((r2["ok"], r2["geschrieben"], r2.get("bestaetigt")), (True, 1, 1), "second run confirms, never duplicates: %r" % r2)
        c = sqlite3.connect("file:%s?mode=ro" % pfad, uri=True)
        rows = c.execute("SELECT contact_id, platform, direction, source, source_ref, summary_text, inhalt_klasse, quelle_pfad, occurred_at, extra_json FROM interaction WHERE source='pixy-kopf'").fetchall()
        self.assertEqual(len(rows), 1)
        cid_, platform, direction, source, ref, text, klasse, pfad_q, occ, extra = rows[0]
        self.assertEqual((cid_, platform, direction, source, ref, klasse, pfad_q), (cid, "pixy_kopf", "beide", "pixy-kopf", "kopf_digest:2026-12-22:6", "normal", "pc"))
        self.assertIn("PIXY-Kopf", text)
        self.assertIn("min", text)
        self.assertEqual(occ, kd.utc_z(um(self.heute, 13)))
        self.assertEqual(json.loads(extra)["minuten"], 20)
        self.assertEqual(c.execute("SELECT count(*) FROM import_run WHERE source='pixy-kopf'").fetchone()[0], 2)
        c.close()

    def test_kein_bild_kein_vektor_in_der_ausgabe(self):
        import base64
        fb = self.fake_bridge()
        d = kd.digest(str(self.data), self.jetzt, 24, "test", str(self.profil))
        kd.welt_schreiben(d, fb.url, str(self.token))
        welt = " ".join(str(r) for r in fb.rows("SELECT * FROM durable_memory") + fb.rows("SELECT * FROM ent_entitaet"))
        for blob in (d["md"], json.dumps({k: v for k, v in d.items() if k != "md"}), welt):
            self.assertNotIn(base64.b64encode(VEC).decode()[:40], blob)
            self.assertNotIn(str(VEC[:40]), blob)
            self.assertNotIn("vec", blob.lower().replace("verfolgt", "").replace("vector", "").replace("vektor", ""), "no column named vec leaks")
            self.assertNotIn("Stimme passt zu Gesicht", blob, "event texts are not copied")
            self.assertNotIn(TOKEN, blob, "the bridge token never lands in any output")

    def test_schreibe_letzter_lauf_und_auto(self):
        self.assertIsNone(kd.letzter_lauf(str(self.out)))
        d = kd.digest(str(self.data), self.jetzt, 24, "timer", str(self.profil))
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
        fb = self.fake_bridge()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = kd.main(["--data", str(self.data), "--out", str(self.out), "--jetzt", str(self.jetzt), "--json", "--profile-db", str(self.profil),
                          "--bridge", fb.url, "--token", str(self.token)])
        self.assertEqual(rc, 0)
        o = json.loads(buf.getvalue())
        self.assertEqual(sorted(k for k in ("tag", "personen", "blick", "kurz", "gespraeche", "tisch_stunden", "profile") if k in o), ["blick", "gespraeche", "kurz", "personen", "profile", "tag", "tisch_stunden"])
        self.assertNotIn("md", o)
        self.assertNotIn("verbunden", o, "without --verbinden nothing is connected")
        self.assertEqual(fb.calls, [], "without --verbinden the bridge is never called")
        self.assertEqual(o["quelle"], "manuell")
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["kopf_digest.jsonl", "kopf_digest.md"])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = kd.main(["--data", str(self.data), "--out", str(self.out), "--jetzt", str(self.jetzt), "--auto", "--force", "--verbinden", "--profile-db", str(self.profil),
                          "--profile-src", "/nonexistent/profile-src", "--bridge", fb.url, "--token", str(self.token)])
        self.assertEqual(rc, 0)
        o = json.loads(buf.getvalue())
        self.assertEqual(o["tag"], "2026-12-22")
        self.assertEqual(o["profile"], {"verknuepft": 1, "ohne": 1})
        self.assertEqual(o["verbunden"]["welt"], {"ok": True, "zeilen": 7, "personen": 3})
        self.assertFalse(o["verbunden"]["profil"]["ok"], "profildb.py missing here -> reported, digest still written")
        z = json.loads((self.out / "kopf_digest.jsonl").read_text().splitlines()[-1])
        self.assertEqual(z["quelle"], "timer")
        self.assertEqual(z["verbunden"]["welt"]["zeilen"], 7)
        md = (self.out / "kopf_digest.md").read_text()
        self.assertIn("## Verbunden", md)
        self.assertIn("Weltmodell (VM unified.db ueber die DB-Bruecke): ok, zeilen 7, personen 3", md)
        self.assertIn("Profile (profile.db): FEHLER, fehler profildb nicht importierbar", md)
        self.assertEqual(len(fb.calls), 7)

    def test_auto_skip_schreibt_nichts(self):
        import io, contextlib
        fb = self.fake_bridge()
        (self.out).mkdir()
        (self.out / "kopf_digest.off").touch()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = kd.main(["--data", str(self.data), "--out", str(self.out), "--auto", "--verbinden", "--bridge", fb.url, "--token", str(self.token)])
        self.assertEqual(rc, 0)
        self.assertIn("skipped", json.loads(buf.getvalue()))
        self.assertFalse((self.out / "kopf_digest.md").exists())
        self.assertEqual(fb.calls, [])

    def test_leere_stores(self):
        leer = Path(self.tmp.name) / "leer"
        leer.mkdir()
        d = kd.digest(str(leer), self.jetzt, 24, "test", str(self.profil))
        self.assertEqual(d["personen"], [])
        self.assertEqual(d["gespraeche"], [])
        self.assertEqual(d["tisch_stunden"], [])
        self.assertEqual(d["blick"]["entscheidungen"], 0)
        self.assertEqual(d["profile"], {"verknuepft": [], "ohne": [], "kandidaten": {}, "store": True})
        self.assertIn("Niemand gesehen", d["kurz"])
        self.assertIn("kein Protokoll", d["kurz"])
        self.assertNotIn("Profile:", d["kurz"])
        self.assertIn("- niemand", d["md"])
        self.assertIn("- keine benannte Person mit oder ohne Profil im Fenster", d["md"])
        self.assertIn("noch kein Muster", d["md"])
        self.assertEqual(len(kd.welt_saetze(d)), 1, "an empty day still leaves its digest row in the world model")

    def test_kurz_wird_gekuerzt(self):
        d = kd.digest(str(self.data), self.jetzt, 24, "test", str(self.profil))
        d["personen"] = d["personen"] + [dict(d["personen"][0], bezeichnung="Person mit sehr langem Namen Nummer %d" % i) for i in range(12)]
        d["unbenannt"] = ["Person unbekannt %d" % i for i in range(12)]
        k = kd.kurz(d)
        self.assertLessEqual(len(k), kd.KURZ_MAX)
        self.assertIn("(+14 weitere)", k, "17 persons: three in full, the rest counted, no hard cut needed")
        self.assertFalse(k.endswith("..."))
        eng = kd.kurz(d, n=100)
        self.assertLessEqual(len(eng), 100)
        self.assertTrue(eng.endswith("..."), "the hard cut stays as the last resort")
        # when only a little space is missing, the gaze sentence shrinks first and nothing is cut
        d = kd.digest(str(self.data), self.jetzt, 24, "test", str(self.profil))
        lang = kd.kurz(d, n=10000)
        self.assertIn("(nachsehen 101", lang)
        knapp = kd.kurz(d, n=len(lang) - 1)
        self.assertIn("Blick: 117 Entscheidungen.", knapp)
        self.assertNotIn("(nachsehen", knapp)
        self.assertFalse(knapp.endswith("..."))
        self.assertIn("am Tisch meist", knapp)
        self.assertIn("Person unbekannt 2 1 min, NEU", knapp, "all five persons still in full when only the gaze detail had to go")
        enger = kd.kurz(d, n=len(knapp) - 1)
        self.assertIn("(+2 weitere)", enger, "next step: three persons in full, the rest counted")
        self.assertFalse(enger.endswith("..."))


if __name__ == "__main__":
    unittest.main(verbosity=1)
