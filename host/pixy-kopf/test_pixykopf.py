#!/usr/bin/env python3
"""Tests des PIXY-Kopfes (ohne Hardware, ohne Netz, ohne echte Daten): Regler, Identitaet/Tracker, Stimm-Verknuepfung, Zubringer-Zeilen.
Ausfuehren: HOME=<tmp> python3 test_pixykopf.py   (schreibt nur nach <tmp>)"""
import json
import math
import os
import sys
import tempfile
import time
import unittest

import random

import numpy as np

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import identitaet as ID  # noqa: E402
import regler as RG  # noqa: E402
import bewegung as BW  # noqa: E402
import stimme as ST  # noqa: E402
import gesten as GE  # noqa: E402
import gespraech as GP  # noqa: E402


def zufallsvek(seed):
    r = np.random.RandomState(seed)
    return ID.norm(r.randn(128))


def rausch(v, s, seed):
    r = np.random.RandomState(seed)
    return ID.norm(v + s * r.randn(128) * 0.15)


class ReglerTest(unittest.TestCase):
    def ziel(self, ts, cx, cy):
        return {"ts": ts, "cx": cx, "cy": cy, "w": 1280, "h": 720, "f": 992.0}

    def test_totzone(self):
        r = RG.Regler(RG.Kal(-1, -1, 1, 1, True))
        self.assertIsNone(r.schritt(100.0, (0, 0), self.ziel(99.9, 645, 362)))
        self.assertEqual(r.zustand, "zentriert")

    def test_richtung_und_begrenzung(self):
        r = RG.Regler(RG.Kal(-1, -1, 1, 1, True))        # Pan+ = links, Tilt+ = oben
        n = r.schritt(100.0, (0, 0), self.ziel(99.9, 1100, 100))          # Gesicht rechts oben -> Kamera rechts (Pan -), hoch (Tilt +)
        self.assertLess(n[0], 0)
        self.assertGreater(n[1], 0)
        self.assertLessEqual(abs(n[0]), r.SCHRITT_MAX + 1e-6)

    def test_wartezeit_nach_bewegung(self):
        r = RG.Regler(RG.Kal(-1, -1, 1, 1, True))
        self.assertIsNotNone(r.schritt(100.0, (0, 0), self.ziel(99.9, 1100, 360)))
        self.assertIsNone(r.schritt(100.5, (-5, 0), self.ziel(100.4, 1100, 360)))      # Bild noch von vor der Bewegung / zu frueh
        self.assertIsNotNone(r.schritt(102.0, (-5, 0), self.ziel(101.6, 1100, 360)))

    def test_grenzen(self):
        r = RG.Regler(RG.Kal(1, 1, 1, 1, True))
        n = r.schritt(10.0, (RG.PAN_MAX - 1, 0), self.ziel(9.9, 1270, 360))
        self.assertTrue(n is None or n[0] <= RG.PAN_MAX)
        n = r.schritt(20.0, (0, RG.TILT_MIN + 0.5), self.ziel(19.9, 640, 700))
        self.assertTrue(n is None or n[1] >= RG.TILT_MIN)
        self.assertGreater(RG.TILT_MIN, -85)            # Privatfalle der Firmware

    def test_suche_und_ruhe(self):
        r = RG.Regler(RG.Kal(-1, -1, 1, 1, True))
        r.schritt(1000.0, (10, 20), self.ziel(999.9, 640, 360))
        self.assertIsNone(r.schritt(1005.0, (10, 20), None))                   # noch kein Wandern
        n = r.schritt(1015.0, (10, 20), None)
        self.assertIsNotNone(n)                                              # Suchlauf beginnt lokal (um 10/20)
        self.assertEqual(r.zustand, "suche")
        self.assertLess(abs(n[0] - 10), 1.0)
        n = r.schritt(1200.0, (50, 20), None)
        self.assertEqual(n, r.RUHE)
        self.assertEqual(r.zustand, "ruhe")

    def test_halten_befehl(self):
        r = RG.Regler()
        r.befehl_halten(30, 10, 0.0, 5.0)
        self.assertEqual(r.schritt(1.0, (0, 0), None), (30.0, 10.0))
        self.assertIsNone(r.schritt(2.0, (30, 10), None))
        r.schritt(6.0, (30, 10), None)
        self.assertEqual(r.modus, "folgen")

    def test_glatt_volle_zielpose_kaum_wartezeit(self):
        r = RG.Regler(RG.Kal(-1, -1, 1, 1, True))
        r.glatt = True
        n = r.schritt(100.0, (0, 0), self.ziel(99.9, 1100, 360))                  # Gesicht ~25 Grad rechts im Bild
        ex, _ = RG.winkelfehler(1100, 360, 1280, 720, 992.0)
        self.assertAlmostEqual(n[0], -r.GAIN_GLATT * ex, places=3)                  # volle Zielpose (Kamera nach rechts = Pan -), nicht auf SCHRITT_MAX gestutzt
        self.assertGreater(abs(n[0]), r.SCHRITT_MAX)
        self.assertIsNotNone(r.schritt(100.5, (-5, 0), self.ziel(100.4, 1100, 360)))   # 0,4 s nach der Bewegung zaehlt das Bild schon
        self.assertIsNone(r.schritt(101.0, (-10, 0), self.ziel(100.9, 645, 362)))      # zentriert: Totzone
        self.assertEqual(r.zustand, "zentriert")

    def test_glatt_ignoriert_netz(self):
        r = RG.Regler(RG.Kal(-1, -1, 1, 1, True))
        r.glatt = True

        class Netz:
            warte = 0.8

            def entscheide(self, ex, ey, jetzt):
                raise AssertionError("das Netz darf im glatten Betrieb nicht entscheiden")
        r.netz = Netz()
        self.assertIsNotNone(r.schritt(100.0, (0, 0), self.ziel(99.9, 1100, 360)))

    def test_winkel(self):
        ex, ey = RG.winkelfehler(640 + 992, 360, 1280, 720, 992.0)
        self.assertAlmostEqual(ex, 45.0, places=1)
        self.assertAlmostEqual(ey, 0.0, places=3)


class IdentitaetTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        ref = os.path.join(self.d, "ref.npy")
        self.a = zufallsvek(1)
        np.save(ref, np.stack([rausch(self.a, 0.4, 10 + i) for i in range(15)]))
        self.p = ID.Personen(os.path.join(self.d, "kopf.db"))
        self.owner = self.p.sicherstellen_owner(ref)
        self.t = [1000.0]

    def msg(self, vec, box=(500, 200, 180, 220), yaw=0.0, kiefer=0.0):
        self.t[0] += 0.5
        return {"ts": self.t[0], "faces": [{"box": list(box), "gier": yaw, "nick": 0, "roll": 0, "abst": 80, "qual": 0.8, "kiefer": kiefer, "mund": 0.0,
                                            "vec": None if vec is None else [float(x) for x in vec]}]}

    def test_owner_wird_erkannt_und_alte_referenz_bleibt(self):
        tr = ID.Tracker(self.p, jetzt=lambda: self.t[0])
        for i in range(6):
            res = tr.update(self.msg(rausch(self.a, 0.4, 100 + i)))
        self.assertEqual(res[0]["person_id"], self.owner)
        self.assertGreater(res[0]["score"], ID.SICHER)
        n0 = len(self.p.vecs(self.owner))
        self.assertEqual(n0, 15)
        geschuetzt = self.p.c.execute("SELECT COUNT(*) FROM facevec WHERE geschuetzt=1").fetchone()[0]
        self.assertEqual(geschuetzt, 15)

    def test_passives_nachlernen_nur_bei_sicherem_treffer(self):
        tr = ID.Tracker(self.p, jetzt=lambda: self.t[0])
        for i in range(4):
            res = tr.update(self.msg(rausch(self.a, 0.4, 200 + i)))
        t = tr.tracks[res[0]["track"]]
        f = self.msg(rausch(self.a, 0.4, 300))["faces"][0]
        self.assertTrue(tr.lernen(t, f))
        self.assertFalse(tr.lernen(t, f))                      # Abstand < 20 s
        t.score = 0.4
        self.t[0] += 100
        self.assertFalse(tr.lernen(t, f))                      # nicht sicher genug

    def test_fremder_wird_unbekannt_n_und_stabil(self):
        tr = ID.Tracker(self.p, jetzt=lambda: self.t[0])
        b = zufallsvek(99)
        ids = set()
        for i in range(12):
            res = tr.update(self.msg(rausch(b, 0.4, 400 + i), box=(100, 100, 180, 220)))
            ids.add(res[0]["person_id"])
        ids.discard(None)
        self.assertEqual(len(ids), 1)
        pid = ids.pop()
        self.assertNotEqual(pid, self.owner)
        self.assertEqual(self.p.person(pid)["label"], "Person unbekannt 1")
        # zweiter Fremder -> Nummer 2
        c = zufallsvek(77)
        for i in range(12):
            res = tr.update(self.msg(rausch(c, 0.4, 500 + i), box=(700, 100, 180, 220)))
        self.assertTrue(any(p["label"] == "Person unbekannt 2" for p in self.p.alle()))

    def test_track_ids_stabil_und_getrennt(self):
        tr = ID.Tracker(self.p, jetzt=lambda: self.t[0])
        a = tr.update(self.msg(None, box=(100, 100, 150, 150)))[0]["track"]
        b = tr.update(self.msg(None, box=(108, 104, 150, 150)))[0]["track"]
        c = tr.update(self.msg(None, box=(900, 100, 150, 150)))[0]["track"]
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)

    def test_zusammenfuehren_schuetzt_owner(self):
        pid = self.p.neue_person(zufallsvek(5), 0.0, 0.8)
        self.assertFalse(self.p.zusammenfuehren(pid, self.owner))
        pid2 = self.p.neue_person(zufallsvek(6), 0.0, 0.8)
        self.assertTrue(self.p.zusammenfuehren(pid, pid2))

    def test_benennen_mit_profil(self):
        pid = self.p.neue_person(zufallsvek(5), 0.0, 0.8)
        self.p.benenne(pid, "Test Person", 123, "Test Person", "andreas")
        self.assertEqual(self.p.finde("Test Person"), pid)
        self.assertEqual(self.p.c.execute("SELECT profile_id FROM profilzuordnung WHERE person_id=?", (pid,)).fetchone()[0], 123)

    def test_glaettung_abstand(self):
        tr = ID.Tracker(self.p, jetzt=lambda: self.t[0])
        for ab in (80, 80, 120, 80, 80):
            m = self.msg(None)
            m["faces"][0]["abst"] = ab
            tr.update(m)
        g = list(tr.glatt.values())[0]
        self.assertLess(g["abst"], 100)


class StimmeTest(unittest.TestCase):
    def verlauf(self, spricht_tid, n=12):
        v = []
        for i in range(n):
            lst = []
            for tid in (1, 2):
                k = (0.2 if i % 2 else 0.02) if tid == spricht_tid else 0.03
                lst.append((tid, 10 + tid, k, 0.0, 0.8))
            v.append((100.0 + i * 0.3, lst))
        return v

    def test_ein_sprecher(self):
        s = ST.sprecher_im_fenster(self.verlauf(2), 99.9, 104)
        self.assertEqual(s[0], 2)
        self.assertEqual(s[1], 12)

    def test_niemand_oder_beide_gibt_keine_aussage(self):
        v = [(100.0 + i * 0.3, [(1, 11, 0.03, 0.0, 0.8), (2, 12, 0.03, 0.0, 0.8)]) for i in range(12)]
        self.assertIsNone(ST.sprecher_im_fenster(v, 99.9, 104))
        v2 = []
        for i in range(12):
            k = 0.2 if i % 2 else 0.02
            v2.append((100.0 + i * 0.3, [(1, 11, k, 0.0, 0.8), (2, 12, k, 0.0, 0.8)]))
        self.assertIsNone(ST.sprecher_im_fenster(v2, 99.9, 104))

    def test_zu_wenig_bilder(self):
        self.assertIsNone(ST.sprecher_im_fenster(self.verlauf(1, 2), 99.9, 104))


