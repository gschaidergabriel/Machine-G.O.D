#!/usr/bin/env python3
"""Checks for lage.py (Machine God's overview of the place). Synthetic data only: a fake register, a fake camera state, temp sqlite files,
a fake bridge. No camera, no VM, no real ~/mgd is touched.   python3 -m unittest test_lage"""
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lage as L  # noqa: E402

NOW = 1_800_000_000.0
KAMS = [("url:kamera-112-x", "Kamera 112"), ("url:kamera-210-x", "Kamera 210"), ("url:reolink-x", "Reolink"),
        ("url:klingel-x", "Klingel"), ("url:kamera-216-x", "Kamera 216"), ("url:garten-x", "Garten")]
STUFE_AN = {gid for gid, _ in KAMS}


def stufe_fn(gid, name):
    return name == "claude" and gid in STUFE_AN


def kam(gid, name, anzeige, status="aktiv", alter=0.3, personen=0, fahrzeuge=0, tiere=0, bewegt=False, nacht=False, kurz="", objekte=(), ev=None, ref=None, status_text=""):
    return {"id": gid, "ref": ref or anzeige.lower(), "name": name, "anzeige": anzeige, "ort": anzeige, "status": status, "status_text": status_text, "alter_s": alter,
            "personen": personen, "fahrzeuge": fahrzeuge, "tiere": tiere, "bewegt": bewegt, "nacht": nacht, "kurz": kurz or "Kamera %s: ruhig" % anzeige,
            "objekte": [{"klasse": k, "lage": "mitte", "seit_s": 3, "fraglich": f} for k, f in objekte], "ereignis_letztes": ev, "fps_analyse": 2.5}


def state(now=NOW, paused=False, **over):
    kams = [kam("url:kamera-112-x", "Kamera 112", "Tor"), kam("url:kamera-210-x", "Kamera 210", "Zufahrt", fahrzeuge=1, bewegt=True, objekte=(("Auto", False),)),
            kam("url:reolink-x", "Reolink", "TorFixZuZufahrtReolink"), kam("url:klingel-x", "Klingel", "Klingel"),
            kam("url:kamera-216-x", "Kamera 216", "Werkstatt", personen=1, bewegt=True, kurz="Kamera Werkstatt: Person nah, bewegt", objekte=(("Person", False), ("Hund", True)),
                ev={"ts": now - 120, "art": "erscheint", "klasse": "Person", "text": "x"}),
            kam("url:garten-x", "Garten", "Garten", tiere=3, nacht=True, kurz="Garten: 3 Schafe, ruhig 40s", objekte=(("Schaf", False), ("Schaf", False), ("Schaf", False)))]
    d = {"schema": "RETINA_KAMERAD_STATE/v1", "ts_write": now - 0.3, "ts_start": now - 9000, "paused": paused, "pause_grund": "", "kameras": kams}
    d.update(over)
    return d


def ereignis_db(p, rows):
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE ereignisse(id INTEGER PRIMARY KEY, ts REAL, kamera TEXT, kamera_ref TEXT, art TEXT, klasse TEXT, anzahl INTEGER, text TEXT, pose_json TEXT, zone TEXT)")
    c.executemany("INSERT INTO ereignisse(ts,kamera,kamera_ref,art,klasse,anzahl,text) VALUES(?,?,?,?,?,?,?)", rows)
    c.commit()
    c.close()


def protokoll_db(p, alarme=(), klingel=()):
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE alarme(id INTEGER PRIMARY KEY, ts REAL, art TEXT, ort TEXT, kamera TEXT, text TEXT, status TEXT, grund TEXT, schwere TEXT)")
    c.execute("CREATE TABLE klingel_knopf(id INTEGER PRIMARY KEY, ts REAL, kamera_ref TEXT, thema TEXT, dauer_s REAL, person_n INTEGER, person_ts REAL, gemeldet INTEGER)")
    c.executemany("INSERT INTO alarme(ts,art,ort,kamera,text,status) VALUES(?,?,?,?,?,?)", alarme)
    c.executemany("INSERT INTO klingel_knopf(ts,kamera_ref,thema,person_n) VALUES(?,?,?,?)", klingel)
    c.commit()
    c.close()


