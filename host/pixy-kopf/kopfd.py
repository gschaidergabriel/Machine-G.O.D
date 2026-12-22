#!/usr/bin/env python3
"""kopfd -- der PIXY-Kopf-Dienst (Machine God, Host-Seite). Laeuft im Benutzerdienst pixy-kopf.service mit CPU-/RAM-Grenzen.
Eingang:  Unix-Datagramm-Socket sicht.sock (0600) <- gesicht3d_helfer.py (Retina-Gesichtsschicht): pro Bild bis 3 Gesichter mit Pose, Abstand, Mundbewegung, SFace-Vektor.
Ausgang:  UVC Pan/Tilt (Regler), Steuer-Socket steuer.sock (0600, nur lokal) fuer `pixy-kopf`, Textzeilen an Machine God (mgd_zubringer.py), Personen/Profile in kopf.db.
Regeln: nie ein Bild, nie Ton; Vektoren nur in kopf.db (0600) und in der lokalen retina-self-DB; kein Netz ausser 127.0.0.1 (Machine-God-GUI)."""
import json
import os
import socket
import subprocess
import sys
import threading
import time
import traceback

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import numpy as np  # noqa: E402

import firmware as FW  # noqa: E402
import identitaet as ID  # noqa: E402
import regler as RG  # noqa: E402
import bewegung  # noqa: E402
import gesten  # noqa: E402
import objekte  # noqa: E402
import wahrnehmung  # noqa: E402
import uvc  # noqa: E402

UID = os.getuid()
RUN = os.environ.get("PIXY_KOPF_RUN") or "/run/user/%d/pixy-kopf" % UID
CONF = os.environ.get("PIXY_KOPF_CONF") or os.path.expanduser("~/.config/mgd/pixy-kopf")
DATA = os.environ.get("PIXY_KOPF_DATA") or os.path.expanduser("~/.local/share/pixy-kopf")
SICHT_SOCK = os.path.join(RUN, "sicht.sock")
BILD_SOCK = os.path.join(RUN, "bild.sock")           # Bilder vom Sichtdienst fuer den Objektblick (nur solange RUN/bild.wunsch besteht)
BILD_WUNSCH = os.path.join(RUN, "bild.wunsch")
STEUER_SOCK = os.path.join(RUN, "steuer.sock")
KAL_DATEI = os.path.join(CONF, "kal.json")
REFERENZ = os.path.expanduser("~/.config/anwesenheit/referenz.npy")
RSELF_FACE_SOCK = "\0retina-self-face"
START = time.time()


def lade_json(p, d):
    try:
        return json.load(open(p))
    except Exception:
        return d


def speichere_json(p, o):
    tmp = p + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(o, fh)
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


import collections  # noqa: E402