class ZubringerTest(unittest.TestCase):
    def test_zeilen_format_und_geheimnis(self):
        import befehle
        import zubringer as ZB

        class K:
            stimme = None
            pass
        old = befehle.status
        befehle.status = lambda k, req=None: {"gesichter": [{"person": "Andreas|x", "person_id": 1, "score": 0.93, "abstand_cm": 78, "gier": -5, "nick": 2, "spricht": True,
                                                            "blick": "zu mir", "geste": "nickt", "ort": {"azimut_grad": 25, "richtung": "rechts von mir", "entfernung": "normal"}, "seit_s": 760}],
                                             "pan": 3.0, "tilt": 30.0, "regler": "zentriert", "modus": "retina-fuehrt",
                                             "wahrnehmung": {"rate_hz": 6.1, "koerpersprache_lesbar": True, "gesten_gezaehlt": {}, "anwesend": [],
                                                             "abwesend": [{"person_id": 2, "person": "Gast|y", "vor_s": 330, "dauer_s": 1500}],
                                                             "ereignisse": [{"vor_s": 330, "art": "geht", "person": "Gast|y"}]}}
        try:
            z = ZB.Zubringer(K(), tokens=type("T", (), {"d": {}})(), push=lambda k, t: None).zeilen()
        finally:
            befehle.status = old
        a = z["augen"][0]
        self.assertTrue(a.startswith("K|pixy-kopf|"))
        self.assertEqual(a.count("|"), 3)                       # Praefix|ref|text|k=v: Person-Name darf kein | einschleusen
        self.assertIn("78 cm", a)
        self.assertIn("spricht", a)
        self.assertTrue(z["ohren"][0].startswith("H|pixy-kopf|"))
        self.assertLess(len(a), 500)
        for w in ("nickt", "rechts von mir", "seit 12 min", "schaut mich an"):
            self.assertIn(w, a)
        wz = [x for x in z["augen"] if x.startswith("K|pixy-kopf-wahrnehmung|")]
        self.assertEqual(len(wz), 1)
        self.assertEqual(wz[0].count("|"), 3)
        self.assertIn("weg seit 5 min (war 25 min da)", wz[0])
        self.assertNotIn("ging", wz[0], "a departure in 'abwesend' is not repeated as an event")
        self.assertIn("sehe 6.1 Bilder/s, Koerpersprache lesbar", wz[0])
        self.assertTrue(wz[0].endswith("|rate_hz=6.1;lesbar=1"))


class NeuregistrierungTest(unittest.TestCase):
    def test_nach_vm_neubau_neu_registriert_und_freigegeben(self):
        import zubringer as Z
        vm, calls = {}, []

        def req(path, body=None, base=None, methode=None):
            calls.append((path, body))
            if path == "/api/retina/devices":
                return {"devices": [{"id": i} for i in vm]}
            if path == "/api/retina/register":
                i = "n%d" % (len(vm) + 1)
                vm[i] = 1
                return {"id": i, "token": "tok"}
            return {}
        d = tempfile.mkdtemp()
        p = os.path.join(d, "g.json")
        json.dump({"_freigabe": "x", "augen": {"id": "alt", "token": "t"}}, open(p, "w"))
        t = Z.Tokens(p, req)
        t._wahl_erlaubt = lambda n: True
        self.assertEqual(t.sicherstellen("augen"), ("n1", "tok"))
        self.assertIn(("/api/retina/device", {"id": "n1", "approved": True}), calls)
        # gesperrt durch Andreas (wahl) -> keine Freigabe
        calls.clear()
        json.dump({"_freigabe": "x", "ohren": {"id": "alt", "token": "t"}}, open(p, "w"))
        t = Z.Tokens(p, req)
        t._wahl_erlaubt = lambda n: False
        t.sicherstellen("ohren")
        self.assertFalse(any(c[0] == "/api/retina/device" for c in calls))
        # VM nicht erreichbar -> nichts tun
        t.req = lambda *a, **k: (_ for _ in ()).throw(OSError("weg"))
        self.assertEqual(t.sicherstellen("augen"), (None, None))


class MotorikTest(unittest.TestCase):
    def synth(self, S_pan=0.95, S_tilt=1.05, n=40, seed=3):
        r = np.random.RandomState(seed)
        schritte = []
        for i in range(n):
            dp, dt = int(r.randint(-12, 13)), int(r.randint(-8, 9))
            e0 = np.array([r.uniform(-5, 5), r.uniform(-4, 4)])
            serie = []
            for t in np.arange(-1.2, 3.4, 0.6):
                f = 0.0 if t < 0.25 else min(1.0, 1 - np.exp(-(t - 0.25) / 0.25))
                serie.append((float(t), float(e0[0] + f * S_pan * dp + r.normal(0, 0.3)), float(e0[1] + f * S_tilt * dt + r.normal(0, 0.3))))
            schritte.append({"dp": dp, "dt": dt, "pos_vorher": [0, 0], "serie": serie})
        return schritte

    def test_fit_findet_verstaerkung(self):
        import motorik as M
        P = M.fit_plant(self.synth())
        self.assertAlmostEqual(P["S_pan"], 0.95, delta=0.08)
        self.assertAlmostEqual(P["S_tilt"], 1.05, delta=0.08)
        self.assertLess(P["sigma"], 0.6)

    def test_netz_schlaegt_regler_im_simulator_und_speichert(self):
        import motorik as M
        P = M.fit_plant(self.synth())
        P["Lobs"] = 0.35
        n = M.Netz(seed=7)
        M.imitieren(P, n, epochen=200)
        a = M.bewerte(lambda: M.PID(P), P, "still", n=12)
        b = M.bewerte(lambda: n.kopie(), P, "still", n=12)
        self.assertEqual(b["erfolg"], 1.0)
        self.assertLess(b["lock_s_median"], a["lock_s_median"])
        self.assertLess(b["restfehler_mittel"], a["restfehler_mittel"] + 0.5)
        d = tempfile.mkdtemp()
        p = os.path.join(d, "v001.json")
        n.speichern(p, {"x": 1})
        m = M.Netz.laden(p)
        x = np.array([0.5, 0.1, 0, 0, 1, 0, 0])
        np.testing.assert_allclose(n.vor(x), m.vor(x))
        self.assertEqual(oct(os.stat(p).st_mode & 0o777), "0o600")

    def test_netz_inferenz_schnell_und_begrenzt(self):
        import motorik as M
        n = M.Netz(seed=1)
        t = time.time()
        for i in range(2000):
            n.entscheide(30.0, -30.0, 10.0 + i)
        self.assertLess((time.time() - t) / 2000, 0.001)
        d = n.entscheide(100.0, 100.0, 5000.0)
        self.assertLessEqual(max(abs(d[0]), abs(d[1])), M.SCHRITT_MAX)

    def test_regler_nutzt_netz(self):
        import motorik as M
        r = RG.Regler(RG.Kal(-1, -1, 1, 1, True))
        r.netz = M.Netz(seed=2)
        ziel = {"ts": 99.9, "cx": 1100, "cy": 360, "w": 1280, "h": 720, "f": 992.0}
        out = r.schritt(100.0, (0, 0), ziel)
        self.assertTrue(out is None or isinstance(out, tuple))


class LernenTest(unittest.TestCase):
    def setUp(self):
        import collections
        import lernen
        import motorik as M
        self.M, self.L = M, lernen
        self.dir = tempfile.mkdtemp()
        self.t = [5000.0]

        class K:
            pass
        k = K()
        k.fehler = collections.deque(maxlen=2000)
        k.ziel = {"track": 1}
        k.regler = RG.Regler(RG.Kal(-1, -1, 1, 1, True))
        k.regler.zustand = "folgt"
        k.regler.letzter_fehler = (10.0, 0.0, 5000.0)
        k.regler.netz = M.Netz(seed=1)
        self.k = k
        self.lr = lernen.Lerner(k, uhr=lambda: self.t[0], verzeichnis=self.dir)

    def test_beispiel_wird_aufgezeichnet_und_ausgewertet(self):
        self.lr.beobachte(5000.0, (0.0, 0.0), (-9.0, 0.0), self.k.regler, 5, 1)
        for i in range(8):
            self.k.fehler.append((5001.2 + i * 0.2, 0.5, 0.1))
        self.t[0] = 5003.0
        self.lr.tick(5003.0)
        z = self.M.beispiele_lesen(os.path.join(self.dir, "beispiele.jsonl"))
        self.assertEqual(len(z), 1)
        self.assertTrue(z[0]["ok"])
        self.assertEqual(z[0]["cmd"], [-9, 0])
        self.assertEqual(oct(os.stat(os.path.join(self.dir, "beispiele.jsonl")).st_mode & 0o777), "0o600")

    def test_beispiel_ohne_gleiches_ziel_zaehlt_nicht(self):
        self.lr.beobachte(5000.0, (0.0, 0.0), (-9.0, 0.0), self.k.regler, 5, 1)
        self.k.fehler.append((5001.5, 0.0, 0.0))
        self.k.ziel = {"track": 2}
        self.lr.tick(5003.0)
        self.assertFalse(self.M.beispiele_lesen(os.path.join(self.dir, "beispiele.jsonl"))[0]["ok"])

    def test_s_wird_aus_betrieb_nachgezogen_ausreisser_ignoriert(self):
        P0 = {"S_pan": 1.0, "S_tilt": 1.0}
        bsp = [{"ok": True, "vor": [10, 0], "nach": [2.0, 0], "cmd": [-10, 0]} for _ in range(40)]
        bsp += [{"ok": True, "vor": [10, 0], "nach": [30.0, 0], "cmd": [-10, 0]} for _ in range(5)]        # Person gesprungen
        P, n = self.M.fit_mit_beispielen(P0, bsp)
        self.assertGreater(n, 30)
        self.assertLess(P["S_pan"], 1.0)             # zog Richtung 0,8
        self.assertGreater(P["S_pan"], 0.75)

    def test_schatten_uebernahme_nur_wenn_besser(self):
        import json
        n = self.M.Netz(seed=2)
        n.speichern(os.path.join(self.dir, "v007.json"), {"plant": {}})
        self.lr.shadow = {"version": 7, "n": 50, "r_act": 50 * 2.0, "r_kand": 50 * 1.99, "P": {"S_pan": 1, "S_tilt": 1}, "t": 0}
        self.lr._pruefe_schatten()
        self.assertIsNotNone(self.lr.shadow)                      # nur 0,5 % besser: nicht uebernehmen
        self.lr.shadow["r_kand"] = 50 * 1.5
        self.lr._pruefe_schatten()
        self.assertIsNone(self.lr.shadow)                         # 25 % besser: uebernommen
        self.assertEqual(json.load(open(os.path.join(self.dir, "aktiv.json")))["version"], 7)
        prot = open(os.path.join(self.dir, "lernprotokoll.jsonl")).read()
        self.assertIn("uebernommen", prot)

    def test_schatten_verwerfen_nach_max(self):
        self.lr.shadow = {"version": 9, "n": 250, "r_act": 250 * 1.0, "r_kand": 250 * 1.2, "P": {}, "t": 0}
        self.lr._pruefe_schatten()
        self.assertIsNone(self.lr.shadow)
        self.assertIn("verworfen", open(os.path.join(self.dir, "lernprotokoll.jsonl")).read())

    def test_sprecher_gewicht_lernt(self):
        for _ in range(30):
            self.lr.sprecher_ergebnis(80, True)
            self.lr.sprecher_ergebnis(20, False)
        import random
        random.seed(1)
        waehl = [self.lr.faktor() for _ in range(50)]
        self.assertGreater(waehl.count(80.0), 35)

    def test_kpi_zeile(self):
        self.lr.st["beispiele_gesamt"] = 12
        self.L._anhaengen(os.path.join(self.dir, "kpi.jsonl"), {"t": 5000, "zielfehler_mittel": 1.7, "lock_s_median": 1.1, "version": 5})
        z = self.lr.kpi_zeile()
        self.assertIn("1.7", z)
        self.assertIn("12 Beispiele", z)