class Welt:
    """fake DB bridge: records every sentence; can fail on demand"""

    def __init__(self, fail_after=None):
        self.saetze, self.fail_after = [], fail_after

    def __call__(self, url, tok, sql, params):
        if self.fail_after is not None and len(self.saetze) >= self.fail_after:
            raise RuntimeError("bridge down")
        self.saetze.append((sql, params))
        return {"ok": True}


class LageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.vision = os.path.join(self.tmp.name, "vision")
        os.makedirs(os.path.join(self.vision, "kamerad"))
        self.mind = os.path.join(self.tmp.name, "mind")
        self.tok = os.path.join(self.tmp.name, "db.token")
        with open(self.tok, "w") as f:
            f.write("t0k3n-only-in-this-test\n")

    def tearDown(self):
        self.tmp.cleanup()

    def schreibe_state(self, d):
        with open(os.path.join(self.vision, "kameras_state.json"), "w") as f:
            json.dump(d, f)

    def lauf(self, now=NOW, s=None, kams=KAMS, cortex=False, grund="", lock=True, welt=None, **kw):
        """one run at `now`; the camera state is rewritten fresh for that moment (s=None), as given (dict), or left alone (s=False)"""
        if s is not False:
            self.schreibe_state(state(now=now) if s is None else s)
        return L.lauf(now=now, mind_dir=self.mind, vision=self.vision, reg=lambda: (kams, stufe_fn, cortex, grund), lock=lambda: lock,
                      welt=welt is not None, url="http://bridge.test/v1/q", token_pfad=self.tok, bridge=welt or Welt(), **kw)

    # ---- places -------------------------------------------------------------------------------------------------------------------------
    def test_orte_nur_freigegebene_kameras_mit_stufe_claude(self):
        orte = L.orte_bauen(state(), KAMS, stufe_fn, NOW)
        self.assertEqual([o["ort"] for o in orte], ["Tor", "Zufahrt", "TorFixZuZufahrtReolink", "Klingel", "Werkstatt", "Garten"], "service order, place names not camera numbers")
        self.assertTrue(all(o["frisch"] for o in orte))
        self.assertEqual([o["stufe"] for o in orte], ["einfahrt", "einfahrt", "einfahrt", "hof", "hof", "hof"])
        w = orte[4]
        self.assertEqual((w["personen"], w["fahrzeuge"], w["tiere"], w["bewegt"], w["nacht"]), (1, 0, 0, True, False))
        self.assertEqual(w["kurz"], "Person nah, bewegt", "the camera's own line without its name")
        self.assertEqual(w["objekte"], [{"klasse": "Person", "n": 1}], "doubtful detections are not counted")
        self.assertEqual(w["letztes_ereignis"]["alter_s"], 120)
        self.assertEqual(orte[5]["objekte"], [{"klasse": "Schaf", "n": 3}])
        self.assertEqual(orte[5]["kurz"], "3 Schafe, ruhig 40s")
        for o in orte:
            for k in ("ort", "slug", "stufe", "kamera_id", "status", "alter_s", "frisch", "personen", "fahrzeuge", "tiere", "objekte", "bewegt", "nacht", "kurz", "letztes_ereignis"):
                self.assertIn(k, o)
        nur_zwei = L.orte_bauen(state(), KAMS, lambda g, n: g in ("url:garten-x", "url:klingel-x"), NOW)
        self.assertEqual([o["ort"] for o in nur_zwei], ["Klingel", "Garten"], "stage 'claude' off = the place does not exist for Machine God")
        self.assertEqual(L.orte_bauen(state(), [], stufe_fn, NOW), [], "no released camera: nothing")

    def test_kamera_ohne_frische_daten_ist_blind_nie_null(self):
        s = state()
        s["kameras"][0]["status"], s["kameras"][0]["status_text"] = "offline", "keine Verbindung (rtsp://u:p@10.0.0.9/x)"
        s["kameras"][1]["alter_s"] = 45.0
        del s["kameras"][2]
        orte = L.orte_bauen(s, KAMS, stufe_fn, NOW)
        by = {o["ort"]: o for o in orte}
        self.assertFalse(by["Tor"]["frisch"])
        self.assertEqual((by["Tor"]["personen"], by["Tor"]["kurz"], by["Tor"]["objekte"]), (None, "", []), "blind = unknown, never 0")
        self.assertNotIn("rtsp", by["Tor"]["grund"])
        self.assertNotIn("10.0.0.9", by["Tor"]["grund"])
        self.assertFalse(by["Zufahrt"]["frisch"])
        self.assertEqual(by["Zufahrt"]["grund"], "Bild 45 s alt")
        self.assertEqual(by["Reolink"]["grund"], "Kameradienst liefert nichts", "a released camera the service does not know is still listed, blind")
        self.assertEqual(len(orte), 6)
        alt = L.orte_bauen(state(now=NOW - 40), KAMS, stufe_fn, NOW)
        self.assertTrue(all(not o["frisch"] for o in alt), "a stale service state makes every camera blind")
        pause = L.orte_bauen(state(paused=True), KAMS, stufe_fn, NOW)
        self.assertTrue(all(o["grund"] == "Kameradienst pausiert" for o in pause))
        keins = L.orte_bauen(None, KAMS, stufe_fn, NOW)
        self.assertEqual(len(keins), 6)
        self.assertTrue(all(not o["frisch"] and o["status"] == "unbekannt" for o in keins))

    def test_stufen_zuordnung(self):
        self.assertEqual([L.stufe_von(n) for n in ("Tor", "Zufahrt", "TorFixZuZufahrtReolink", "Klingel", "Werkstatt", "Garten", "Keller")],
                         ["einfahrt", "einfahrt", "einfahrt", "hof", "hof", "hof", "hof"])
        self.assertEqual(L.slug("Garten [Wache]"), "garten-wache")
        self.assertEqual(L.slug("TorFixZuZufahrtReolink"), "torfixzuzufahrtreolink")

    # ---- events -------------------------------------------------------------------------------------------------------------------------
    def test_ereignisse_der_letzten_stunde_aus_der_kameradatenbank(self):
        p = os.path.join(self.vision, "kamerad", "ereignisse.db")
        ereignis_db(p, [(NOW - 600, "Kamera 216", "werkstatt", "erscheint", "Person", 1, "x"), (NOW - 7200, "Kamera 210", "zufahrt", "erscheint", "Auto", 1, "x"),
                        (NOW - 300, "Garten", "garten", "erscheint", "Schaf", 2, "x"), (NOW - 200, "Kamera 216", "werkstatt", "verschwindet", "Person", 1, "x"),
                        (NOW - 100, "Garten", "garten", "verschwindet", "Schaf", 1, "x"), (NOW - 50, "Garten", "garten", "zoom", None, 1, "x"),
                        (NOW - 40, "Kamera 999", "fremd", "erscheint", "Person", 1, "x")])
        ev = L.db_ereignisse(p, NOW - 3600)
        self.assertEqual([(e["art"], e["klasse"]) for e in ev], [("erscheint", "Person"), ("verschwindet", "Person"), ("erscheint", "Schaf"), ("erscheint", "Person")],
                         "arrivals with a class and persons leaving, newest first; animals leaving and zoom are noise")
        orte = L.orte_bauen(state(), KAMS, stufe_fn, NOW)
        evs = L.ereignisse_stunde(orte, ev, [], [], NOW)
        self.assertEqual([e["text"] for e in evs], ["Person weg Werkstatt", "2 Schaf erscheint Garten", "Person erscheint Werkstatt"],
                         "a camera that is not released (Kamera 999) leaves nothing behind")
        self.assertEqual(evs[0]["alter_s"], 200)
        self.assertEqual(evs[0]["stufe"], "hof")
        self.assertTrue(all(e["ts"] >= NOW - 3600 for e in evs))
        self.assertEqual(L.db_ereignisse(os.path.join(self.vision, "fehlt.db"), 0), [], "no database: no events, no crash")

    def test_alarme_und_klingel_aus_dem_protokoll(self):
        p = os.path.join(self.vision, "kamerad", "protokoll.db")
        protokoll_db(p, alarme=[(NOW - 900, "feuer", "Werkstatt", "Kamera 216", "x", "gesendet"), (NOW - 800, "verdacht", "Tor", "Kamera 112", "x", "trocken"),
                                (NOW - 700, "gaeste_ankunft", "Zufahrt", "Kamera 210", "x", "hinweis")],
                     klingel=[(NOW - 60, "klingel", "klingel", 1)])
        prot = L.db_protokoll(p, NOW - 3600)
        self.assertEqual([(e["art"], e["klasse"]) for e in prot], [("alarm", "gaeste_ankunft"), ("alarm", "feuer"), ("klingel", "")], "dry alarms never leave")
        orte = L.orte_bauen(state(), KAMS, stufe_fn, NOW)
        evs = L.ereignisse_stunde(orte, [], prot, [], NOW)
        self.assertEqual([e["text"] for e in evs], ["Klingel gedrückt (Klingel, 1 Pers.)", "Alarm gaeste_ankunft Zufahrt", "Alarm feuer Werkstatt"])
        self.assertTrue(all(L.prio(e) == 0 for e in evs))

    def test_eigene_uebergaenge_blind_sperre_pause_cortex(self):
        orte0 = L.orte_bauen(state(), KAMS, stufe_fn, NOW)
        prev = {"orte": orte0, "kamerad": {"paused": False}, "gesperrt": False, "cortex": {"freigegeben": False}}
        s = state(now=NOW + 30)
        s["kameras"][5]["status"] = "offline"
        orte1 = L.orte_bauen(s, KAMS, stufe_fn, NOW + 30)
        ev = L.uebergaenge(prev, orte1, False, True, True, NOW + 30)
        self.assertEqual([e["art"] for e in ev], ["blind", "gesperrt", "cortex_an"])
        self.assertEqual(ev[0]["text"], "Kamera Garten blind (offline)")
        self.assertEqual(ev[1]["ort"], "alle")
        prev2 = {"orte": orte1, "kamerad": {"paused": False}, "gesperrt": True, "cortex": {"freigegeben": True}}
        ev2 = L.uebergaenge(prev2, orte0, True, False, True, NOW + 60)
        self.assertEqual([e["art"] for e in ev2], ["wieder", "pause", "entsperrt"])
        self.assertEqual(L.uebergaenge(None, orte0, False, True, False, NOW), [], "first run: no history is invented")
        self.assertEqual(L.uebergaenge({"orte": orte0}, orte0, False, None, False, NOW), [], "unknown lock state: no event")

    def test_stundenfenster_kappung_und_vorrang(self):
        orte = L.orte_bauen(state(), KAMS, stufe_fn, NOW)
        db = [{"ts": NOW - i * 30, "kamera": "Garten", "ref": "garten", "art": "erscheint", "klasse": "Schaf", "anzahl": 1} for i in range(60)]
        db += [{"ts": NOW - 3500, "kamera": "Kamera 216", "ref": "werkstatt", "art": "erscheint", "klasse": "Person", "anzahl": 1},
               {"ts": NOW - 3400, "kamera": "Kamera 210", "ref": "zufahrt", "art": "erscheint", "klasse": "Auto", "anzahl": 1}]
        eigene = [L.ereignis(NOW - 3000, "blind", "Tor", now=NOW, text="Kamera Tor blind (offline)"), L.ereignis(NOW - 4000, "blind", "Tor", now=NOW, text="zu alt")]
        evs = L.ereignisse_stunde(orte, db, [], eigene, NOW)
        self.assertEqual(len(evs), L.EREIGNIS_MAX)
        texte = [e["text"] for e in evs]
        self.assertIn("Kamera Tor blind (offline)", texte)
        self.assertIn("Person erscheint Werkstatt", texte)
        self.assertIn("Auto erscheint Zufahrt", texte)
        self.assertNotIn("zu alt", texte)
        self.assertEqual(evs, sorted(evs, key=lambda e: -e["ts"]), "newest first after the cap")
        self.assertEqual(sum(1 for e in evs if e["klasse"] == "Schaf"), L.EREIGNIS_MAX - 3, "animals fill what is left")

    # ---- rendering ----------------------------------------------------------------------------------------------------------------------
    def test_zeile_kurz_genug_und_ehrlich(self):
        d = self.lauf()
        z = d["zeile"]
        self.assertTrue(z.startswith("Lage zuhause %s, 6 Kameras (6 frisch), Schirm gesperrt: Einfahrt: Tor ruhig; Zufahrt 1 Fahrzeug, bewegt; TorFixZuZufahrtReolink ruhig. "
                                     "Hof: Klingel ruhig; Werkstatt 1 Person, bewegt; Garten 3 Tiere, Nacht | letzte Stunde: keine Ereignisse | Cortex: nicht freigegeben" % L.uhr(NOW)), z)
        self.assertLessEqual(len(z), L.ZEILE_MAX)
        s = state(now=NOW + 30)
        s["kameras"][0]["status"] = "offline"
        p = os.path.join(self.vision, "kamerad", "ereignisse.db")
        ereignis_db(p, [(NOW - i * 20, "Garten", "garten", "erscheint", "Schaf", 1, "x") for i in range(50)] + [(NOW - 500, "Kamera 216", "werkstatt", "erscheint", "Person", 1, "x")])
        d = self.lauf(now=NOW + 30, s=s, cortex=True)
        z = d["zeile"]
        self.assertLessEqual(len(z), L.ZEILE_MAX)
        self.assertIn("6 Kameras (5 frisch, 1 blind)", z)
        self.assertIn("Tor blind", z)
        self.assertIn("letzte Stunde (%d):" % L.EREIGNIS_MAX, z)
        self.assertIn("Kamera Tor blind (offline)", z, "the own transition is in the hour")
        self.assertNotIn("Cortex: nicht freigegeben", z)
        self.assertIn("Cortex freigegeben", z, "the switch is an event of the hour")
        self.assertEqual(d["blind_n"], 1)
        leer = self.lauf(now=NOW + 60, kams=[], grund="Register nicht lesbar (ImportError)")
        self.assertIn("0 Kameras (0 frisch), Schirm gesperrt: keine Kamera freigegeben (Register nicht lesbar (ImportError))", leer["zeile"])
        riesig = dict(d, orte=[dict(o, ort="X" * 40, slug="x") for o in d["orte"]] * 4)
        self.assertLessEqual(len(L.rendern(riesig)), L.ZEILE_MAX)

    def test_okulus_zeilen_und_records(self):
        d = self.lauf()
        zo = d["zeilen_okulus"]
        self.assertEqual(sorted(zo), ["einfahrt", "hof"])
        self.assertTrue(zo["einfahrt"].startswith("Einfahrt: Tor ruhig; Zufahrt 1 Fahrzeug, bewegt; TorFixZuZufahrtReolink ruhig | 1h: ruhig"), zo)
        self.assertTrue(zo["hof"].startswith("Hof: Klingel ruhig; Werkstatt 1 Person, bewegt; Garten 3 Tiere, Nacht | 1h: ruhig"), zo)
        self.assertNotIn(L.uhr(NOW), zo["hof"], "no clock in the Okulus lines: pushed only on change")
        recs = L.okulus_records(d, NOW + 10)
        self.assertEqual([r[:2] for r in recs], [("Z", "lage-einfahrt"), ("Z", "lage-hof")])
        self.assertTrue(all(len(r[2]) <= L.OKULUS_MAX and "|" in r[2] for r in recs))
        self.assertEqual(L.okulus_records(d, NOW + L.OKULUS_FRISCH_S + 1), [], "stale = nothing is handed on")
        self.assertEqual(L.okulus_records(None), [])
        lang = dict(d, orte=[dict(o, ort="Y" * 40) for o in d["orte"]])
        self.assertTrue(all(len(v) <= L.OKULUS_MAX for v in L.okulus_zeilen(lang).values()))

    # ---- world store --------------------------------------------------------------------------------------------------------------------
    def test_weltzeilen_aktuell_ereignisse_orte_und_wiederholung(self):
        p = os.path.join(self.vision, "kamerad", "ereignisse.db")
        ereignis_db(p, [(NOW - 600, "Kamera 216", "werkstatt", "erscheint", "Person", 1, "x"), (NOW - 300, "Garten", "garten", "erscheint", "Schaf", 2, "x")])
        w = Welt()
        d = self.lauf(welt=w)
        self.assertEqual(d["welt"], {"ok": True, "n": 8}, "aktuell + 1 person event (the animals stay in the line) + 6 places")
        ids = [p_[0] for _, p_ in w.saetze]
        self.assertEqual(ids[0], "lage:aktuell")
        self.assertEqual(ids[1], "lage:ereignis:%d:werkstatt" % int(NOW - 600))
        self.assertEqual(sorted(ids[2:]), sorted("ort:" + o["slug"] for o in d["orte"]))
        sql0, p0 = w.saetze[0]
        self.assertIn("INSERT OR REPLACE INTO durable_memory", sql0)
        self.assertEqual((p0[1], p0[4], p0[6]), ("lage", "andreas", "host:lage"))
        wert = json.loads(p0[3])
        self.assertEqual(sorted(k for k in wert if k in ("text", "orte", "ereignisse_1h")), ["ereignisse_1h", "orte", "text"])
        self.assertEqual(wert["ereignisse_1h"][-1]["text"], "Person erscheint Werkstatt")
        self.assertIn("ON CONFLICT(ent_id) DO UPDATE", w.saetze[2][0])
        self.assertEqual(w.saetze[2][1][1:4], ["ort", "Tor", "host:lage"])
        w2 = Welt()
        d2 = self.lauf(now=NOW + 30, welt=w2)
        self.assertEqual(d2["welt"], {"ok": True, "n": 0}, "same picture 30 s later: nothing is rewritten")
        w3 = Welt()
        d3 = self.lauf(now=NOW + L.WELT_ALLE_S + 1, welt=w3)
        self.assertEqual([p_[0] for _, p_ in w3.saetze], ["lage:aktuell"], "after 10 min the current picture is refreshed even without change")
        s = state(now=NOW + 700)
        s["kameras"][0]["personen"] = 2
        w4 = Welt()
        d4 = self.lauf(now=NOW + 700, s=s, welt=w4)
        self.assertEqual([p_[0] for _, p_ in w4.saetze], ["lage:aktuell"], "a change rewrites the picture at once")
        self.assertIn("Tor 2 Pers.", json.loads(w4.saetze[0][1][3])["text"])
        with open(os.path.join(self.mind, "lage_state.json")) as fh:
            st = json.load(fh)
        self.assertEqual(sorted(st), ["ent_ts", "welt_ereignisse", "welt_hash", "welt_ts"])
        self.assertEqual(d4["frisch_n"], 6)

    def test_weltzeilen_kappung_und_bridge_ausfall(self):
        p = os.path.join(self.vision, "kamerad", "ereignisse.db")
        ereignis_db(p, [(NOW - i * 10, "Kamera 216", "werkstatt", "erscheint", "Person", 1, "x") for i in range(60)])
        w = Welt()
        d = self.lauf(welt=w)
        n_ev = sum(1 for _, p_ in w.saetze if p_[0].startswith("lage:ereignis:"))
        self.assertEqual(n_ev, L.EREIGNIS_MAX)
        self.assertEqual(len(d["ereignisse_1h"]), L.EREIGNIS_MAX)
        self.assertEqual(self.lauf(now=NOW + 30, welt=Welt())["welt"]["n"], 0, "the 20 beyond the cap are not written later either: the hour is full")
        kaputt = Welt(fail_after=0)
        d2 = self.lauf(now=NOW + 700, welt=kaputt)
        self.assertEqual(d2["welt"]["ok"], False)
        self.assertEqual(d2["welt"]["n"], 0)
        self.assertIn("RuntimeError", d2["welt"]["fehler"])
        self.assertNotIn("t0k3n", json.dumps(d2))
        self.assertTrue(os.path.exists(os.path.join(self.mind, "lage.json")), "the picture is written even when the world store is down")
        os.remove(self.tok)
        d3 = self.lauf(now=NOW + 800, welt=Welt())
        self.assertEqual(d3["welt"], {"ok": False, "n": 0, "fehler": "kein Bridge-Token"})

    # ---- the run ------------------------------------------------------------------------------------------------------------------------
    def test_lauf_schreibt_dateien_privat_und_idempotent(self):
        d = self.lauf()
        p = os.path.join(self.mind, "lage.json")
        self.assertEqual(oct(os.stat(p).st_mode & 0o777), "0o600")
        self.assertEqual(oct(os.stat(self.mind).st_mode & 0o777), "0o700")
        with open(p) as fh:
            doc = json.load(fh)
        self.assertEqual(doc["schema"], L.SCHEMA)
        for k in ("ts", "iso", "gesperrt", "kopf", "cortex", "kamerad", "kameras_n", "frisch_n", "blind_n", "orte", "ereignisse_1h", "alarme_1h", "klingel_1h", "zeile", "zeilen_okulus", "welt"):
            self.assertIn(k, doc)
        self.assertEqual((doc["kameras_n"], doc["frisch_n"], doc["gesperrt"], doc["cortex"]["freigegeben"], doc["kamerad"]["paused"]), (6, 6, True, False, False))
        self.assertFalse(os.path.exists(os.path.join(self.mind, "lage_ereignisse.jsonl")), "no transition: no event file")
        d2 = self.lauf(now=NOW + 30)
        bild = lambda x: ({k: x[k] for k in ("kameras_n", "frisch_n", "blind_n", "zeilen_okulus", "ereignisse_1h", "gesperrt", "eigene_neu")},   # noqa: E731
                          [(o["ort"], o["frisch"], o["personen"], o["fahrzeuge"], o["tiere"], o["kurz"]) for o in x["orte"]])
        self.assertEqual(bild(d), bild(d2), "same inputs 30 s later: same picture")
        s = state(now=NOW + 60)
        s["kameras"][5]["status"] = "offline"
        d3 = self.lauf(now=NOW + 60, s=s, lock=False)
        with open(os.path.join(self.mind, "lage_ereignisse.jsonl")) as fh:
            rows = [json.loads(l) for l in fh]
        self.assertEqual([r["art"] for r in rows], ["blind", "entsperrt"])
        self.assertEqual(oct(os.stat(os.path.join(self.mind, "lage_ereignisse.jsonl")).st_mode & 0o777), "0o600")
        self.assertEqual([e["art"] for e in d3["ereignisse_1h"]], ["blind", "entsperrt"])
        self.assertEqual(d3["eigene_neu"], 2)
        s = state(now=NOW + 90)
        s["kameras"][5]["status"] = "offline"
        d4 = self.lauf(now=NOW + 90, s=s, lock=False)
        self.assertEqual(d4["eigene_neu"], 0)
        self.assertEqual([e["art"] for e in d4["ereignisse_1h"]], ["blind", "entsperrt"], "the own events stay in the hour window")

    def test_status_zahlen_nur_zahlen(self):
        d = self.lauf()
        z = L.status_zahlen(d, NOW + 5)
        self.assertEqual((z["vorhanden"], z["schema_ok"], z["alter_s"], z["kameras_n"], z["frisch_n"], z["welt_ok"]), (True, True, 5.0, 6, 6, None))
        for k, v in z.items():
            vals = v.values() if isinstance(v, dict) else [v]
            for x in vals:
                self.assertTrue(x is None or isinstance(x, (bool, int, float)), (k, x))
        self.assertEqual(L.status_zahlen(None), {"vorhanden": False})

    def test_kein_geheimnis_keine_adresse_in_der_ausgabe(self):
        s = state()
        s["kameras"][0]["kurz"] = "Tor: Person nah rtsp://admin:geheim@192.168.1.50:554/h264 token=abc"
        s["kameras"][1]["status_text"] = "Fehler bei 192.168.1.51 passwort=xyz"
        s["kameras"][1]["status"] = "fehler"
        d = self.lauf(s=s)
        text = json.dumps(d, ensure_ascii=False)
        for bad in ("rtsp://", "192.168.1.50", "192.168.1.51", "geheim", "token=abc", "passwort=xyz"):
            self.assertNotIn(bad, text, bad)
        self.assertEqual(L.wort("a\x00b|c  d"), "a b c d")
        self.assertEqual(L.wort("x" * 100, 10), "xxxxxxxxx…")

    def test_sperre_aus_loginctl(self):
        def run(argv):
            if argv[1] == "list-sessions":
                return "    c1 1000 andreas seat0 tty2 user   no  -\n   631 1000 andreas -     -   manager no  -\n"
            return "yes\n" if argv[2] == "c1" else "no\n"
        self.assertIs(L.gesperrt(run), True)
        self.assertIs(L.gesperrt(lambda a: "no\n" if a[1] == "show-session" else "  631 1000 andreas seat0 tty2\n"), False)
        self.assertIsNone(L.gesperrt(lambda a: "  631 1000 andreas - - manager\n"), "no seat: unknown, never guessed")
        self.assertIsNone(L.gesperrt(lambda a: (_ for _ in ()).throw(OSError("x"))))

    def test_register_fehlt_fail_closed(self):
        kams, stufe, cortex, grund = L.register(vision=os.path.join(self.tmp.name, "nirgends"))
        self.assertEqual((kams, cortex), ([], False))
        self.assertFalse(stufe("url:x", "claude"))
        self.assertTrue(grund.startswith("Register nicht lesbar"), grund)


if __name__ == "__main__":
    unittest.main()