class Kopfd:
    def __init__(self, hardware=True):
        os.makedirs(RUN, mode=0o700, exist_ok=True)
        os.chmod(RUN, 0o700)
        os.makedirs(CONF, mode=0o700, exist_ok=True)
        os.makedirs(DATA, mode=0o700, exist_ok=True)
        self.lock = threading.RLock()
        self.personen = ID.Personen(os.path.join(DATA, "kopf.db"))
        self.owner = self.personen.sicherstellen_owner(REFERENZ)
        self.tracker = ID.Tracker(self.personen)
        self.kal = RG.Kal.aus_dict(lade_json(KAL_DATEI, {}))
        _r = lade_json(os.path.join(DATA, "blick", "ruhe.json"), None)
        if _r:
            RG.Regler.RUHE = (float(_r["pan"]), float(_r["tilt"]))
        self.regler = RG.Regler(self.kal)
        try:
            import motorik
            self.regler.netz = motorik.aktives_netz()
        except Exception:
            self.regler.netz = None
        self.kopf = uvc.Kopf() if hardware else None
        self.bew = bewegung.Bewegung()          # Bewegungsschicht: weiche Fahrten in 1-Grad-Schritten statt Spruenge (bewegung_loop, 10 Hz)
        self.regler.glatt = True
        self.stop = threading.Event()
        self.letzte = None             # letzte Nachricht des Helfers
        self.t_msg = 0.0
        self.msgs = 0
        self.ziel = None               # fuer den Regler
        self.ziel_tid = None
        self.ziel_person = None        # "schau zu <person>"
        self.ziel_sprecher = False     # "schau zu sprecher": das Gesicht mit der meisten Mundbewegung
        self.kal_lauf = None
        self.firmware_modus = "retina-fuehrt"
        self.einlern = None            # dict(bis=..., person=..., n=..)
        self.status_text = {}
        self.cpu_t0 = (time.process_time(), time.time())
        self.stimme = None             # (zeit, name, konfidenz, person_id)  vom Stimm-Verknuepfer
        self.rsock = None
        self.babbel_stand = None
        self.sprecher_faktor = 40.0
        self.ziel_tid_zwang = None
        self.blick = None
        self.blick_neu = set()
        self.blick_gesehen = {}
        self.lagen = None
        self.lage_meldung = None
        try:
            import lernen
            self.lerner = lernen.Lerner(self)
        except Exception:
            traceback.print_exc()
            self.lerner = None
        self.vergleich_stand = None
        self.objekte = objekte.Objektblick(wunsch_datei=BILD_WUNSCH)   # "schau auf die Tasse": Wunsch, Treffer, Gesehenes; Bilder kommen ueber bild_loop
        self.detektor = None                               # objekte.Detektor, erst beim ersten Objektwunsch geladen (~140 MB, 1 Thread)
        self.detektor_lock = threading.Lock()
        self.gesten = gesten.Bibliothek()                 # feste + gelernte Bewegungen (nicken, schuetteln, ...), nach Absicht
        self.geste_zuletzt = 0.0
        self.gespraech = None                              # gespraech.Gespraech: hoeren -> Geist -> Geste -> Stimme (startet in lauf())
        self.befehlslog = collections.deque(maxlen=500) if False else None
        self.letzte_owner_weiter = 0.0
        import collections
        self.verlauf_det = collections.deque(maxlen=600)
        self.fehler = collections.deque(maxlen=2000)      # (zeit, ex, ey) des Ziel-Gesichts gegen die Bildmitte: Mass fuer Zentrierung
        self.wahr = wahrnehmung.Wahrnehmung(self.personen)   # Koerpersprache, Aufmerksamkeit, Ort, Anwesenheit, Bildrate: Zahlen/Worte fuer Machine God

    # ------------------------------------------------------------ Eingang vom Helfer
    def on_msg(self, msg, jetzt=None):
        jetzt = jetzt or time.time()
        try:
            ms = int(msg.get("ts_ms", 0))
            t_cap = jetzt - ((int(jetzt * 1000) - ms) % (1 << 31)) / 1000.0
            if not (0 <= jetzt - t_cap < 5.0):
                t_cap = jetzt
        except Exception:
            t_cap = jetzt
        msg["ts"] = t_cap
        with self.lock:
            self.msgs += 1
            self.t_msg = jetzt
            self.verlauf_det.append((jetzt, 1 if msg.get("faces") else 0))
            self.letzte = msg
            res = self.tracker.update(msg)
            faces = msg.get("faces") or []
            try:
                self.wahr.beobachte(res, faces, t_cap, jetzt)
            except Exception:
                traceback.print_exc()
            if self.lagen is not None and self.kopf is not None:
                try:
                    pose = self.kopf.lies()
                    for r_ in res:
                        tr_ = self.tracker.tracks.get(r_["track"])
                        g_ = self.tracker.glatt.get(r_["track"], {})
                        if tr_ is not None and tr_.person_id == self.owner and tr_.score >= ID.SICHER and tr_.n >= 8:
                            self.lagen.andreas(g_.get("abst"), g_.get("nick"))
                    ev = self.lagen.probe(t_cap, pose, msg.get("sig"), len(faces))
                    if ev:
                        self.lage_wechseln(ev["wechsel"][1], ev["grund"], von=ev["wechsel"][0])
                except Exception:
                    traceback.print_exc()
            for r, f in zip(res, faces):
                tr = self.tracker.tracks.get(r["track"])
                if tr is None:
                    continue
                if self.einlern and jetzt < self.einlern["bis"]:
                    self._einlern_schritt(tr, f, len(faces), jetzt)
                elif tr.person_id == self.owner:
                    self.tracker.lernen(tr, f)
                if tr.person_id == self.owner and tr.score >= ID.SICHER and f.get("vec") and jetzt - self.letzte_owner_weiter > 1.0:
                    self._owner_an_rself(f["vec"])
                    self.letzte_owner_weiter = jetzt
            self.ziel = self._waehle_ziel(res, faces, msg, t_cap)
            if faces and self.ziel and self.ziel["ts"] == t_cap:
                ex, ey = RG.winkelfehler(self.ziel["cx"], self.ziel["cy"], self.ziel["w"], self.ziel["h"], self.ziel["f"])
                self.fehler.append((t_cap, ex, ey))

    def _owner_an_rself(self, vec):
        """sicher erkanntes Andreas-Gesicht an retina-self (abstrakter Unix-Socket, 512 Byte float32): so kann dort das passive Stimm-Lernen (Gesicht <-> Stimme) laufen."""
        try:
            if self.rsock is None:
                self.rsock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
                self.rsock.setblocking(False)
            self.rsock.sendto(np.asarray(vec, np.float32).tobytes(), RSELF_FACE_SOCK)
        except OSError:
            pass

    def _waehle_ziel(self, res, faces, msg, t_cap):
        if not faces:
            return self.ziel if self.ziel and t_cap - self.ziel["ts"] < 60 else None   # altes Ziel (alt) bleibt als "verloren" sichtbar
        best, bs = None, -1
        for r, f in zip(res, faces):
            b = f["box"]
            s = b[2] * b[3]
            if self.ziel_tid_zwang is not None and r["track"] == self.ziel_tid_zwang:
                s *= 1000.0
            if self.ziel_sprecher:
                tr = self.tracker.tracks.get(r["track"])
                bew = self.tracker.spricht(tr, t_cap - 1.5, t_cap)[0] if tr else 0.0
                s = s * (1.0 + self.sprecher_faktor * bew)
            if self.ziel_person is not None:
                s = s * (100.0 if r["person_id"] == self.ziel_person else 1.0)
            elif r["track"] == self.ziel_tid:
                s *= 1.6                                     # Klebrigkeit: nicht dauernd das Ziel wechseln
            elif r["person_id"] == self.owner:
                s *= 1.2
            if s > bs:
                best, bs = (r, f), s
        r, f = best
        self.ziel_tid = r["track"]
        b = f["box"]
        return {"ts": t_cap, "cx": b[0] + b[2] / 2.0, "cy": b[1] + b[3] / 2.0, "w": msg.get("w", 1280), "h": msg.get("h", 720), "f": msg.get("f") or 992.0,
                "track": r["track"], "person_id": r["person_id"]}

    # ------------------------------------------------------------ Einlernen (Andreas' Wort: die Person vor dem Kopf ist Andreas)
    def starte_einlernen(self, person_id, sekunden):
        with self.lock:
            self.einlern = {"person": person_id, "bis": time.time() + float(sekunden), "n": 0, "t": 0.0, "start": time.time(), "sims": [], "yaws": [], "vorher": self._owner_stat()}
        return {"ok": True, "person": self.personen.anzeige(person_id), "sekunden": sekunden}

    def _owner_stat(self):
        n = len(self.personen.vecs(self.owner))
        return n

    def _einlern_schritt(self, tr, f, n_faces, jetzt):
        e = self.einlern
        # Voraussetzung: genau ein Gesicht (er sitzt allein davor), brauchbare Qualitaet; Abstand >= 1.2 s zwischen zwei Bildern
        if n_faces != 1 or not f.get("vec") or (f.get("qual") or 0) < 0.45 or abs(f.get("gier") or 0) > 50 or jetzt - e["t"] < 1.2:
            return
        v = ID.norm(f["vec"])
        # Widerspruch: ein sicher anderer Mensch (Treffer bei anderer Person >= 0.5) wird nicht als Andreas eingelernt
        pid, sc, alle = self.personen.bester(v, f.get("gier"))
        if pid is not None and pid != e["person"] and sc >= 0.5:
            return
        sim_alt = alle.get(e["person"], 0.0)
        e["sims"].append(round(float(sim_alt), 3))
        e["yaws"].append(round(float(f.get("gier") or 0), 1))
        e["t"] = jetzt
        e["n"] += 1
        self.personen.vec_dazu(e["person"], v, f.get("gier"), f.get("qual"), "einlernen-%s" % time.strftime("%Y%m%d"))
        if tr.person_id is None:
            tr.person_id, tr.score = e["person"], max(sim_alt, 0.4)

    # ------------------------------------------------------------ Regler-Schleife
    def regler_loop(self):
        while not self.stop.is_set():
            try:
                time.sleep(0.2)
                if self.kopf is None:
                    continue
                with self.lock:
                    jetzt = time.time()
                    if self.regler.modus != "aus" and self.firmware_modus != "retina-fuehrt":
                        continue
                    pos = self.kopf.lies()
                    if not self.bew.geste_laeuft():
                        self.bew.sync(pos)                            # bei Gestentempo hinkt die Firmware-Rueckmeldung einen Takt nach: kein falsches Nachziehen
                    self.status_text.pop("kopf", None)
                    if self.kal_lauf is None and not self.kal.bekannt:
                        self._pruefe_kalibrierstart(jetzt)
                    if self.kal_lauf is not None:
                        self.bew.stopp()                              # die Kalibrierung bewegt selbst
                        self._kal_schritt(jetzt, pos)
                        continue
                    # der Bildfehler gehoert zur Lage, die der Kopf hatte, als das Bild entstand (nicht zur jetzigen): sonst wird mitten in der Fahrt doppelt korrigiert
                    pos_bild = self.bew.pose_bei(self.ziel["ts"]) if self.ziel else self.bew.ist
                    neu = self.regler.schritt(jetzt, pos_bild, self.ziel)
                    if neu is not None:
                        self.bew.ziel(neu[0], neu[1], "blick" if self.regler.modus == "halten" else "ruhig")
                        try:
                            self.lerner.beobachte(jetzt, pos_bild, neu, self.regler, self.lerner._version(), (self.ziel or {}).get("track"))
                        except Exception:
                            traceback.print_exc()
            except uvc.KopfWeg as e:
                self.status_text["kopf"] = "Kamera nicht da, suche weiter (%s)" % str(e)[:60]
                time.sleep(2)
            except Exception:
                traceback.print_exc()
                time.sleep(1)

    # ------------------------------------------------------------ Bewegungs-Schleife (10 Hz): faehrt die Zielpose der Bewegungsschicht in 1-Grad-Schritten an
    def bewegung_loop(self):
        while not self.stop.is_set():
            try:
                time.sleep(0.1)
                if self.kopf is None:
                    continue
                with self.lock:
                    if self.regler.modus == "aus" or self.firmware_modus != "retina-fuehrt" or self.kal_lauf is not None:
                        self.bew.stopp()
                        continue
                    p = self.bew.tick(time.time())
                    if p is not None:
                        self.kopf.setze(p[0], p[1])
            except uvc.KopfWeg:
                time.sleep(2)
            except Exception:
                traceback.print_exc()
                time.sleep(1)

    # --- Vorzeichen-Selbstkalibrierung: ein Gesicht ruhig im Bild -> Pan/Tilt je 8 Grad bewegen, Bildverschiebung messen
    def _pruefe_kalibrierstart(self, jetzt):
        z = self.ziel
        if jetzt - getattr(self, "t_kal_versuch", 0) < 60:
            return
        if z and jetzt - z["ts"] < 1.0 and self.tracker.tracks.get(z["track"]) and self.tracker.tracks[z["track"]].n >= 6 and self.regler.zustand in ("zentriert", "folgt", "halten"):
            self.kal_lauf = {"phase": "basis0", "t": jetzt, "mess": [], "pos0": self.kopf.lies(), "ergebnis": {}}

    def _median_ziel(self, seit):
        z = self.ziel
        return z

    def _kal_schritt(self, jetzt, pos):
        k = self.kal_lauf
        z = self.ziel
        if jetzt - k.setdefault("t_start", jetzt) > 45.0 or (jetzt - k.get("t_bew", k["t"]) > 10.0 and k["phase"] != "basis0"):
            self.status_text["kal"] = "Kalibrierung abgebrochen (Gesicht zu selten im Bild), Kopf zurueck"
            self.kopf.setze(k["pos0"][0], k["pos0"][1])
            self.kal_lauf = None
            self.t_kal_versuch = jetzt
            return
        if not z or jetzt - z["ts"] > 2.5:
            if jetzt - k["t"] > 8.0 and k["phase"] == "basis0":
                self.kal_lauf = None
                self.t_kal_versuch = jetzt
            return
        if k["phase"] == "basis0":
            if jetzt - k["t"] > 1.2 and z["ts"] > k["t"] + 0.8:
                k["mess"].append((z["cx"], z["cy"]))
                if len(k["mess"]) >= 3:
                    k["basis"] = (float(np.median([m[0] for m in k["mess"]])), float(np.median([m[1] for m in k["mess"]])))
                    k["phase"], k["t"], k["mess"] = "pan", jetzt, []
                    self.kopf.setze(pos[0] + 8.0, None)
                    k["t_bew"] = jetzt
        elif k["phase"] in ("pan", "tilt"):
            if z["ts"] > k["t_bew"] + 1.4:
                k["mess"].append((z["cx"], z["cy"]))
                if len(k["mess"]) >= 3:
                    cx = float(np.median([m[0] for m in k["mess"]]))
                    cy = float(np.median([m[1] for m in k["mess"]]))
                    f = z["f"]
                    if k["phase"] == "pan":
                        dx = cx - k["basis"][0]
                        ang = np.degrees(np.arctan2(dx, f))
                        k["ergebnis"]["pan_vz"] = 1.0 if dx < 0 else -1.0
                        k["ergebnis"]["pan_skala"] = float(min(1.6, max(0.5, abs(ang) / 8.0)))
                        k["ergebnis"]["pan_dx"] = dx
                        self.kopf.setze(k["pos0"][0], None)
                        k["phase"], k["t"], k["mess"], k["basis"] = "zurueck_pan", jetzt, [], (cx, cy)
                        k["t_bew"] = jetzt
                    else:
                        dy = cy - k["basis"][1]
                        ang = np.degrees(np.arctan2(dy, f))
                        k["ergebnis"]["tilt_vz"] = -1.0 if dy > 0 else 1.0
                        k["ergebnis"]["tilt_skala"] = float(min(1.6, max(0.5, abs(ang) / 8.0)))
                        k["ergebnis"]["tilt_dy"] = dy
                        self.kopf.setze(None, k["pos0"][1])
                        k["phase"], k["t"], k["mess"] = "ende", jetzt, []
                        k["t_bew"] = jetzt
        elif k["phase"] == "zurueck_pan":
            if jetzt - k["t_bew"] > 1.6 and z["ts"] > k["t_bew"] + 1.2:
                k["basis"] = (z["cx"], z["cy"])
                k["phase"], k["mess"] = "tilt", []
                self.kopf.setze(None, pos[1] + 8.0)
                k["t_bew"] = jetzt
        elif k["phase"] == "ende":
            if jetzt - k["t_bew"] > 1.2:
                e = k["ergebnis"]
                if abs(e.get("pan_dx", 0)) < 12 or abs(e.get("tilt_dy", 0)) < 12:
                    self.status_text["kal"] = "Kalibrierung unklar (zu kleine Verschiebung) -> nochmal"
                    self.kal_lauf = None
                    return
                self.kal = RG.Kal(e["pan_vz"], e["tilt_vz"], e["pan_skala"], e["tilt_skala"], True)
                self.regler.kal = self.kal
                speichere_json(KAL_DATEI, dict(self.kal.als_dict(), gemessen=time.strftime("%Y-%m-%d %H:%M:%S"), pan_dx_px=e["pan_dx"], tilt_dy_px=e["tilt_dy"]))
                self.status_text["kal"] = "kalibriert: pan_vz=%+d tilt_vz=%+d skala %.2f/%.2f" % (e["pan_vz"], e["tilt_vz"], e["pan_skala"], e["tilt_skala"])
                self.kal_lauf = None

    # ------------------------------------------------------------ Sockets
    def sicht_loop(self):
        if os.path.exists(SICHT_SOCK):
            os.unlink(SICHT_SOCK)
        s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        s.bind(SICHT_SOCK)
        os.chmod(SICHT_SOCK, 0o600)
        s.settimeout(1.0)
        while not self.stop.is_set():
            try:
                data = s.recv(262144)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                self.on_msg(json.loads(data.decode()))
            except Exception:
                traceback.print_exc()
        s.close()

    def steuer_loop(self):
        if os.path.exists(STEUER_SOCK):
            os.unlink(STEUER_SOCK)
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.bind(STEUER_SOCK)
        os.chmod(STEUER_SOCK, 0o600)
        s.listen(4)
        s.settimeout(1.0)
        while not self.stop.is_set():
            try:
                c, _ = s.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._bediene, args=(c,), daemon=True).start()
        s.close()

    def _bediene(self, c):
        try:
            c.settimeout(70)
            buf = b""
            while b"\n" not in buf and len(buf) < 65536:
                d = c.recv(4096)
                if not d:
                    break
                buf += d
            req = json.loads(buf.decode().strip() or "{}")
            try:
                ant = self.befehl(req)
            except Exception as e:
                ant = {"ok": False, "fehler": "%s: %s" % (type(e).__name__, str(e)[:200])}
            c.sendall((json.dumps(ant, ensure_ascii=False) + "\n").encode())
        except Exception:
            pass
        finally:
            c.close()

    # ------------------------------------------------------------ Befehle (Steuerweg; auch vom Machine-God-Host-Zugang)
    def befehl(self, req):
        import befehle
        return befehle.ausfuehren(self, req)

    # ------------------------------------------------------------ Tischlage (sitzen/stehen)
    def lage_laden(self):
        """Raumkarte, Ruhestellung und Schirm-Blickpunkte der aktuellen Lage laden (jede Lage hat ihre eigenen)"""
        import blickwille
        import schirme
        l = self.lagen.aktuell
        ordner = self.lagen.lage_ordner(l)
        z = lade_json(os.path.join(ordner, "zustand.json"), {})
        if self.blick is not None:
            self.blick.fund = {tuple(int(x) for x in k.split(",")): v for k, v in z.get("fund", {}).items()}
            self.blick.besuche = {}
            self.blick.ort_person = {}
            self.blick.lage = l
        r = lade_json(os.path.join(ordner, "ruhe.json"), None)
        RG.Regler.RUHE = (float(r["pan"]), float(r["tilt"])) if r else (0.0, 8.0)
        self.schirme = schirme.Schirme(ordner=ordner)

    def lage_speichern(self):
        import blickwille
        if self.blick is None or self.lagen is None:
            return
        ordner = self.lagen.lage_ordner()
        speichere_json(os.path.join(ordner, "zustand.json"), {"fund": {"%d,%d" % k: v for k, v in self.blick.fund.items()}})
        speichere_json(os.path.join(blickwille.BDIR, "zustand.json"), {"q": self.blick.g.q})

    def lage_wechseln(self, neu, grund, von=None, manuell=False):
        """von = Lage vor dem Wechsel (bei automatischem Wechsel hat Lagen.probe d['aktuell'] schon umgestellt); manuell=True: Beschriftung von Hand (Label, 6 h Vorrang)"""
        alt = von or self.lagen.aktuell
        geloescht = None
        if manuell:
            self.lage_speichern_fuer(alt)
            geloescht = self.lagen.manuell(neu)
        else:
            self.lage_speichern_fuer(alt)
            self.lagen.d["aktuell"] = neu
            self.lagen.speichern(True)
        if alt != neu or manuell:
            self.lage_laden()
        if alt == neu and manuell:
            self.status_text["lage"] = "Lage von Hand bestaetigt: %s (%s)" % (neu, grund)
        else:
            self.lage_meldung = (time.time(), "Tisch jetzt auf %s (%s)" % ("Stehen" if neu == "stehen" else "Sitzen", grund))
            self.status_text["lage"] = self.lage_meldung[1]
        try:
            import blickwille
            with open(os.path.join(blickwille.BDIR, "lagelog.jsonl"), "a") as fh:
                fh.write(json.dumps({"t": int(time.time()), "zeit": time.strftime("%H:%M:%S"), "von": alt, "nach": neu, "grund": grund, "manuell": bool(manuell), "refs_falsch_geloescht": geloescht}, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def lage_speichern_fuer(self, l):
        if self.blick is None:
            return
        ordner = self.lagen.lage_ordner(l)
        speichere_json(os.path.join(ordner, "zustand.json"), {"fund": {"%d,%d" % k: v for k, v in self.blick.fund.items()}})

    def blick_faces(self):
        m = self.letzte
        out = []
        if not m or time.time() - self.t_msg > 3.0:
            return out
        pan, tilt = self.bew.pose_bei(m["ts"]) if self.kopf else (0.0, 0.0)       # Lage zur Bildzeit, nicht die jetzige (der Kopf faehrt weiter)
        for f in m.get("faces", []):
            tr = next((t for t in self.tracker.tracks.values() if t.box == f["box"] and t.t == m["ts"]), None)
            if tr is None:
                continue
            b = f["box"]
            ex, ey = RG.winkelfehler(b[0] + b[2] / 2.0, b[1] + b[3] / 2.0, m.get("w", 1280), m.get("h", 720), m.get("f") or 992.0)
            sp, n = self.tracker.spricht(tr, m["ts"] - 3.0, m["ts"])
            jetzt_t = time.time()
            pid_ = tr.person_id
            bekannt = pid_ is not None and jetzt_t - self.blick_gesehen.get(pid_, 0.0) < 300.0          # dieselbe Person nach kurzem Trackverlust ist nicht "neu"
            if pid_ is not None:
                self.blick_gesehen[pid_] = jetzt_t
            neu = tr.id not in self.blick_neu and (jetzt_t - tr.t_erst) < 20.0 and not bekannt
            out.append({"track": tr.id, "person_id": tr.person_id, "score": tr.score, "n": tr.n, "spricht": bool(sp > 0.05 and n >= 3), "neu": neu,
                        "pan_ort": pan + ex * self.kal.pan_vz / max(self.kal.pan_skala, 0.2), "tilt_ort": tilt + ey * self.kal.tilt_vz / max(self.kal.tilt_skala, 0.2)})
        return out

    def blick_ausfuehren(self, a, jetzt):
        ab, z = a["absicht"], a["ziel"]
        r = self.regler
        self.ziel_tid_zwang, self.ziel_sprecher = None, False
        r.suche_erlaubt = False
        if ab in ("LOOK_AT", "LISTEN_TO"):
            if z.get("person_id") is not None:
                self.ziel_person = z["person_id"]
            else:
                self.ziel_person, self.ziel_tid_zwang = None, z.get("track")
            self.blick_neu.add(z.get("track"))
            r.befehl_folgen()
        elif ab == "LOOK_DIR":
            self.ziel_person = None
            r.befehl_halten(z["pan"], z["tilt"], jetzt, a["dwell"])
        elif ab == "SEARCH":
            self.ziel_person = None
            r.befehl_folgen()
            r.suche_erlaubt = True
            r.t_gesehen = jetzt - r.SUCHE_NACH_S
        else:
            self.ziel_person = None
            r.befehl_halten(RG.Regler.RUHE[0], RG.Regler.RUHE[1], jetzt, a["dwell"])

    # ------------------------------------------------------------ Objektblick: Bilder vom Sichtdienst (nur bei Wunsch), Erkenner, Zielrichtung
    def hole_detektor(self):
        with self.detektor_lock:
            if self.detektor is None:
                self.detektor = objekte.Detektor()
            return self.detektor

    def _lies_genau(self, c, n):
        teile, rest = [], n
        while rest > 0:
            d = c.recv(min(rest, 1 << 20))
            if not d:
                return None
            teile.append(d)
            rest -= len(d)
        return b"".join(teile)

    def bild_loop(self):
        """Unix-STREAM-Socket RUN/bild.sock (0600): der Sichtdienst schickt je Verbindung ein verkleinertes BGR-Bild (<IIId h w 3 ts + Bytes), solange RUN/bild.wunsch
        besteht. Erkenner laeuft nur, wenn der Objektwunsch aktiv ist und seit dem letzten Lauf >= 0.33 s vergingen; das Bild wird danach verworfen (nur RAM)."""
        import struct
        kopf = "<IIId"
        hl = struct.calcsize(kopf)
        if os.path.exists(BILD_SOCK):
            os.unlink(BILD_SOCK)
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(BILD_SOCK)
        os.chmod(BILD_SOCK, 0o600)
        srv.listen(4)
        srv.settimeout(1.0)
        self.objekte._loesche_wunsch()                     # kein Wunsch ueberlebt einen Neustart
        while not self.stop.is_set():
            try:
                try:
                    c, _ = srv.accept()
                except socket.timeout:
                    with self.lock:
                        self.objekte.aktiv()               # abgelaufenen Wunsch beenden (loescht die Wunschdatei)
                    continue
                c.settimeout(1.0)
                try:
                    h = self._lies_genau(c, hl)
                    if h is None:
                        continue
                    bh, bw, bc, ts = struct.unpack(kopf, h)
                    n = bh * bw * bc
                    if bc != 3 or n <= 0 or n > 12_000_000:
                        continue
                    roh = self._lies_genau(c, n)
                finally:
                    c.close()
                if roh is None:
                    continue
                jetzt = time.time()
                with self.lock:
                    laeuft = self.objekte.braucht_erkennung(jetzt)
                if not laeuft:
                    continue
                det = self.hole_detektor()
                frame = np.frombuffer(roh, np.uint8).reshape(bh, bw, bc)
                try:
                    dets = det.erkenne(frame)
                finally:
                    del frame, roh
                with self.lock:
                    tr = self.objekte.verarbeite(dets, ts, bw, bh, jetzt)
                    if tr is not None:
                        self.objekt_anvisieren(tr, jetzt)
            except Exception:
                traceback.print_exc()
                time.sleep(0.5)
        srv.close()

    def objekt_anvisieren(self, tr, jetzt):
        """Treffer (Bildpixel) -> Pan/Tilt mit der Gesichtskalibrierung; haelt die Richtung im Blicktempo bis zum Ende des Wunsches; neu nur bei > 2 Grad Abweichung"""
        m = self.letzte or {}
        pose = self.bew.pose_bei(tr["ts"]) if tr.get("ts") else self.bew.ist
        pan, tilt = objekte.richtung(tr, pose, self.kal, m.get("f"), m.get("w"))
        tr["pan"], tr["tilt"] = pan, tilt
        alt = self.objekte.anvisiert
        if alt is None or abs(alt[0] - pan) > 2.0 or abs(alt[1] - tilt) > 2.0:
            self.ziel_person, self.ziel_sprecher, self.ziel_tid_zwang = None, False, None
            self.regler.suche_erlaubt = False
            self.regler.befehl_halten(pan, tilt, jetzt, max(1.0, self.objekte.rest_s(jetzt)))
            self.objekte.anvisiert = (pan, tilt)
            self.objekte.anvisiert_n += 1

    def blick_loop(self):
        import blickwille
        last_bew = 0.0
        last_schirm = 0.0
        import schirme
        import lage
        self.lagen = lage.Lagen()
        self.lage_laden()
        import sperre
        self.sperre = sperre.Sperre()
        sys.path.insert(0, os.path.expanduser("~/vision"))
        while not self.stop.is_set():
            time.sleep(0.5)
            try:
                if self.blick is None or self.kopf is None:
                    continue
                with self.lock:
                    jetzt = time.time()
                    if jetzt - last_bew > 2.0:
                        last_bew = jetzt
                        try:
                            self.blick.bewegung(json.load(open(os.path.expanduser("~/vision/state.json")))["quellen"]["kamera"].get("bewegung") or 0.0, jetzt)
                        except Exception:
                            pass
                    if jetzt - last_schirm > 3.0:
                        last_schirm = jetzt
                        try:
                            import retina_sicht as RS
                            h = RS.hook_sicht()
                            st = json.load(open(os.path.expanduser("~/vision/state.json"))).get("quellen", {})
                            self.schirme.lies(jetzt, st, h if h is not None else {"zustand": "aus"})
                            self.blick.schirm_ziele = self.schirme.ziele()
                            video = any(i["video"] for i in self.schirme.info.values())
                            a_ = self.blick.aktuell
                            if video and a_ and a_["ziel"].get("schirm") and a_["absicht"] == "LOOK_DIR":
                                self.sperre.aufschieben(a_["ziel"]["schirm"], a_["ziel"].get("text", ""))
                            self.sperre.nachsehen(video)
                            kb = (st.get("kamera") or {}).get("bewegung")
                            if kb is not None and self.blick.aktuell and self.blick.aktuell.get("zelle"):
                                self.schirme.probe(self.blick.aktuell["zelle"], float(kb), {n: i["bew"] for n, i in self.schirme.info.items()})
                                if self.schirme.korr and int(jetzt) % 120 < 3:
                                    for n, pkt in self.schirme.lerne():
                                        self.status_text["schirm%d" % n] = "Blickpunkt Schirm %d gelernt: pan %.0f tilt %.0f" % (n, pkt["pan"], pkt["tilt"])
                        except Exception:
                            traceback.print_exc()
                    ok = self.regler.modus != "aus" and self.firmware_modus == "retina-fuehrt" and not (self.lerner and self.lerner.stall)
                    a = self.blick.schritt(jetzt, self.kopf.lies(), self.blick_faces(), self.owner, zustand_ok=ok)
                    if a:
                        self.blick_ausfuehren(a, jetzt)
                        os.makedirs(blickwille.BDIR, mode=0o700, exist_ok=True)
                        p = os.path.join(blickwille.BDIR, "protokoll.jsonl")
                        with open(p, "a") as fh:
                            fh.write(json.dumps({"t": round(jetzt, 1), "zeit": time.strftime("%H:%M:%S"), "absicht": a["absicht"], "grund": a["grund"], "ziel": a["ziel"], "ausloeser": a["ausloeser"], "dwell": round(a["dwell"], 1)}, ensure_ascii=False) + "\n")
                        os.chmod(p, 0o600)
                    if self.blick.funde_gesamt and int(jetzt) % 60 == 0:
                        self.lage_speichern()
                    self.blick.sinne["sehen"] = (jetzt - self.t_msg < 5.0) and not (self.lerner and self.lerner.stall)
                    if jetzt - getattr(self, "_t_hoer", 0) > 30:
                        self._t_hoer = jetzt
                        try:
                            self.blick.sinne["hoeren"] = subprocess.run(["systemctl", "--user", "is-active", "retina-self"], capture_output=True, text=True, timeout=5).stdout.strip() == "active"
                        except Exception:
                            self.blick.sinne["hoeren"] = False
            except uvc.KopfWeg:
                time.sleep(2)
            except Exception:
                traceback.print_exc()
                time.sleep(1)

    def lerner_loop(self):
        while not self.stop.is_set():
            time.sleep(3.0)
            try:
                if self.lerner is not None:
                    with self.lock:
                        self.lerner.tick()
            except uvc.KopfWeg:
                pass
            except Exception:
                traceback.print_exc()

    def lauf(self):
        ts = [threading.Thread(target=f, daemon=True, name=f.__name__) for f in (self.sicht_loop, self.steuer_loop, self.regler_loop, self.bewegung_loop, self.bild_loop)]
        for t in ts:
            t.start()
        threading.Thread(target=self.lerner_loop, daemon=True, name="lerner").start()
        try:
            import blickwille
            self.blick = blickwille.Blickwille()
            try:
                z = json.load(open(os.path.join(blickwille.BDIR, "zustand.json")))
                self.blick.g.q.update(z.get("q", {}))
            except Exception:
                pass
            self.blick.aktiv = not os.path.exists(os.path.join(blickwille.BDIR, "AUS"))
            threading.Thread(target=self.blick_loop, daemon=True, name="blick").start()
        except Exception:
            traceback.print_exc()
        try:
            import zubringer
            self.zub = zubringer.Zubringer(self)
            threading.Thread(target=self.zub.lauf, daemon=True, name="zubringer").start()
        except Exception:
            traceback.print_exc()
        try:
            import stimme
            self.stm = stimme.Verknuepfer(self)
            threading.Thread(target=self.stm.lauf, daemon=True, name="stimme").start()
        except Exception:
            traceback.print_exc()
        try:
            import gespraech
            self.gespraech = gespraech.Gespraech(self)
            threading.Thread(target=self.gespraech.lauf, daemon=True, name="gespraech").start()
        except Exception:
            traceback.print_exc()
        print("pixy-kopf: bereit (pid %d)" % os.getpid(), flush=True)
        while not self.stop.is_set():
            time.sleep(1)
            try:
                if int(time.time()) % 600 == 0:
                    with self.lock:
                        self.personen.aufraeumen_duplikate()
            except Exception:
                traceback.print_exc()


def main():
    d = Kopfd()
    import signal
    signal.signal(signal.SIGTERM, lambda *_: d.stop.set())
    signal.signal(signal.SIGINT, lambda *_: d.stop.set())
    d.lauf()
    # sauber beenden: Kopf in Ruhestellung nur auf ausdruecklichen Befehl; hier nichts bewegen
    return 0


if __name__ == "__main__":
    sys.exit(main())