class BlickwilleTest(unittest.TestCase):
    RATEN = {(-60, 15): 0.004, (60, 35): 0.002, (0, 15): 0.01}

    def test_rhythmus_abdeckung_ruhe(self):
        import blicksim as S
        r = S.lauf(self.RATEN, dauer_s=900, seed=3)
        ketten = r["kette"]
        self.assertLess(r["wechsel_je_min"], 8.0)                    # keine hektischen Sakkaden
        self.assertGreater(r["wechsel_je_min"], 2.0)                 # aber auch kein Starren
        ts = [k[0] for k in ketten]
        self.assertGreaterEqual(min(b - a for a, b in zip(ts, ts[1:])), 2.5 - 1e-6)
        self.assertGreaterEqual(len({k[3] for k in ketten}), 10)      # Neugier: viele verschiedene Zellen in 15 min
        self.assertTrue(any(k[1] == "RUHE" for k in ketten))
        self.assertGreater(r["ruhe_anteil"], 0.03)
        arten = {k[1] for k in ketten}
        self.assertTrue({"LOOK_DIR", "RUHE"} <= arten and arten & {"LOOK_AT", "LISTEN_TO"})

    def test_kein_dauerkreisen(self):
        import collections
        import blicksim as S
        r = S.lauf({}, dauer_s=900, seed=5)                          # leere Welt: nichts zu finden
        zellen = collections.Counter(k[3] for k in r["kette"] if k[1] == "LOOK_DIR")
        self.assertLess(max(zellen.values()), 0.35 * sum(zellen.values()))      # keine Zelle dominiert

    def test_mg_hat_vorrang(self):
        import blickwille as BW
        import random
        t = [1000.0]
        bw = BW.Blickwille(uhr=lambda: t[0], rng=random.Random(1), ordner=tempfile.mkdtemp())
        self.assertIsNotNone(bw.schritt(t[0], (0, 0), [], 1))
        t[0] += 20
        bw.mg_befehl(t[0])
        for i in range(100):
            t[0] += 0.5
            self.assertIsNone(bw.schritt(t[0], (0, 0), [], 1))        # 50 s lang schweigt der eigene Blickwille
        t[0] += 20
        self.assertIsNotNone(bw.schritt(t[0], (0, 0), [], 1))

    def test_andreas_spricht_bevorzugt_aber_nicht_dauerziel(self):
        import blickwille as BW
        import random
        wahl = {1: 0, 2: 0}
        for seed in range(200):
            t = [1000.0]
            bw = BW.Blickwille(uhr=lambda: t[0], rng=random.Random(seed), ordner=tempfile.mkdtemp())
            fz = [{"track": 1, "person_id": 1, "spricht": True, "neu": False, "pan_ort": -20.0, "tilt_ort": 15.0},
                  {"track": 2, "person_id": 2, "spricht": True, "neu": False, "pan_ort": 20.0, "tilt_ort": 15.0}]
            a = bw.schritt(t[0], (0, 15), fz, 1)
            if a and a["absicht"] in ("LOOK_AT", "LISTEN_TO"):
                wahl[a["ziel"]["person_id"]] += 1
        self.assertGreater(wahl[1], wahl[2] * 1.15)                   # Andreas bevorzugt
        self.assertGreater(wahl[2], 15)                               # aber nicht immer er

    def test_gewoehnung(self):
        import blickwille as BW
        import random
        t = [1000.0]
        bw = BW.Blickwille(uhr=lambda: t[0], rng=random.Random(1), ordner=tempfile.mkdtemp())
        h0 = bw._hab("p7", t[0])
        bw._gewoehne("p7", t[0])
        bw._gewoehne("p7", t[0])
        self.assertGreater(bw._hab("p7", t[0]), h0 + 0.5)
        self.assertLess(bw._hab("p7", t[0] + 600), 0.1)               # erholt sich

    def test_lernen_gewichte_versioniert_und_nur_bei_gewinn(self):
        import blickwille as BW
        import random
        d = tempfile.mkdtemp()
        t = [1000.0]
        bw = BW.Blickwille(uhr=lambda: t[0], rng=random.Random(1), ordner=d)
        bw.kand = bw.g.kopie()
        bw.kand.q["neugier"] = 0.9
        bw.ab = {"akt": [100, 30.0, 10], "kand": [100, 31.0, 10]}      # kaum besser -> verwerfen
        bw._kandidat_pruefen()
        self.assertIsNone(bw.kand)
        self.assertEqual(bw.g.version, 0)
        bw.kand = bw.g.kopie()
        bw.kand.q["neugier"] = 0.9
        bw.ab = {"akt": [100, 30.0, 10], "kand": [100, 45.0, 10]}      # deutlich besser, gleich ruhig -> uebernehmen
        bw._kandidat_pruefen()
        self.assertEqual(bw.g.version, 1)
        self.assertEqual(BW.Gewichte.laden(1, d).q["neugier"], 0.9)
        bw.kand = bw.g.kopie()
        bw.ab = {"akt": [100, 30.0, 10], "kand": [100, 50.0, 60]}      # besser, aber hektisch -> verwerfen
        bw._kandidat_pruefen()
        self.assertEqual(bw.g.version, 1)
        self.assertIn("uebernommen", open(os.path.join(d, "blicklernen.jsonl")).read())

    def test_ausloeser_lernen_steigen_und_fallen(self):
        import blickwille as BW
        g = BW.Gewichte()
        w0 = g.w("neugier")
        for _ in range(50):
            g.lernen("neugier", 0.0)
            g.lernen("sprecher", 1.0)
        self.assertLess(g.w("neugier"), w0)
        self.assertGreater(g.w("sprecher"), BW.PRIOR["sprecher"])


class SchirmeTest(unittest.TestCase):
    def st(self, bew):
        return {"schirm%d" % i: {"aktiv": True, "bewegung": b} for i, b in enumerate(bew)}

    def test_video_erst_nach_6s_und_nur_mit_retina_freigabe(self):
        import schirme
        sc = schirme.Schirme(ordner=tempfile.mkdtemp())
        h = {"zustand": "ok", "zeilen": ["Schirm 2: Video, Wiedergabe"], "live": [], "bild": []}
        sc.lies(100.0, self.st([0, 0.1, 0, 0]), h)
        self.assertFalse(sc.info[2]["video"])
        sc.lies(107.0, self.st([0, 0.1, 0, 0]), h)
        self.assertTrue(sc.info[2]["video"])
        self.assertEqual(sc.lies(108.0, self.st([0, 0.1, 0, 0]), {"zustand": "pause", "zeilen": []}), {})          # gesperrt/Pause: nichts ableiten
        self.assertEqual(sc.lies(109.0, self.st([0, 0.1, 0, 0]), {"zustand": "ok", "zeilen": ["Schirm 2: [hidden: sensitive]"]}).get(2), None)

    def test_ziele_nur_mit_blickpunkt_und_versionen(self):
        import schirme
        d = tempfile.mkdtemp()
        sc = schirme.Schirme(ordner=d)
        h = {"zustand": "ok", "zeilen": ["Schirm 3: Film"], "live": [], "bild": []}
        sc.lies(0.0, self.st([0, 0, 0.2, 0]), h)
        sc.lies(10.0, self.st([0, 0, 0.2, 0]), h)
        self.assertEqual(sc.ziele(), [])
        sc.setze(3, 40.0, 12.0)
        sc.setze(3, 42.0, 12.0)
        self.assertEqual(sc.ziele()[0][:3], (3, 42.0, 12.0))
        self.assertTrue(os.path.exists(os.path.join(d, "schirme-v001.json")) and os.path.exists(os.path.join(d, "schirme-v002.json")))

    def test_lernt_blickpunkt_aus_korrelation_ueberschreibt_aber_keine_handmessung(self):
        import schirme
        r = random.Random(4)
        sc = schirme.Schirme(ordner=tempfile.mkdtemp())
        for _ in range(60):
            b = max(0.0, r.gauss(0.05, 0.05))
            sc.probe((60, 15), 0.01 + 0.8 * b + r.gauss(0, 0.005), {1: b})            # dort sieht die Kamera das Schirmflackern
            sc.probe((-60, 15), 0.01 + r.gauss(0, 0.01), {1: b})
            sc.probe((0, 35), 0.01 + r.gauss(0, 0.01), {1: b})
        neu = sc.lerne()
        self.assertEqual(neu[0][0], 1)
        self.assertEqual((neu[0][1]["pan"], neu[0][1]["tilt"]), (60.0, 15.0))
        sc2 = schirme.Schirme(ordner=tempfile.mkdtemp())
        sc2.setze(1, 10.0, 10.0, "einmessen")
        sc2.korr = sc.korr
        self.assertEqual(sc2.lerne(), [])
        self.assertEqual(sc2.punkte["1"]["pan"], 10.0)

    def test_blickwille_schaut_video(self):
        import blickwille as BW
        t = [1000.0]
        gewaehlt = 0
        for seed in range(60):
            bw = BW.Blickwille(uhr=lambda: t[0], rng=random.Random(seed), ordner=tempfile.mkdtemp())
            bw.schirm_ziele = [(2, 70.0, 20.0, "Video")]
            a = bw.schritt(t[0], (0, 15), [], 1)
            if a and a["ziel"].get("schirm") == 2:
                gewaehlt += 1
                self.assertIn("Video auf Schirm 2", bw.zeile())
        self.assertGreater(gewaehlt, 12)                               # bevorzugt, aber nicht jedes Mal
        self.assertLess(gewaehlt, 55)


class SperreTest(unittest.TestCase):
    def setUp(self):
        import sperre
        self.S = sperre
        self.d = tempfile.mkdtemp()
        self.t = [1000.0]
        self.calls = []
        self.gesperrt = True

        def lauf(argv, timeout=15):
            self.calls.append(argv)
            if argv[:2] == ["loginctl", "list-sessions"]:
                return 0, "c1 %d andreas seat0\n" % os.getuid()
            if argv[:2] == ["loginctl", "show-session"] and "Class" in argv:
                return 0, "Class=user\nActive=yes\nType=wayland\n"
            if argv[:2] == ["loginctl", "show-session"]:
                return 0, "LockedHint=%s\n" % ("yes" if self.gesperrt else "no")
            if argv[:2] == ["loginctl", "unlock-session"]:
                self.gesperrt = False
                return 0, ""
            if argv[:1] == ["gdbus"]:
                return 0, "(uint64 %d,)" % getattr(self, "idle_ms", 600000)
            if argv[:2] == ["loginctl", "lock-session"]:
                self.gesperrt = True
                return 0, ""
            return 0, ""
        self.sp = sperre.Sperre(lauf=lauf, uhr=lambda: self.t[0], bdir=self.d)

    def freigabe(self):
        open(self.sp.freigabe, "w").write("Andreas 15.12.")

    def test_ohne_freigabe_inert(self):
        ok, t = self.sp.entsperren("x", True)
        self.assertFalse(ok)
        self.assertFalse(self.sp.aufschieben(2))
        self.assertFalse(any(c[0] == "loginctl" and c[1] == "unlock-session" for c in self.calls))
        self.assertFalse(any(c[0] == "leerlauf-wache" for c in self.calls))

    def test_notaus_schlaegt_freigabe(self):
        self.freigabe()
        open(self.sp.notaus, "w").write("x")
        self.assertFalse(self.sp.erlaubt())
        self.assertFalse(self.sp.entsperren("x", True)[0])

    def test_nie_zusperren_wenn_andreas_arbeitet(self):
        self.freigabe()
        sp = self.sp
        self.gesperrt = True
        ok, _ = sp.entsperren("Video", True)
        self.assertTrue(ok)
        self.idle_ms = 5000
        self.t[0] += 999
        sp.nachsehen(False)
        self.assertIsNone(sp.t_entsperrt)
        self.assertFalse(self.gesperrt)

    def test_entsperren_telegram_und_wieder_sperren(self):
        self.freigabe()
        ok, t = self.sp.entsperren("Video auf Schirm 2", True)
        self.assertTrue(ok)
        self.assertTrue(any(c[0] == "an-andreas" and "--nur-telegram" in c for c in self.calls))
        self.assertFalse(self.gesperrt)
        self.t[0] += 30
        self.sp.nachsehen(False)
        self.assertFalse(self.gesperrt)                              # noch in der 60-s-Frist
        self.t[0] += 40
        self.sp.nachsehen(False)
        self.assertTrue(self.gesperrt)                               # kein Video -> wieder gesperrt
        self.assertIn("gesperrt", open(self.sp.protokoll).read())

    def test_video_haelt_offen_bis_ende(self):
        self.freigabe()
        self.sp.entsperren("v", True)
        for _ in range(10):
            self.t[0] += 30
            self.sp.nachsehen(True)
        self.assertFalse(self.gesperrt)
        self.t[0] += 70
        self.sp.nachsehen(False)
        self.assertTrue(self.gesperrt)

    def test_neugier_nur_alle_60_min(self):
        self.freigabe()
        self.assertTrue(self.sp.entsperren("neugier", False)[0])
        self.sp.sperren("t")
        self.t[0] += 600
        self.assertFalse(self.sp.entsperren("neugier", False)[0])
        self.t[0] += 3100
        self.assertTrue(self.sp.entsperren("neugier", False)[0])

    def test_unlock_abgelehnt_wird_nicht_umgangen(self):
        self.freigabe()
        alt = self.sp.lauf
        self.sp.lauf = lambda argv, timeout=15: (1, "Authentication required") if argv[1] == "unlock-session" else alt(argv, timeout)
        ok, t = self.sp.entsperren("x", True)
        self.assertFalse(ok)
        self.assertIn("nicht umgangen", t)

    def test_aufschieben_befristet_und_telegram_nach_10_min(self):
        self.freigabe()
        self.assertTrue(self.sp.aufschieben(2, "Video"))
        self.assertTrue(any(c[:2] == ["leerlauf-wache", "--pause"] and c[2] == "10" for c in self.calls))
        for _ in range(40):
            self.t[0] += 30
            self.sp.aufschieben(2, "Video")
        tel = [c for c in self.calls if c[0] == "an-andreas"]
        self.assertEqual(len(tel), 1)                                # genau eine Zeile bei >10 min
        open(self.sp.notaus, "w").write("x")
        self.sp.notaus_pruefen()
        self.assertTrue(any(c[:2] == ["leerlauf-wache", "--weiter"] for c in self.calls))


class LageTest(unittest.TestCase):
    def szene(self, seed, versatz=0, rauschen=1.0):
        r = random.Random(seed)
        basis_r = [100 + 60 * math.sin(i / 3.0) + 40 * (i % 7 == 0) for i in range(60)]
        basis_c = [90 + 50 * math.cos(i / 5.0) + 30 * (i % 11 == 0) for i in range(64)]
        zr = [basis_r[(i + versatz) % 60] + r.gauss(0, rauschen) for i in range(36)]
        return {"r": [max(0, min(255, int(x))) for x in zr], "c": [max(0, min(255, int(x + r.gauss(0, rauschen)))) for x in basis_c]}

    def laufe(self, lg, t0, dauer, versatz, pose=(0.0, 15.0), start_seed=0):
        t = t0
        ev = None
        while t < t0 + dauer:
            if lg.pose is None or lg.pose != pose:
                lg.probe(t, pose, None, 0) if False else None
            e = lg.probe(t, pose, self.szene(int(t) + start_seed, versatz), 0)
            ev = ev or e
            t += 1.0
        return ev, t

    def test_stabile_lage_kein_fehlwechsel_und_wechsel_bei_tischbewegung(self):
        import lage
        lg = lage.Lagen(ordner=tempfile.mkdtemp(), start="stehen")
        ev, t = self.laufe(lg, 1000.0, 3600, 0)                          # eine Stunde dieselbe Szene
        self.assertIsNone(ev)
        self.assertEqual(lg.aktuell, "stehen")
        # Tisch faehrt: Szene bleibt 9 Zeilen versetzt -> an Zellen ohne Referenz der anderen Lage nur nach 150 s mit Sprung (vorlaeufiger Wechsel)
        ev, t = self.laufe(lg, t, 500, 9)
        self.assertIsNotNone(ev)
        self.assertEqual(ev["wechsel"], ("stehen", "sitzen"))
        ev2, t = self.laufe(lg, t, 1200, 9)                              # in der neuen Lage kein Flattern (Hysterese + Bestaetigung)
        self.assertIsNone(ev2)
        ev3, t = self.laufe(lg, t, 900, 0)                               # Tisch faehrt zurueck: gespeicherte Stehen-Szene wird erkannt
        self.assertIsNotNone(ev3)
        self.assertEqual(lg.aktuell, "stehen")

    def test_szenenwechsel_ohne_zweite_lage_lernt_keine_falsche_beschriftung(self):
        import lage
        lg = lage.Lagen(ordner=tempfile.mkdtemp(), start="stehen")
        self.laufe(lg, 1000.0, 600, 0)
        n0 = len(lg.d["lagen"]["stehen"]["refs"])
        # Kamera wird versetzt, Kopf besucht ZUSAETZLICH neue Zellen: darunter duerfen unter dem Namen 'stehen' keine Referenzen entstehen
        t = 1600.0
        for i in range(120):
            lg.probe(t, (0.0, 15.0), self.szene(i, 20), 0)
            t += 1.0
        for i, pose in enumerate([(30.0, 15.0), (60.0, 15.0), (90.0, 15.0)]):
            for k in range(8):
                lg.probe(t, pose, self.szene(i + k, 20), 0)
                t += 1.0
        refs = lg.d["lagen"][lg.aktuell]["refs"]
        for key in ("30,20", "60,20", "90,20", "30,10", "60,10", "90,10"):
            if lg.aktuell == "stehen":
                self.assertNotIn(key, refs)

    def test_handlabel_hat_vorrang_und_bereinigt(self):
        import lage
        lg = lage.Lagen(ordner=tempfile.mkdtemp(), start="stehen")
        self.laufe(lg, 1000.0, 300, 0)                                    # Szene A unter 'stehen' gelernt (war in Wahrheit 'sitzen')
        lg.manuell("sitzen", 1300.0)                                       # Andreas/Claude: das ist sitzen
        self.assertEqual(lg.aktuell, "sitzen")
        self.assertIn("0,20", lg.d["lagen"]["sitzen"]["refs"])             # aktuelle Szene = Referenz von 'sitzen'
        self.assertNotIn("0,20", lg.d["lagen"]["stehen"]["refs"])          # falsch beschriftete Referenz entfernt
        ev, t = self.laufe(lg, 1400.0, 280, 9)                             # kurze Abweichung (<5 min) hebt die Beschriftung nicht auf
        self.assertIsNone(ev)
        self.assertEqual(lg.aktuell, "sitzen")

    def test_bereinigen_entfernt_gleiche_referenzen_beider_lagen(self):
        import lage
        lg = lage.Lagen(ordner=tempfile.mkdtemp(), start="stehen")
        sig = self.szene(1, 0)
        for l in lage.LAGEN:
            lg.d["lagen"][l]["refs"]["0,10"] = {"r": [float(x) for x in sig["r"]], "c": [float(x) for x in sig["c"]], "n": 5}
        lg.d["lagen"]["stehen"]["refs"]["30,10"] = {"r": [float(x) for x in sig["r"]], "c": [float(x) for x in sig["c"]], "n": 5}
        self.assertEqual(lg.bereinigen(), 1)
        self.assertIn("30,10", lg.d["lagen"]["stehen"]["refs"])

    def test_personen_im_bild_zaehlen_nicht(self):
        import lage
        lg = lage.Lagen(ordner=tempfile.mkdtemp(), start="stehen")
        for t in range(1000, 1100):
            lg.probe(float(t), (0.0, 15.0), self.szene(t, 0), 0)
        n0 = lg.stat["proben"]
        for t in range(1100, 1300):
            lg.probe(float(t), (0.0, 15.0), self.szene(t, 15), 1)           # mit Gesicht im Bild: Profil verfaelscht -> ignoriert
        self.assertEqual(lg.stat["proben"], n0)
        self.assertEqual(lg.aktuell, "stehen")

    def test_lage_zustand_wird_getauscht(self):
        import kopfd
        import blickwille as BW
        d = tempfile.mkdtemp()
        import lage
        lg = lage.Lagen(ordner=d, start="stehen")

        class F:
            pass
        f = F()
        f.lagen = lg
        f.blick = BW.Blickwille(ordner=d)
        f.status_text = {}
        f.lage_meldung = None
        f.schirme = None
        f.lage_wechseln = lambda neu, grund: kopfd.Kopfd.lage_wechseln(f, neu, grund)
        f.lage_laden = lambda: kopfd.Kopfd.lage_laden(f)
        f.lage_speichern_fuer = lambda l: kopfd.Kopfd.lage_speichern_fuer(f, l)
        f.blick.fund = {(30, 35): 5}
        f.lage_wechseln("sitzen", "test")
        self.assertEqual(f.blick.fund, {})                                      # sitzen: eigene (leere) Karte
        f.blick.fund = {(0, 15): 2}
        f.lage_wechseln("stehen", "test")
        self.assertEqual(f.blick.fund, {(30, 35): 5})                           # stehen: seine Karte ist zurueck
        f.lage_wechseln("sitzen", "test")
        self.assertEqual(f.blick.fund, {(0, 15): 2})
        self.assertIn("Sitzen", f.lage_meldung[1])


class SelbstheilungTest(unittest.TestCase):
    def test_kopf_sucht_nach_umstecken_neu(self):
        import uvc
        pos = {"gone": False}
        knoten = ["/dev/null"]
        offene = []
        alt = (uvc.get, uvc.set_)

        def fake_get(fd, cid):
            if pos["gone"] and os.readlink("/proc/self/fd/%d" % fd) == "/dev/null":
                raise OSError(19, "No such device")
            return 5 * uvc.PRO_GRAD
        uvc.get = fake_get
        uvc.set_ = lambda fd, cid, v: None
        try:
            k = uvc.Kopf(finder=lambda: knoten[0])
            offene.append(k.fd)
            self.assertEqual(k.lies(), (5.0, 5.0))
            pos["gone"] = True
            knoten[0] = "/dev/zero"                                      # neuer Knoten nach dem Umstecken
            self.assertEqual(k.lies(), (5.0, 5.0))                       # kein Fehler: neu gesucht und neu geoeffnet
            self.assertEqual(k.neuoeffnungen, 1)
            self.assertEqual(k.node, "/dev/zero")
            knoten[0] = None                                             # Kamera gerade abgezogen
            k._zu()
            with self.assertRaises(uvc.KopfWeg):
                k.lies()
            knoten[0] = "/dev/null"
            pos["gone"] = False
            self.assertEqual(k.lies(), (5.0, 5.0))                       # wieder da: Dienst laeuft weiter
        finally:
            uvc.get, uvc.set_ = alt

    def test_start_ohne_kamera_wirft_nicht(self):
        import uvc
        k = uvc.Kopf(finder=lambda: None)
        self.assertIsNone(k.fd)


class SeriennummerTest(unittest.TestCase):
    def baue(self, serial, port):
        wurzel = tempfile.mkdtemp()
        usb = os.path.join(wurzel, "devices/pci/usb5/" + port)
        os.makedirs(os.path.join(usb, port + ":1.0/video4linux/video0"))
        open(os.path.join(usb, "idVendor"), "w").write("328f")
        if serial:
            open(os.path.join(usb, "serial"), "w").write(serial)
        v = os.path.join(wurzel, "class/video4linux/video0")
        os.makedirs(os.path.dirname(v))
        os.makedirs(v)
        open(os.path.join(v, "name"), "w").write("EMEET PIXY: EMEET PIXY")
        open(os.path.join(v, "index"), "w").write("0")
        os.symlink(os.path.join(usb, port + ":1.0"), os.path.join(v, "device"))
        return wurzel

    def test_id_haengt_an_der_seriennummer_nicht_am_port(self):
        sys.path.insert(0, "/home/andreas/vision")
        import freigabe as F
        F._KC["v"] = None
        a = F.kameras(self.baue("A260801001002688", "5-1.4"))[0][0]["id"]
        b = F.kameras(self.baue("A260801001002688", "1-3"))[0][0]["id"]
        self.assertEqual(a, b)                                           # anderer Port, gleiche Id
        c = F.kameras(self.baue("ANDERE-KAMERA-123", "5-1.4"))[0][0]["id"]
        d = F.kameras(self.baue("ANDERE-KAMERA-123", "1-3"))[0][0]["id"]
        self.assertNotEqual(c, d)                                        # nicht gelistete Geraete bleiben portgebunden (neue Geraete starten gesperrt)
        self.assertNotEqual(a, c)


class LernschutzTest(unittest.TestCase):
    def blick(self):
        import blickwille as BW
        t = [1000.0]
        bw = BW.Blickwille(uhr=lambda: t[0], rng=random.Random(1), ordner=tempfile.mkdtemp())
        return bw, t

    def abschluss(self, bw, t, ausl, gef=False):
        bw.aktuell = {"t": t[0] - 10, "bis": t[0], "absicht": "LOOK_DIR", "grund": "x", "ziel": {"pan": 0.0, "tilt": 0.0}, "ausloeser": ausl, "gefunden": gef, "mg": False, "arm": "akt", "zelle": None}
        bw._abschliessen(bw.aktuell, t[0])

    def test_sinn_aus_kein_lernen(self):
        bw, t = self.blick()
        bw.t_gesicht = bw.t_stimme = t[0]
        q0 = bw.g.q["sprecher"]
        bw.sinne["hoeren"] = False
        for _ in range(20):
            self.abschluss(bw, t, "sprecher")
        self.assertEqual(bw.g.q["sprecher"], q0)
        self.assertEqual(bw.uebersprungen["sinn_hoeren_aus"], 20)
        bw.sinne["hoeren"] = True
        for _ in range(20):
            self.abschluss(bw, t, "sprecher")
        self.assertLess(bw.g.q["sprecher"], q0)

    def test_leerer_raum_kein_lernen(self):
        bw, t = self.blick()
        t[0] += 3600                                                    # eine Stunde weder Gesicht noch Stimme
        q0 = bw.g.q["neugier"]
        for _ in range(50):
            self.abschluss(bw, t, "neugier")
        self.assertEqual(bw.g.q["neugier"], q0)
        self.assertGreater(bw.uebersprungen["niemand_da"], 0)

    def test_blind_aber_stimmen_kein_absenken_wohl_aber_anheben(self):
        bw, t = self.blick()
        bw.t_gesicht = t[0] - 1500                                      # seit 25 min kein Gesicht
        bw.t_stimme = t[0]
        q0 = bw.g.q["sprecher"]
        for _ in range(30):
            self.abschluss(bw, t, "sprecher", gef=False)
        self.assertEqual(bw.g.q["sprecher"], q0)
        self.abschluss(bw, t, "sprecher", gef=True)
        self.assertGreater(bw.g.q["sprecher"], q0)


class AbsichtTest(unittest.TestCase):
    def test_absichten(self):
        import absicht as A
        self.assertEqual(A.parse("schau zu Andreas"), {"cmd": "schau", "ziel": "zu andreas"})
        self.assertEqual(A.parse("hör zum Sprecher"), {"cmd": "schau", "ziel": "zu sprecher"})
        self.assertEqual(A.parse("Schau nach links")["ziel"], "links")
        self.assertEqual(A.parse("ruh dich aus")["cmd"], "ruhe")
        self.assertEqual(A.parse("such")["cmd"], "suchen")
        self.assertEqual(A.parse("verfolge Person 2")["ziel"], "zu Person unbekannt 2")
        self.assertIsNone(A.parse("Wie wird das Wetter"))
        self.assertEqual(A.parse("schau auf den Bildschirm, da laeuft ein Video"), {"cmd": "sperre", "wert": "video"})

    def test_gesten_und_stimme_absichten(self):
        import absicht as A
        self.assertEqual(A.parse("nicke"), {"cmd": "bewegung", "wert": "nicken"})
        self.assertEqual(A.parse("Ja"), {"cmd": "bewegung", "wert": "nicken"})
        self.assertEqual(A.parse("schüttle den Kopf"), {"cmd": "bewegung", "wert": "schuetteln"})
        self.assertEqual(A.parse("nein"), {"cmd": "bewegung", "wert": "schuetteln"})
        self.assertEqual(A.parse("mach Winken"), {"cmd": "bewegung", "wert": "winken"})
        self.assertEqual(A.parse("lerne Bewegung Winken: links 10, rechts 10, dann nicken"), {"cmd": "bewegung", "wert": "lerne", "name": "winken", "koerper": "links 10, rechts 10, dann nicken"})
        self.assertEqual(A.parse("vergiss die Bewegung Winken"), {"cmd": "bewegung", "wert": "vergiss", "name": "winken"})
        self.assertEqual(A.parse("sag: Guten Abend, Andreas! Schau mal."), {"cmd": "sprich", "text": "Guten Abend, Andreas! Schau mal."})
        self.assertEqual(A.parse("prüf deine Stimme"), {"cmd": "stimme", "wert": "pruefen"})
        self.assertEqual(A.parse("schau zu Andreas")["cmd"], "schau")                   # Blick-Absichten unveraendert
        self.assertIsNone(A.parse("Wie wird das Wetter"))


class ObjekteTest(unittest.TestCase):
    """Objektblick ("schau auf die Tasse"): Klassenkarte, Absicht, Zielwahl, Nachbereitung, Nicht-im-Bild, Richtung, Budget, Befehl; Erkenner als Attrappe, nie ein Bild"""
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def test_klassenkarte(self):
        import objekte as OB
        self.assertEqual(len(OB.COCO), 80)
        self.assertEqual(set(OB.DEUTSCH), set(OB.COCO))
        for w, k in (("Tasse", "cup"), ("die Tasse", "cup"), ("Tassen", "cup"), ("Kaffeetasse", "cup"), ("Flasche", "bottle"), ("Handy", "cell phone"), ("mein Buch", "book"),
                     ("Tastatur", "keyboard"), ("den Laptop", "laptop"), ("Maus", "mouse"), ("Stuhl", "chair"), ("Pflanze", "potted plant"), ("Uhr", "clock"),
                     ("Schere", "scissors"), ("Bär", "bear"), ("keyboard", "keyboard"), ("cell phone", "cell phone"), ("rote Flasche", "bottle"), ("Blumentopf", "potted plant")):
            self.assertEqual(OB.klasse(w), k, w)
        for w in ("Andreas", "", "links", "mich", "Wetter", "Person 2", "Dingsbums"):
            self.assertIsNone(OB.klasse(w), w)
        self.assertEqual(OB.deutsch("potted plant"), "Pflanze")

    def test_absicht_objekte(self):
        import absicht as A
        self.assertEqual(A.parse("schau auf die Tasse"), {"cmd": "objekt", "name": "Tasse", "klasse": "cup"})
        self.assertEqual(A.parse("sieh dir das Buch an"), {"cmd": "objekt", "name": "Buch", "klasse": "book"})
        self.assertEqual(A.parse("zeig mir die Tastatur"), {"cmd": "objekt", "name": "Tastatur", "klasse": "keyboard"})
        self.assertEqual(A.parse("schau mal auf den Laptop")["klasse"], "laptop")
        self.assertEqual(A.parse("such die Flasche")["klasse"], "bottle")
        self.assertEqual(A.parse("wo ist mein Handy?")["klasse"], "cell phone")
        self.assertEqual(A.parse("guck mal zur Pflanze")["klasse"], "potted plant")
        # bisherige Absichten unveraendert
        self.assertEqual(A.parse("schau zu Andreas"), {"cmd": "schau", "ziel": "zu andreas"})
        self.assertEqual(A.parse("Schau nach links")["ziel"], "links")
        self.assertEqual(A.parse("schau auf den Bildschirm, da laeuft ein Video"), {"cmd": "sperre", "wert": "video"})
        self.assertEqual(A.parse("such")["cmd"], "suchen")
        self.assertEqual(A.parse("verfolge Person 2")["ziel"], "zu Person unbekannt 2")
        self.assertEqual(A.parse("zeig Winken"), {"cmd": "bewegung", "wert": "winken"})
        self.assertEqual(A.parse("schau auf mich")["cmd"], "schau")
        self.assertEqual(A.parse("schau auf das Dingsbums")["cmd"], "schau")
        self.assertIsNone(A.parse("Wie wird das Wetter"))

    def test_ziel_groesstes_objekt(self):
        import objekte as OB
        dets = [("Tasse", "cup", (10, 10, 40, 40), 0.9), ("Tasse", "cup", (300, 100, 80, 90), 0.6), ("Tastatur", "keyboard", (0, 200, 400, 120), 0.95)]
        self.assertEqual(OB.ziel_fuer("Tasse", dets)[2], (300, 100, 80, 90))
        self.assertEqual(OB.ziel_fuer("cup", dets)[2], (300, 100, 80, 90))
        self.assertEqual(OB.ziel_fuer("Tastatur", dets)[1], "keyboard")
        self.assertIsNone(OB.ziel_fuer("Flasche", dets))
        self.assertIsNone(OB.ziel_fuer("Andreas", dets))
        dets2 = [("Tasse", "cup", (10, 10, 60, 60), 0.9), ("Tasse", "cup", (300, 100, 65, 65), 0.6)]
        self.assertEqual(OB.ziel_fuer("Tasse", dets2, vorher=(12, 12, 60, 60))[2], (10, 10, 60, 60), "Klebrigkeit: das bisherige Ziel gewinnt gegen ein kaum groesseres")
        self.assertEqual(OB.ziel_fuer("Tasse", dets2)[2], (300, 100, 65, 65))

    def test_nachbereiten_mit_nms(self):
        import objekte as OB
        roh = np.zeros((84, 8400), np.float32)

        def setze(i, cx, cy, bw, bh, k, c):
            roh[0:4, i] = (cx, cy, bw, bh)
            roh[4 + k, i] = c
        setze(0, 320, 200, 100, 120, 41, 0.9)    # cup
        setze(1, 324, 204, 100, 120, 41, 0.7)    # dieselbe Tasse nochmal -> NMS
        setze(2, 100, 300, 240, 60, 66, 0.5)     # keyboard
        setze(3, 500, 300, 50, 50, 39, 0.2)      # bottle unter der Schwelle
        e = OB.nachbereiten(roh, sk=0.5, w=1280, h=720)           # Bild 1280x720 lag mit Faktor 0.5 in der 640er Eingabe
        self.assertEqual([x[1] for x in e], ["keyboard", "cup"])   # nach Flaeche absteigend, je Klasse ein Kasten
        self.assertEqual([x[0] for x in e], ["Tastatur", "Tasse"])
        self.assertEqual(e[1][2], (540.0, 280.0, 200.0, 240.0))   # (320-50)/0.5, (200-60)/0.5, 100/0.5, 120/0.5
        self.assertAlmostEqual(e[1][3], 0.9, places=3)
        self.assertEqual(OB.nachbereiten(np.zeros((1, 84, 8400), np.float32), 1.0, 640, 640), [])

    def test_nicht_im_bild_und_ablauf(self):
        import objekte as OB
        t = [1000.0]
        ob = OB.Objektblick(wunsch_datei=os.path.join(self.d, "bild.wunsch"), uhr=lambda: t[0])
        self.assertFalse(ob.aktiv())
        self.assertFalse(ob.braucht_erkennung())
        ob.starte("Tasse", "cup", 60.0)
        self.assertTrue(ob.aktiv())
        self.assertEqual(os.stat(ob.wunsch_datei).st_mode & 0o777, 0o600)
        w = json.load(open(ob.wunsch_datei))
        self.assertEqual(w["klasse"], "cup")
        self.assertAlmostEqual(w["bis"], 1060.0)
        t[0] += 0.5
        self.assertIsNone(ob.verarbeite([("Tastatur", "keyboard", (0, 200, 400, 120), 0.9), ("Laptop", "laptop", (300, 50, 200, 150), 0.8)], ts=t[0] - 0.1, w=640, h=360))
        self.assertIsNone(ob.treffer)
        self.assertEqual(ob.bilder, 1)
        self.assertEqual(ob.gesehen_namen(3), ["Tastatur", "Laptop"])
        st = ob.stand()
        self.assertTrue(st["aktiv"])
        self.assertEqual(st["ziel"], "Tasse")
        self.assertIsNone(st["treffer"])
        self.assertEqual(st["gesehen_zaehler"], {"Tastatur": 1, "Laptop": 1})
        ob.beende("nicht im Bild")
        self.assertFalse(ob.aktiv())
        self.assertFalse(os.path.exists(ob.wunsch_datei))
        self.assertEqual(ob.grund, "nicht im Bild")
        ob.starte("Buch", "book", 60.0)
        t[0] += 61.0
        self.assertFalse(ob.aktiv(), "nach 60 s laeuft der Wunsch ab")
        self.assertEqual(ob.grund, "abgelaufen")
        self.assertFalse(os.path.exists(ob.wunsch_datei))

    def test_treffer_und_richtung(self):
        import objekte as OB
        import types
        t = [2000.0]
        ob = OB.Objektblick(uhr=lambda: t[0])
        ob.starte("Tasse", "cup", 60.0)
        tr = ob.verarbeite([("Tasse", "cup", (400.0, 180.0, 80.0, 90.0), 0.8), ("Tasse", "cup", (10.0, 10.0, 20.0, 20.0), 0.9)], ts=1999.9, w=640, h=360)
        self.assertEqual((tr["cx"], tr["cy"]), (440.0, 225.0))
        self.assertEqual(tr["klasse"], "cup")
        self.assertTrue(ob.ereignis.is_set())
        self.assertEqual(ob.stand()["treffer"]["box"], (400.0, 180.0, 80.0, 90.0))
        kal = types.SimpleNamespace(pan_vz=-1.0, tilt_vz=-1.0, pan_skala=1.05, tilt_skala=0.94)
        pan, tilt = OB.richtung(tr, (10.0, 5.0), kal, f_face=992.0, w_face=1280)
        ex, ey = RG.winkelfehler(440.0, 225.0, 640, 360, 496.0)            # Brennweite 992 px bei 1280 -> 496 px bei 640
        self.assertGreater(ex, 10.0)
        self.assertAlmostEqual(pan, round(10.0 + ex * -1.0 / 1.05, 1))
        self.assertAlmostEqual(tilt, round(5.0 + ey * -1.0 / 0.94, 1))
        self.assertEqual(OB.richtung(dict(tr, cx=320.0, cy=180.0), (10.0, 5.0), kal, 992.0, 1280), (10.0, 5.0), "Bildmitte: keine Aenderung")
        self.assertEqual(OB.richtung(dict(tr, cx=320.0, cy=180.0), (10.0, 5.0), kal), (10.0, 5.0), "ohne Gesichtsnachricht: Vorgabe 0.775 * Breite")

    def test_budget_erkenner_nur_bei_wunsch(self):
        """der Erkenner laeuft nur, solange ein Objektwunsch aktiv ist, und hoechstens 3x je Sekunde (so entscheidet kopfd.bild_loop je Bild)"""
        import objekte as OB
        t = [3000.0]
        ob = OB.Objektblick(uhr=lambda: t[0])

        class Erkenner:
            n = 0

            def erkenne(self, frame):
                self.n += 1
                return [("Tastatur", "keyboard", (0, 0, 100, 50), 0.9)]
        det = Erkenner()

        def bild(dt):
            t[0] += dt
            if ob.braucht_erkennung():
                ob.verarbeite(det.erkenne(None), t[0], 640, 360)
        for _ in range(10):
            bild(0.5)
        self.assertEqual(det.n, 0, "ohne Wunsch kein Erkennerlauf")
        ob.starte("Tasse", "cup", 10.25)                    # bis 3015.25 (nicht auf einer Taktgrenze: Gleitkomma)
        for _ in range(5):
            bild(0.1)                                       # 3005.1 .. 3005.5: Lauf bei 3005.1 und 3005.5 (>= 0.33 s Abstand)
        self.assertEqual(det.n, 2)
        for _ in range(20):
            bild(0.5)                                       # 3006.0 .. 3015.5 zu 2 Bildern/s: 19 Bilder bis 3015.0, danach abgelaufen
        self.assertEqual(det.n, 21)
        self.assertFalse(ob.aktiv())
        self.assertEqual(ob.grund, "abgelaufen")
        for _ in range(10):
            bild(0.5)
        self.assertEqual(det.n, 21, "nach dem Wunsch kein Erkennerlauf mehr")

    def test_objekt_befehl_mit_attrappe(self):
        """befehle.objekt_befehl mit Fake-Kopfd und Fake-Erkenner: Treffer -> ok; nur andere Objekte -> "nicht im Bild"; unbekannt -> Fehler; keine Bilder -> "kein Bild";
        waehrend des Wartens ist das Lock frei (sonst kaeme kein Bild an)"""
        import objekte as OB
        import befehle as BF
        import threading
        d = FakeKopfd(self.d)
        d.objekte = OB.Objektblick(wunsch_datei=os.path.join(self.d, "bild.wunsch"))

        class Erkenner:
            ms_letzte = 12.3

            def laden(self):
                return True
        d.detektor = Erkenner()
        d.hole_detektor = lambda: d.detektor

        def liefere(dets, n=2, pause=0.15):
            def lauf():
                for _ in range(n):
                    time.sleep(pause)
                    with d.lock:
                        if d.objekte.braucht_erkennung():
                            d.objekte.verarbeite(dets, time.time(), 640, 360)
            threading.Thread(target=lauf, daemon=True).start()
        r = BF.objekt_befehl(d, {"name": "Andreas"})
        self.assertFalse(r["ok"])
        self.assertIn("kenne das Objekt nicht", r["fehler"])
        liefere([("Tasse", "cup", (400.0, 180.0, 80.0, 90.0), 0.8), ("Tastatur", "keyboard", (0, 200, 400, 120), 0.9)])
        r = BF.objekt_befehl(d, {"name": "Tasse", "warte_s": 2.0})
        self.assertTrue(r["ok"], r)
        self.assertEqual((r["klasse"], r["schaut_auf"], r["haelt_s"]), ("cup", "Tasse", 60))
        self.assertGreaterEqual(r["bilder"], 1)
        self.assertIn("Tastatur", r["gesehen"])
        self.assertEqual(r["box"], [400.0, 180.0, 80.0, 90.0])
        self.assertTrue(d.objekte.aktiv())
        self.assertFalse(d.regler.suche_erlaubt)
        d.objekte.beende("test")
        liefere([("Tastatur", "keyboard", (0, 200, 400, 120), 0.9)], n=3, pause=0.4)   # >= 0.33 s Abstand, sonst haelt der Takt die Bilder zurueck
        r = BF.objekt_befehl(d, {"name": "Buch", "warte_s": 3.0})
        self.assertFalse(r["ok"])
        self.assertEqual(r["grund"], "nicht im Bild")
        self.assertGreaterEqual(r["bilder"], 1)
        self.assertIn("Tastatur", r["gesehen"])
        self.assertFalse(d.objekte.aktiv(), "ohne explizite Sekunden endet der Wunsch, wenn das Objekt nicht da ist")
        self.assertFalse(os.path.exists(d.objekte.wunsch_datei))
        self.assertTrue(d.regler.suche_erlaubt)
        r = BF.objekt_befehl(d, {"name": "Uhr", "warte_s": 0.3})
        self.assertFalse(r["ok"])
        self.assertTrue(r["grund"].startswith("kein Bild"), r)
        self.assertEqual(r["bilder"], 0)
        liefere([("Tasse", "cup", (400.0, 180.0, 80.0, 90.0), 0.8)])
        r = BF.absicht_befehl(d, {"text": "schau auf die Tasse"})
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["absicht"], {"cmd": "objekt", "name": "Tasse", "klasse": "cup"})
        d.objekte.beende("test")


class UvcTest(unittest.TestCase):
    def test_grenzen_der_kopf_klasse(self):
        import uvc
        self.assertGreater(uvc.TILT_SICHER_MIN_G, -85)
        self.assertEqual(uvc.PRO_GRAD, 3600)


class BewegungTest(unittest.TestCase):
    def fahre(self, b, bis=20.0, dt=0.1):
        t, sent = 0.0, []
        while t < bis:
            t = round(t + dt, 3)
            p = b.tick(t)
            if p is not None:
                sent.append((t, p))
        return sent

    def test_fahrt_in_einzelschritten_ohne_sprung(self):
        b = BW.Bewegung(0, 8)
        b.ziel(30, 8, "blick")
        sent = self.fahre(b, 6.0)
        self.assertEqual(sent[-1][1], (30.0, 8.0))
        self.assertLessEqual(b.max_sprung, 2.0)                                 # nie mehr als 2 Grad je Takt: kein Ruck
        self.assertGreaterEqual(len(sent), 15)
        self.assertFalse(b.unterwegs())
        self.assertGreater(sent[-1][0], 30.0 / BW.TEMPO["blick"][0])            # weich: anfahren und bremsen kosten Zeit
        self.assertLess(sent[-1][0], 4.5)
        self.assertEqual(b.fahrten, 1)

    def test_tempo_ruhig_langsamer_als_blick(self):
        a, c = BW.Bewegung(), BW.Bewegung()
        a.ziel(20, 0, "ruhig")
        c.ziel(20, 0, "blick")
        ta, tc = self.fahre(a, 10)[-1][0], self.fahre(c, 10)[-1][0]
        self.assertGreater(ta, tc)
        self.assertAlmostEqual(ta, 20 / BW.TEMPO["ruhig"][0], delta=1.0)

    def test_zielwechsel_mitten_in_der_fahrt(self):
        b = BW.Bewegung()
        b.ziel(40, 0)
        for i in range(1, 11):
            b.tick(i * 0.1)
        self.assertGreater(b.ist[0], 0)
        b.ziel(0, 0)                                                            # umkehren: neu anfahren
        self.assertEqual(b.v, 0.0)
        for i in range(1, 80):
            b.tick(1.0 + i * 0.1)
        self.assertEqual(b.ist, (0.0, 0.0))
        self.assertLessEqual(b.max_sprung, 2.0)

    def test_pose_bei_und_sync(self):
        b = BW.Bewegung()
        b.ziel(10, 0, "blick")
        self.fahre(b, 3.0)
        self.assertEqual(b.ist, (10.0, 0.0))
        p = b.pose_bei(0.4)                                                     # Bild von t=0,4 gehoert zur Lage von t=0,15 (Motorverzoegerung)
        self.assertLess(p[0], 10.0)
        self.assertGreaterEqual(p[0], 0.0)
        self.assertEqual(b.pose_bei(99.0), (10.0, 0.0))
        self.assertFalse(b.sync((10.4, 0.3)))
        self.assertTrue(b.sync((25.0, 0.0)))                                    # jemand anders hat bewegt
        self.assertEqual(b.ist, (25.0, 0.0))
        b.ziel(25, 0)
        self.assertFalse(b.unterwegs())

    def test_kein_schritt_ohne_ziel(self):
        b = BW.Bewegung(3, 3)
        self.assertIsNone(b.tick(1.0))
        self.assertEqual(b.stand()["schritte"], 0)

    def geste(self, b, name, basis=(0.0, 0.0)):
        plan = GE.absolut(GE.Bibliothek(os.path.join(tempfile.mkdtemp(), "g.json")).hole(name), basis)
        self.assertTrue(b.folge(plan, name))
        t, sent = 0.0, []
        while t < 8.0 and (b.geste_laeuft() or b.unterwegs()):
            t = round(t + 0.1, 3)
            p = b.tick(t)
            if p is not None:
                sent.append((t, p))
        return t, sent

    def test_nicken_kehrt_zurueck_und_ruckelt_nicht(self):
        b = BW.Bewegung(10, 4)
        dauer, sent = self.geste(b, "nicken", (10.0, 4.0))
        tilts = [p[1] for _, p in sent]
        self.assertGreaterEqual(max(abs(x - 4.0) for x in tilts), 4.0)               # sichtbar: mindestens 4 Grad Ausschlag
        self.assertEqual(sent[-1][1], (10.0, 4.0))                                      # zurueck in die Ausgangslage
        self.assertLessEqual(b.max_sprung, 3.0)                                         # Geste darf 3 Grad je Takt, mehr nicht
        self.assertLess(dauer, 3.0)
        self.assertFalse(b.geste_laeuft())
        self.assertEqual(b.stand()["gesten"], 1)
        self.assertIsNone(b.stand()["geste"])

    def test_schuetteln_beide_seiten(self):
        b = BW.Bewegung(0, 0)
        _, sent = self.geste(b, "schuetteln")
        pans = [p[0] for _, p in sent]
        self.assertLessEqual(min(pans), -6.0)
        self.assertGreaterEqual(max(pans), 6.0)
        self.assertEqual(sent[-1][1], (0.0, 0.0))

    def test_regler_pausiert_waehrend_geste(self):
        b = BW.Bewegung(0, 0)
        b.folge(GE.absolut(GE.FEST["nicken"] + [(0, 0, "geste", 0.0)], (0.0, 0.0)), "nicken")
        b.tick(0.1)
        b.ziel(30, 0, "blick")                                                          # Regler will weg: ignoriert, solange die Geste laeuft
        self.assertNotEqual(b.soll, (30.0, 0.0))
        self.assertTrue(b.geste_laeuft())
        b.stopp()
        self.assertFalse(b.geste_laeuft())
        self.assertFalse(b.unterwegs())
        b.ziel(30, 0, "blick")
        self.assertEqual(b.soll, (30.0, 0.0))


class GestenTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.lib = GE.Bibliothek(os.path.join(self.d, "gesten.json"))

    def test_wortgrammatik(self):
        s = GE.parse_koerper("links 10, rechts 10, dann nicken", self.lib.bekannt())
        self.assertEqual(s[0][:2], (-10, 0))
        self.assertEqual(s[1][:2], (10, 0))
        self.assertEqual(len(s), 2 + len(GE.FEST["nicken"]) + 1)
        s = GE.parse_koerper("hoch 5 langsam, warte 1, 2x schuetteln", self.lib.bekannt())
        self.assertEqual(s[0], (0, 5.0, "blick", 1.0))                                 # 'warte' haengt am vorigen Schritt
        self.assertEqual(len(s), 1 + 2 * (len(GE.FEST["schuetteln"]) + 1))
        self.assertEqual(GE.parse_koerper("rechts 90", {})[0][0], GE.MAX_GRAD)          # Grad gedeckelt
        with self.assertRaises(ValueError):
            GE.parse_koerper("tanze samba", self.lib.bekannt())
        with self.assertRaises(ValueError):
            GE.parse_koerper(", ".join(["links 5"] * 30), {})

    def test_definition_und_vergessen_erkennen(self):
        self.assertEqual(GE.definition_erkennen("Lerne Bewegung Winken: links 10, rechts 10"), ("winken", "links 10, rechts 10"))
        self.assertEqual(GE.definition_erkennen("merk dir die Geste Hallo = nicken, dann hoch 5"), ("hallo", "nicken, dann hoch 5"))
        self.assertIsNone(GE.definition_erkennen("lerne bitte schneller"))
        self.assertEqual(GE.vergessen_erkennen("vergiss die Bewegung Winken"), "winken")
        self.assertIsNone(GE.vergessen_erkennen("vergiss es"))

    def test_bibliothek_lernt_und_vergisst(self):
        n, s = self.lib.lerne("Winken", "links 10, rechts 10, dann nicken")
        self.assertEqual(n, "winken")
        self.assertEqual(oct(os.stat(self.lib.pfad).st_mode)[-3:], "600")
        lib2 = GE.Bibliothek(self.lib.pfad)
        h = lib2.hole("winken")
        self.assertEqual(h[-1][:2], (0, 0))                                             # Rueckkehr angehaengt
        self.assertEqual(len(h), len(s) + 1)
        self.assertEqual(lib2.gelernt["winken"]["benutzt"], 1)
        self.assertEqual(lib2.hole("ja")[0][:2], GE.FEST["nicken"][0][:2])              # Alias
        self.assertIsNone(lib2.hole("samba"))
        with self.assertRaises(ValueError):
            self.lib.lerne("nicken", "links 5")                                         # feste Gesten sind geschuetzt
        self.assertEqual(sorted(lib2.liste()["gelernt"]), ["winken"])
        self.assertTrue(lib2.vergiss("Winken"))
        self.assertFalse(lib2.vergiss("Winken"))
        self.assertIsNone(GE.Bibliothek(self.lib.pfad).hole("winken"))

    def test_gelernte_geste_als_baustein(self):
        self.lib.lerne("wackeln", "links 5, rechts 5")
        self.lib.lerne("gruss", "nicken, dann wackeln")
        self.assertEqual(len(self.lib.hole("gruss")), len(GE.FEST["nicken"]) + 1 + 2 + 1 + 1)

    def test_absolut_mit_vorzeichen_und_klemme(self):
        s = [(8, 6, "geste", 0.1)]
        self.assertEqual(GE.absolut(s, (10, 5), True, True)[0][:2], (18.0, 11.0))
        self.assertEqual(GE.absolut(s, (10, 5), False, False)[0][:2], (2.0, -1.0))
        self.assertEqual(GE.absolut(s, (10, 5), True, True, lambda p, t: (min(p, 12.0), t))[0][0], 12.0)

    def test_polaritaet(self):
        self.assertEqual(GE.polaritaet("Ja, das stimmt."), "nicken")
        self.assertEqual(GE.polaritaet("Jawohl."), "nicken")
        self.assertEqual(GE.polaritaet("Nein, leider nicht."), "schuetteln")
        self.assertEqual(GE.polaritaet("Nicht wirklich, Andreas."), "schuetteln")
        self.assertIsNone(GE.polaritaet("Vielleicht morgen."))
        self.assertIsNone(GE.polaritaet(""))


def _wav(sek=0.5, sr=16000, amp=0.3):
    import io
    import wave
    n = int(sek * sr)
    x = (amp * np.sin(2 * np.pi * 440 * np.arange(n) / sr) * 32767).astype(np.int16)
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(x.tobytes())
    return b.getvalue()


def _sprach_wav(sek=2.0, sr=16000, amp=0.3, seed=1):
    """sprachaehnlich: Rauschen mit Silbenrhythmus (4 Hz) und Pausen, als WAV"""
    import io
    import wave
    rnd = np.random.RandomState(seed)
    n = int(sek * sr)
    t = np.arange(n) / sr
    huelle = (0.5 + 0.5 * np.sin(2 * np.pi * 4 * t)) ** 2 * (np.sin(2 * np.pi * 0.7 * t) > -0.6)
    x = (amp * huelle * rnd.randn(n) * 32767 / 3).clip(-32767, 32767).astype(np.int16)
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(x.tobytes())
    return b.getvalue()


def _aufnahme_mit(wav, dauer, lag, gain, rauschen=0.002, seed=2):
    """Mikro-Aufnahme (s16le 16 kHz): Rauschen, darin das WAV ab `lag` s mit Faktor `gain` (0 = Lautsprecher aus)"""
    rnd = np.random.RandomState(seed)
    n = int(dauer * GP.SR)
    x = rnd.randn(n) * rauschen
    y, sr = GP.wav_signal(wav)
    a = int(lag * GP.SR)
    m = min(len(y), n - a)
    if gain and m > 0:
        x[a:a + m] += y[:m] * gain
    return (x * 32767).clip(-32767, 32767).astype(np.int16).tobytes()


def _pcm(sek, amp):
    n = int(sek * GP.SR)
    return (amp * np.sin(2 * np.pi * 300 * np.arange(n) / GP.SR) * 32767).astype(np.int16).tobytes()


class FakeKopfd:
    """genug Kopfd fuer Gespraech: Lock, Bewegung, Regler-Attribute, Personen, Kalibrierung"""
    def __init__(self, d):
        import threading
        import types
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.bew = BW.Bewegung(0, 0)
        self.kopf = types.SimpleNamespace(lies=lambda: self.bew.ist)
        self.kal = types.SimpleNamespace(pan_vz=1, tilt_vz=-1)
        self.regler = types.SimpleNamespace(suche_erlaubt=True, t_gesehen=0.0, SUCHE_NACH_S=14.0, befehl_folgen=lambda: setattr(self, "folgt", True))
        self.personen = ID.Personen(os.path.join(d, "kopf.db"))
        self.owner = self.personen.anlegen("owner", "Andreas") if hasattr(self.personen, "anlegen") else 1
        self.blick = types.SimpleNamespace(mg_bis=0.0, mg_befehl=lambda: setattr(self.blick, "mg_bis", time.time() + 60))
        self.gesten = GE.Bibliothek(os.path.join(d, "gesten.json"))
        self.geste_zuletzt = 0.0
        self.ziel_person, self.ziel_sprecher, self.ziel_tid_zwang, self.folgt = None, False, None, False


class GespraechTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.h = GP.Hoeren(db=os.path.join(self.d, "self.db"), modus_datei=os.path.join(self.d, "hoeren.json"))
        self.h.zweitname = lambda: "Lumen"
        self.s = GP.Stimme(datei=os.path.join(self.d, "stimme.json"), run=self.d)
        self.s.schlaf = lambda s: None
        self.s.tts = lambda text, modus=None, timeout=0: _wav(0.5)
        self.s.spiele = lambda wav: 0.5
        self.s.stt = lambda pcm, timeout=0: GP.PROBE
        self.s.lautstaerke = lambda: (0.46, False)
        self.gesetzt = []
        self.s.setze_lautstaerke = lambda v, sink=None: self.gesetzt.append(v if sink is None else (v, sink)) or True
        self.s.sinks = lambda: []

    def test_angesprochen(self):
        h = self.h
        self.assertTrue(h.angesprochen("Machine God, hörst du mich?"))
        self.assertTrue(h.angesprochen("hey MG was geht"))
        self.assertTrue(h.angesprochen("Lumen, komm her"))
        self.assertFalse(h.angesprochen("omg das ist ja irre"))
        self.assertFalse(h.angesprochen("wie spät ist es"))
        self.assertTrue(h.angesprochen("wie spät ist es", partner_bis=time.time() + 10))   # Folgefrage im Fenster
        h.setze_modus("alles")
        self.assertTrue(h.angesprochen("wie spät ist es"))
        h.setze_modus("aus")
        self.assertFalse(h.angesprochen("Machine God!"))
        self.assertEqual(GP.Hoeren(db="x", modus_datei=h.modus_datei).modus, "aus")        # gespeichert
        with self.assertRaises(ValueError):
            h.setze_modus("laut")

    def test_neue_aeusserungen_nur_ab_jetzt(self):
        import sqlite3
        c = sqlite3.connect(self.h.db)
        c.execute("CREATE TABLE utterance(id INTEGER PRIMARY KEY, ts REAL, source TEXT, text TEXT, lang TEXT, speaker TEXT, score REAL, dur_ms INT, flags TEXT)")
        c.execute("INSERT INTO utterance(ts,source,text,speaker,dur_ms,flags) VALUES(?,?,?,?,?,?)", (time.time() - 100, "mic", "alt", "andreas", 900, ""))
        c.commit()
        self.assertEqual(self.h.neue(), [])                                             # Start: Altes wird nicht nachgeholt
        c.execute("INSERT INTO utterance(ts,source,text,speaker,dur_ms,flags) VALUES(?,?,?,?,?,?)", (time.time(), "mic", "Machine God, hallo", "andreas", 1200, ""))
        c.execute("INSERT INTO utterance(ts,source,text,speaker,dur_ms,flags) VALUES(?,?,?,?,?,?)", (time.time(), "monitor", "Musik", "unknown", 1200, ""))
        c.execute("INSERT INTO utterance(ts,source,text,speaker,dur_ms,flags) VALUES(?,?,?,?,?,?)", (time.time(), "mic", None, "andreas", 800, ""))
        c.commit()
        n = self.h.neue()
        self.assertEqual([u["text"] for u in n], ["Machine God, hallo"])                   # Zeile ohne Text (Whisper laeuft noch) haelt die Reihe an
        self.assertEqual(n[0]["speaker"], "andreas")
        self.assertEqual(self.h.neue(), [])
        c.execute("UPDATE utterance SET text='und noch was' WHERE text IS NULL")
        c.commit()
        self.assertEqual([u["text"] for u in self.h.neue()], ["und noch was"])

    def test_wer_und_sprechbar(self):
        self.assertEqual(GP.wer("eins zwei drei", "eins zwei drei"), 0.0)
        self.assertEqual(GP.wer("eins zwei drei", ""), 1.0)
        self.assertAlmostEqual(GP.wer("eins zwei drei vier", "eins zwei vier"), 0.25)
        self.assertEqual(GP.sprechbar("**Ja**, gern. [kopf: nicke] Siehe `x` https://a.b/c"), "Ja, gern. Siehe x Link")

    def test_pruefen_hoert_und_versteht(self):
        self.s.aufnahme = lambda dauer: _pcm(0.8, 0.001) + _pcm(dauer - 0.8, 0.2)
        r = self.s.pruefe()
        self.assertTrue(r["ok"] and r["gehoert"] and r["verstanden"], r)
        self.assertEqual(r["wer"], 0.0)
        self.assertGreater(r["pegel"], 10 * r["grundpegel"])

    def test_pruefen_findet_verzoegerte_wiedergabe(self):
        """Aufnahme laeuft 1,2 s spaeter an als gedacht und der Lautsprecher kommt leise an: trotzdem gefunden, zugeschnitten, verstanden"""
        wav = _sprach_wav(2.0)
        self.s.tts = lambda text, modus=None, timeout=0: wav
        self.s.aufnahme = lambda dauer: _aufnahme_mit(wav, dauer, GP.VOR_S + 1.2, 0.03)
        laengen = []
        self.s.stt = lambda pcm, timeout=0: laengen.append(len(pcm) / 2 / GP.SR) or GP.PROBE
        r = self.s.pruefe()
        self.assertTrue(r["ok"] and r["gehoert"] and r["verstanden"], r)
        self.assertGreaterEqual(r["korrelation"], GP.KORR_MIN)
        self.assertAlmostEqual(r["verzoegerung_s"], 1.2, delta=0.15)
        self.assertTrue(2.6 <= laengen[0] <= 3.05, laengen)                                 # 0,4 s vor bis 0,6 s nach dem Gespielten (Ende der Aufnahme schneidet ab)
        self.assertLess(r["grundpegel"], r["pegel"])

    def test_pruefen_haelt_rauschen_nicht_fuer_die_eigene_stimme(self):
        """Lautsprecher aus, im Raum ein lauter Knall: nicht gehoert, Whisper gar nicht erst gefragt"""
        wav = _sprach_wav(2.0)
        self.s.tts = lambda text, modus=None, timeout=0: wav

        def still(dauer):
            pcm = bytearray(_aufnahme_mit(wav, dauer, GP.VOR_S, 0.0, rauschen=0.004))
            knall = (np.random.RandomState(3).randn(int(0.3 * GP.SR)) * 0.2 * 32767).astype(np.int16).tobytes()
            a = int((GP.VOR_S + 0.7) * GP.SR) * 2
            pcm[a:a + len(knall)] = knall
            return bytes(pcm)
        self.s.aufnahme = still
        gefragt = []
        self.s.stt = lambda pcm, timeout=0: gefragt.append(1) or GP.PROBE
        r = self.s.pruefe()
        self.assertTrue(r["ok"], r)
        self.assertFalse(r["gehoert"], r)
        self.assertLess(r["korrelation"], GP.KORR_MIN)
        self.assertEqual(gefragt, [])
        self.assertEqual(r["wer"], 1.0)

    def test_kalibrierung_leiter_wenn_stumm(self):
        self.s.aufnahme = lambda dauer: _pcm(dauer, 0.001)                               # nichts kommt an
        r = self.s.pruefe_und_kalibriere()
        self.assertTrue(r["ok"])
        self.assertGreaterEqual(r["versuche"], 2)
        self.assertEqual(self.gesetzt, [0.6, 0.75, GP.LAUT_MAX])
        self.assertFalse(r["ergebnis"]["gehoert"])
        self.assertIn("NICHT hoerbar", self.s.zeile())
        self.assertTrue(os.path.exists(self.s.datei))
        self.assertEqual(json.load(open(self.s.datei))["pruefungen"], 1)

    def test_kalibrierung_probiert_anderen_ausgang(self):
        self.s.sinks = lambda: [(89, "Ryzen Analog", 0.75, True), (105, "Radeon HDMI", 0.4, False)]
        self.s.aufnahme = lambda dauer: (_pcm(1.5, 0.001) + _pcm(dauer - 1.5, 0.2)) if self.s._sink_override == 105 else _pcm(dauer, 0.001)
        r = self.s.pruefe_und_kalibriere()
        self.assertTrue(r["ergebnis"]["gehoert"] and r["ergebnis"]["verstanden"], r)
        self.assertEqual(r["ergebnis"]["ausgang"], 105)
        self.assertIn("ausgang 105 (Radeon HDMI)", r["massnahmen"])
        self.assertEqual(self.gesetzt[-1], (0.7, 105))
        self.assertEqual(self.s.stand_["sink"], 105)                                    # bleibt fuer alles weitere Sprechen
        self.assertIsNone(self.s._sink_override)
        self.assertIn("Ausgang 105", self.s.zeile())
        self.assertEqual(json.load(open(self.s.datei))["sink"], 105)

    def test_kalibrierung_wechselt_stimme_wenn_unverstanden(self):
        self.s.aufnahme = lambda dauer: _pcm(0.8, 0.001) + _pcm(dauer - 0.8, 0.2)
        gesehen = []

        def stt(pcm, timeout=0):
            gesehen.append(1)
            return GP.PROBE if len(gesehen) >= 2 else "brumm brumm"
        self.s.stt = stt
        r = self.s.pruefe_und_kalibriere()
        self.assertEqual(r["massnahmen"], ["stimme human_hq"])
        self.assertTrue(r["ergebnis"]["verstanden"])
        self.assertEqual(self.s.stand_["modus"], "human_hq")                             # bestes Ergebnis bleibt
        self.assertIn("verstaendlich", self.s.zeile())

    def test_wortwechsel_nickt_schaut_und_spricht(self):
        k = FakeKopfd(self.d)
        g = GP.Gespraech(k, hoeren=self.h, stimme=self.s)
        polls = []

        def http(method, path, body=None, timeout=10):
            if path.endswith("/send"):
                self.assertIn("Gehört", body["text"])
                self.assertEqual(body["conv"], "stimme")
                return {"job": "j1", "conv": "stimme"}
            polls.append(path)
            return {"done": True, "events": [{"kind": "result", "text": "Ja, ich höre dich gut. [kopf: nicke]"}], "engine": "claude", "next": 1}
        g._http = http
        r = g.antworte("Machine God, hörst du mich?", "unknown", mit_text=True)
        self.assertEqual(r["engine"], "claude")
        self.assertEqual(r["geste"], "nicken")
        self.assertEqual(k.bew.geste, "nicken")
        self.assertTrue(r["gesprochen"])
        self.assertEqual(r["blick"], "sprecher")                                        # unbekannte Stimme: das sprechende Gesicht ansehen
        self.assertTrue(k.ziel_sprecher and k.folgt)
        self.assertTrue(g.partner and g.partner[2] > time.time())
        self.assertGreater(k.blick.mg_bis, time.time())
        self.assertLessEqual(k.blick.mg_bis, time.time() + 15.5)                        # danach darf der eigene Blick wieder
        self.assertIn("Ja", r["antwort"])
        self.assertEqual(g.n["beantwortet"], 1)

    def test_takt_filtert_echo_eigene_stimme_und_fremdes(self):
        k = FakeKopfd(self.d)
        g = GP.Gespraech(k, hoeren=self.h, stimme=self.s)
        beantwortet = []
        g.antworte = lambda text, speaker="unknown", **kw: beantwortet.append(text)
        now = time.time()
        self.s.spricht_von, self.s.spricht_bis = now - 6.0, now - 1.0                    # eigene Stimme lief von -6 bis -1 s
        g.h.neue = lambda: [{"id": 1, "ts": now - 2, "text": "Machine God, Echo", "speaker": "unknown", "dur": 1, "flags": "echo_of_system"},
                            {"id": 2, "ts": now - 3, "text": "Machine God, ich selbst", "speaker": "unknown", "dur": 1, "flags": ""},
                            {"id": 3, "ts": now - 60, "text": "Hallo Welt", "speaker": "andreas", "dur": 1, "flags": ""},
                            {"id": 4, "ts": now - 60, "text": "Machine God, bist du da?", "speaker": "andreas", "dur": 1, "flags": ""}]
        g.takt()
        self.assertEqual(beantwortet, ["Machine God, bist du da?"])
        self.assertEqual(g.n["gehoert"], 4)
        self.assertEqual(g.n["angesprochen"], 1)


class WahrnehmungTest(unittest.TestCase):
    @staticmethod
    def _posen(hz, dauer, nick_amp=0.0, gier_amp=0.0, drift=0.0, rausch=0.0, f=1.5, seed=1):
        r = random.Random(seed)
        return [(i / hz, nick_amp * math.sin(2 * math.pi * f * i / hz) + drift * i / hz + r.uniform(-rausch, rausch),
                 gier_amp * math.sin(2 * math.pi * f * i / hz) + r.uniform(-rausch, rausch)) for i in range(int(dauer * hz) + 1)]

    def test_nicken_schuetteln_und_keine_geste(self):
        import wahrnehmung as WA
        self.assertEqual(WA.geste_aus_pose(self._posen(8, 2.0, nick_amp=4), 2.0), "nickt")
        self.assertEqual(WA.geste_aus_pose(self._posen(8, 2.0, gier_amp=7), 2.0), "schuettelt den Kopf")
        self.assertIsNone(WA.geste_aus_pose(self._posen(8, 2.0, drift=15), 2.0), "a slow turn is no gesture")
        self.assertIsNone(WA.geste_aus_pose(self._posen(8, 2.0, rausch=0.4), 2.0), "noise is no gesture")
        self.assertIsNone(WA.geste_aus_pose(self._posen(2, 2.0, nick_amp=4), 2.0), "2 images/s cannot carry a nod")
        self.assertEqual(WA.umkehrungen([0, 3, 0, 3, 0]), (3, 3))
        self.assertEqual(WA.umkehrungen([0, 0.5, 0.2, 0.6]), (0, 0.6))

    def test_aufmerksamkeit_und_ort(self):
        import wahrnehmung as WA
        self.assertEqual(WA.aufmerksamkeit(3, -4), "zu mir")
        self.assertEqual(WA.aufmerksamkeit(25, 0), "weg seitlich")
        self.assertEqual(WA.aufmerksamkeit(2, 30), "weg vertikal")
        self.assertIsNone(WA.aufmerksamkeit(None, None))
        o = WA.ort(10, 20, True, 60)
        self.assertEqual((o["azimut_grad"], o["richtung"], o["entfernung"]), (30, "rechts von mir", "nah"))
        o = WA.ort(10, 20, False, 200)
        self.assertEqual((o["azimut_grad"], o["richtung"], o["entfernung"]), (-10, "vor mir", "fern"))
        self.assertEqual(WA.ort(-40, None, True, None)["richtung"], "links von mir")
        self.assertIsNone(WA.ort(0, 0, True, None)["entfernung"])
        self.assertAlmostEqual(WA.bildwinkel([600, 320, 80, 80], 1280, 720, 900), 0.0)
        self.assertGreater(WA.bildwinkel([900, 320, 80, 80], 1280, 720, 900), 15)

    def test_anwesenheit_kommt_geht_mit_dauer(self):
        import wahrnehmung as WA
        with tempfile.TemporaryDirectory() as d:
            p = ID.Personen(os.path.join(d, "kopf.db"))
            pid = p.c.execute("INSERT INTO person(kind,label,name,created) VALUES('mensch','P1','Andreas',1000)").lastrowid
            p.c.commit()
            a = WA.Anwesenheit(p, uhr=lambda: 0.0)
            for t in range(1000, 1600):
                a.sehen(pid, float(t))
            a.takt(1650.0)
            self.assertEqual(a.seit_s(pid, 1650.0), 650)
            st = a.stand(1650.0, p.anzeige)
            self.assertEqual(st["anwesend"], [{"person_id": pid, "person": "Andreas", "seit_s": 650}])
            self.assertEqual(st["abwesend"], [])
            a.takt(1700.0)
            st = a.stand(1700.0, p.anzeige)
            self.assertEqual(st["anwesend"], [])
            self.assertEqual(st["abwesend"], [{"person_id": pid, "person": "Andreas", "vor_s": 101, "dauer_s": 599}])
            self.assertEqual([e["art"] for e in st["ereignisse"]], ["kommt", "geht"])
            self.assertIsNone(a.seit_s(pid, 1700.0))
            rows = p.c.execute("SELECT art, text FROM ereignis WHERE person_id=? ORDER BY id", (pid,)).fetchall()
            self.assertEqual(rows, [("kommt", "kommt"), ("geht", "geht (war 599 s da)")])
            a.sehen(pid, 1800.0)
            self.assertEqual(a.seit_s(pid, 1810.0), 10)
            self.assertIn("kommt wieder (war 201 s weg)", p.c.execute("SELECT text FROM ereignis ORDER BY id DESC LIMIT 1").fetchone()[0])
            a.sehen(None, 1800.0)
            self.assertEqual(len(a.stand(1810.0)["anwesend"]), 1, "unrecognized faces are no presence event")

    def test_gesichter_und_status_tragen_wahrnehmung(self):
        import befehle
        import wahrnehmung as WA
        from types import SimpleNamespace
        from unittest import mock
        T0, uhr = 5000.0, [5000.0]
        with tempfile.TemporaryDirectory() as d:
            p = ID.Personen(os.path.join(d, "kopf.db"))
            trk = ID.Tracker(p, jetzt=lambda: uhr[0])
            wa = WA.Wahrnehmung(p, uhr=lambda: uhr[0])
            k = SimpleNamespace(letzte=None, t_msg=0.0, tracker=trk, personen=p, wahr=wa, bew=SimpleNamespace(ist=(20.0, 0.0)), kal=SimpleNamespace(pan_vz=1, tilt_vz=-1))
            for i in range(16):                                   # 2 s at 8 images/s, a person nodding (+-4 deg at 1.5 Hz) right of the head, close
                t = T0 + i / 8.0
                uhr[0] = t
                face = {"box": [600, 320, 80, 80], "abst": 60.0, "gier": 0.0, "nick": 4.0 * math.sin(2 * math.pi * 1.5 * i / 8.0), "roll": 0.0, "qual": 0.9, "kiefer": 0.1, "mund": 0.0}
                msg = {"ts": t, "w": 1280, "h": 720, "f": 900.0, "faces": [face]}
                res = trk.update(msg)
                wa.beobachte(res, msg["faces"], t, t)
                k.letzte, k.t_msg = msg, t
            with mock.patch("time.time", lambda: uhr[0]):
                fz = befehle.faces_jetzt(k)
            self.assertEqual(len(fz), 1)
            f = fz[0]
            self.assertEqual(f["geste"], "nickt")
            self.assertEqual(f["blick"], "zu mir")
            self.assertEqual((f["ort"]["richtung"], f["ort"]["entfernung"]), ("rechts von mir", "nah"))
            self.assertIsNone(f["seit_s"], "unrecognized face: no presence clock")
            st = wa.stand(p.anzeige)
            for key in ("rate_hz", "koerpersprache_lesbar", "anwesend", "abwesend", "ereignisse", "gesten_gezaehlt"):
                self.assertIn(key, st)
            self.assertGreaterEqual(st["rate_hz"], 7.5)
            self.assertTrue(st["koerpersprache_lesbar"])
            self.assertEqual(st["gesten_gezaehlt"], {"nickt": 1}, "one nod, counted once (pause between gestures)")
            wa2, trk2 = WA.Wahrnehmung(p, uhr=lambda: uhr[0]), ID.Tracker(p, jetzt=lambda: uhr[0])
            for i in range(8):                                    # the same nod at 2 images/s: invisible, and the head knows it
                t = T0 + 100 + i / 2.0
                uhr[0] = t
                msg = {"ts": t, "w": 1280, "h": 720, "f": 900.0, "faces": [{"box": [600, 320, 80, 80], "abst": 60.0, "gier": 0.0, "nick": 4.0 * math.sin(2 * math.pi * 1.5 * i / 2.0), "qual": 0.9}]}
                wa2.beobachte(trk2.update(msg), msg["faces"], t, t)
            st2 = wa2.stand(p.anzeige)
            self.assertFalse(st2["koerpersprache_lesbar"])
            self.assertEqual(st2["gesten_gezaehlt"], {})
            self.assertLessEqual(st2["rate_hz"], 2.1)


if __name__ == "__main__":
    unittest.main(verbosity=1)
