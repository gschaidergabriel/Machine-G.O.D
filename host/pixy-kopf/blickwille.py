"""blickwille.py -- Aufmerksamkeit / Blickwille des PIXY-Kopfes (Stufe ueber der Motorik, unter Machine God). Nur PIXY (innen am PC).
Der Kopf waehlt laufend selbst, wohin er schaut (LOOK_AT / LISTEN_TO / LOOK_DIR / SEARCH / RUHE), wie ein Mensch: Auffaelliges zieht den Blick (neues Gesicht, Sprecher/Mundbewegung,
Bewegung im Raum), Unveraendertes wird langweilig (Gewoehnung), Neugier auf wenig Gesehenes (eigene Raumkarte in Pan/Tilt-Zellen), Rueckkehr zum Wichtigen (Gespraechspartner, Andreas wenn er spricht),
natuerlicher Rhythmus (Verweilen 3-12 s, nie Blickwechsel unter 2,5 s Abstand, gelegentlich Ruhe). Machine Gods Absichten (Steuerweg) haben immer Vorrang (mg_befehl) und halten 60 s.
Selbstlernend: jeder Blick bekommt ein Ergebnis (etwas gefunden? Sprecher bestaetigt? Machine God hat es aufgegriffen?); Ausloeser-Gewichte steigen/fallen. Gewichte sind versioniert,
ein Kandidat wird zu 20 % der Blicke im A/B-Betrieb erprobt und nur uebernommen, wenn er pro Blick mehr findet und nicht hektischer ist. Alles reine Zahlen/Text, keine Bilder."""
import json
import math
import os
import random
import time

import regler as RG

DATA = os.environ.get("PIXY_KOPF_DATA") or os.path.expanduser("~/.local/share/pixy-kopf")
BDIR = os.path.join(DATA, "blick")
PAN_ZELLEN = list(range(-90, 91, 30))          # Pan-Mitten der Zellen
TILT_ZELLEN = [-5, 15, 35]
AUSLOESER = ("gesicht_neu", "sprecher", "mund", "bewegung", "neugier", "partner", "ruhe", "schirm")
PRIOR = {"gesicht_neu": 1.0, "sprecher": 1.3, "mund": 0.8, "bewegung": 0.7, "neugier": 0.6, "partner": 0.7, "ruhe": 0.35, "schirm": 0.9}
MIN_ABSTAND_S = 2.5
MG_HALTEN_S = 60.0


def zelle(pan, tilt):
    p = min(PAN_ZELLEN, key=lambda c: abs(c - pan))
    t = min(TILT_ZELLEN, key=lambda c: abs(c - tilt))
    return (p, t)


class Gewichte:
    """Ausloeser-Gewichte, versioniert (blickgewichte-vNNN.json, aktiv.json). q = laufender Mittelwert des Ergebnisses je Ausloeser (0..1)."""
    def __init__(self, q=None, version=0):
        self.q = dict(q) if q else {a: 0.5 for a in AUSLOESER}
        self.version = version

    def w(self, a):
        return PRIOR[a] * (0.4 + 1.2 * self.q.get(a, 0.5))        # 0,4x .. 1,6x des Vorwissens

    def lernen(self, a, r, rate=0.08):
        self.q[a] = (1 - rate) * self.q.get(a, 0.5) + rate * r

    def kopie(self):
        return Gewichte(self.q, self.version)

    def speichern(self, ordner=None):
        ordner = ordner or BDIR
        os.makedirs(ordner, mode=0o700, exist_ok=True)
        v = max([int(f[15:18]) for f in os.listdir(ordner) if f.startswith("blickgewichte-v") and f.endswith(".json")] or [0]) + 1
        p = os.path.join(ordner, "blickgewichte-v%03d.json" % v)
        json.dump({"q": self.q, "version": v}, open(p, "w"))
        os.chmod(p, 0o600)
        self.version = v
        return v

    @classmethod
    def laden(cls, version, ordner=None):
        d = json.load(open(os.path.join(ordner or BDIR, "blickgewichte-v%03d.json" % version)))
        return cls(d["q"], d["version"])


class Blickwille:
    def __init__(self, uhr=time.time, rng=None, ordner=None, gew=None):
        self.uhr = uhr
        self.r = rng or random.Random()
        self.ordner = ordner or BDIR
        self.aktiv = True
        self.g = gew or Gewichte()
        self.kand = None                 # Kandidat im A/B-Betrieb
        self.ab = {"akt": [0, 0.0, 0], "kand": [0, 0.0, 0]}     # je Arm: Blicke, Funde, Wechsel
        self.besuche = {}                # Zelle -> abklingende Besuche
        self.fund = {}                   # Zelle -> Funde (Gesicht/Sprecher dort)
        self.gewohnt = {}                # Ziel-Schluessel -> (Wert 0..1, Zeit)
        self.ort_person = {}             # pid -> (pan, tilt, zeit)
        self.aktuell = None              # laufender Blick
        self.t_wechsel = 0.0
        self.t_ruhe = self.uhr()
        self.mg_bis = 0.0
        self.letzter_sprecher = None     # (pid, zeit)
        self.bewegung_basis = None
        self.bew_boost = 0.0
        self.protokoll = []              # (zeit, absicht, grund, ziel) -- im Speicher; Datei per schreibe_protokoll
        self.arm = "akt"
        self.schirm_ziele = []           # [(N, pan, tilt, text)]: Schirme mit laufendem Video und bekanntem Blickpunkt (kommt aus schirme.py/Retina)
        self.sinne = {"sehen": True, "hoeren": True, "schirm": True}   # von kopfd gesetzt: ist der Sinn gerade da?
        self.t_gesicht = uhr()
        self.t_stimme = uhr()
        self.uebersprungen = {}
        self.funde_gesamt = 0
        self.blicke_gesamt = 0
        self.lernrate = 0.08
        self.mit_gedaechtnis = True
        self.mg_aufgegriffen = 0

    # ---------------------------------------------------------------- Eingaben
    def mg_befehl(self, jetzt=None):
        """Machine God hat gesprochen: eigener Blickwille ruht 60 s; ein laufender Blick zaehlt als 'aufgegriffen'."""
        jetzt = jetzt or self.uhr()
        self.mg_bis = jetzt + MG_HALTEN_S
        if self.aktuell and jetzt - self.aktuell["t"] < 30:
            self.aktuell["mg"] = True
        self.aktuell = None

    def sprecher(self, pid, jetzt=None):
        self.letzter_sprecher = (pid, jetzt or self.uhr())
        self.t_stimme = jetzt or self.uhr()

    def bewegung(self, wert, jetzt=None):
        """globaler Bewegungswert der Kamera (state.json): Ausreisser nach oben = Arousal"""
        if self.bewegung_basis is None:
            self.bewegung_basis = [wert, 0.01]
            return
        m, v = self.bewegung_basis
        z = (wert - m) / math.sqrt(v + 1e-6)
        self.bewegung_basis = [m + 0.02 * (wert - m), v + 0.02 * ((wert - m) ** 2 - v)]
        if z > 3.0:
            self.bew_boost = min(2.0, z / 4.0)

    def _hab(self, key, jetzt):
        w, t = self.gewohnt.get(key, (0.0, jetzt))
        return w * math.exp(-(jetzt - t) / 120.0)

    def _gewoehne(self, key, jetzt):
        self.gewohnt[key] = (min(1.0, self._hab(key, jetzt) + 0.4), jetzt)

    def _besuch(self, c, jetzt):
        v, t = self.besuche.get(c, (0.0, jetzt))
        return v * math.exp(-(jetzt - t) / 600.0)

    # ---------------------------------------------------------------- Wahl
    def kandidaten(self, jetzt, pos, faces, owner_pid):
        """faces: Liste dict(track, person_id, spricht(bool), neu(bool), pan_ort(Grad, Blickrichtung dieses Gesichts), tilt_ort). -> Liste (score, absicht, grund, ziel, ausloeser)"""
        g = self.kand.kopie() if (self.kand is not None and self.arm == "kand") else self.g
        out = []
        sp = self.letzter_sprecher
        for f in faces:
            key = "p%s" % (f.get("person_id") or "t%s" % f["track"])
            h = self._hab(key, jetzt)
            if f.get("neu"):
                out.append((g.w("gesicht_neu") * 1.2 * (1 - 0.6 * h), "LOOK_AT", "neues Gesicht", {"track": f["track"], "person_id": f.get("person_id")}, "gesicht_neu"))
            if f.get("spricht"):
                bonus = 1.3 if f.get("person_id") == owner_pid else 1.0           # Andreas bleibt besonders, wenn er spricht
                out.append((g.w("mund") * 1.1 * bonus, "LISTEN_TO", "Mundbewegung", {"track": f["track"], "person_id": f.get("person_id")}, "mund"))
            if sp and jetzt - sp[1] < 8.0 and sp[0] is not None and f.get("person_id") == sp[0]:
                out.append((g.w("sprecher") * 1.4 * (1.3 if sp[0] == owner_pid else 1.0), "LISTEN_TO", "Stimme erkannt", {"track": f["track"], "person_id": sp[0]}, "sprecher"))
            # Gespraechspartner / Andreas: zurueckkehren, aber nicht Dauerziel (Gewoehnung)
            if f.get("person_id") is not None and (f.get("person_id") == owner_pid or (sp and sp[0] == f.get("person_id") and jetzt - sp[1] < 90)):
                out.append((g.w("partner") * 0.8 * (1 - 0.7 * h), "LOOK_AT", "Gespraechspartner", {"track": f["track"], "person_id": f.get("person_id")}, "partner"))
        if sp and jetzt - sp[1] < 8.0 and sp[0] is not None and not any(f.get("person_id") == sp[0] for f in faces):
            ort = self.ort_person.get(sp[0])
            if ort:
                out.append((g.w("sprecher") * 1.0, "LOOK_DIR", "Stimme, Sprecher nicht im Bild", {"pan": ort[0], "tilt": ort[1]}, "sprecher"))
            else:
                out.append((g.w("sprecher") * 0.8, "SEARCH", "Stimme ohne sichtbares Gesicht", {}, "sprecher"))
        # Video auf einem Bildschirm: zuschauen (Gewoehnung: nach einem Blick wird derselbe Schirm ~2 min langweiliger)
        for (n, spn, stl, text) in self.schirm_ziele:
            h = self._hab("s%d" % n, jetzt)
            out.append((g.w("schirm") * 1.2 * (1 - 0.7 * h), "LOOK_DIR", "Video auf Schirm %d" % n, {"pan": float(spn), "tilt": float(stl), "schirm": n, "text": text}, "schirm"))
        # Neugier: wenig gesehene Zellen, Naehe bevorzugt (keine weiten Spruenge ohne Grund)
        cur = zelle(*pos)
        for pz in PAN_ZELLEN:
            for tz in TILT_ZELLEN:
                c = (pz, tz)
                if c == cur and faces:
                    continue
                nov = 1.0 / (1.0 + 2.0 * self._besuch(c, jetzt))
                inter = 1.0 + (0.8 * min(self.fund.get(c, 0), 6) if self.mit_gedaechtnis else 0.0)
                dist = math.hypot(pz - pos[0], (tz - pos[1]) * 1.5)
                dampf = 0.35 if (sp and jetzt - sp[1] < 20 and any(f.get("person_id") == sp[0] for f in faces)) else 1.0       # wer gerade spricht und im Bild ist, hat den Blick
                out.append((dampf * g.w("neugier") * nov * inter * (1.0 / (1.0 + (dist / 45.0) ** 2)) * (1.0 + 0.6 * self.bew_boost) * 0.55, "LOOK_DIR", "wenig gesehen" if nov > 0.6 else "nachsehen",
                            {"pan": float(pz), "tilt": float(tz)}, "bewegung" if self.bew_boost > 0.6 else "neugier"))
        # Ruhe: wird mit der Zeit seit der letzten Ruhe wahrscheinlicher, bei Reizen weniger
        seit = jetzt - self.t_ruhe
        reiz = len(faces) * 0.15 + (0.4 if sp and jetzt - sp[1] < 20 else 0.0)
        out.append((g.w("ruhe") * max(0.0, (seit - 90.0) / 150.0) * max(0.2, 1.0 - reiz), "RUHE", "Pause", {}, "ruhe"))
        return out

    def _waehle(self, kand):
        if not kand:
            return None
        T = 0.22
        m = max(s for s, *_ in kand)
        w = [math.exp((s - m) / T) for s, *_ in kand]
        x = self.r.random() * sum(w)
        for wi, k in zip(w, kand):
            x -= wi
            if x <= 0:
                return k
        return kand[-1]

    def schritt(self, jetzt, pos, faces, owner_pid, zustand_ok=True):
        """-> None (nichts aendern) oder dict(absicht, grund, ziel, dwell, ausloeser). Erst entscheiden, wenn der aktuelle Blick ausgedient hat (Verweilzeit) bzw. etwas Dringendes passiert."""
        if not self.aktiv or not zustand_ok or jetzt < self.mg_bis:
            return None
        if faces:
            self.t_gesicht = jetzt
        for f in faces:
            if f.get("person_id") is not None and f.get("pan_ort") is not None and f.get("score", 1.0) >= 0.5 and f.get("n", 99) >= 6:       # nur sichere, stabile Treffer merken (kein Spiegelbild/Poster)
                self.ort_person[f["person_id"]] = (f["pan_ort"], f["tilt_ort"], jetzt)
        if faces:
            c = zelle(*pos)
            self.fund[c] = self.fund.get(c, 0) + 0            # Funde werden beim Bewerten gezaehlt
        a = self.aktuell
        if a is not None:
            self._bewerte_laufend(a, jetzt, faces)
            if jetzt < a["bis"]:
                # Unterbrechung nur durch Dringendes: Stimme eines Sprechers, den wir nicht ansehen
                sp = self.letzter_sprecher
                dringend = sp and jetzt - sp[1] < 3.0 and a["absicht"] not in ("LISTEN_TO",) and a["ausloeser"] != "sprecher" and jetzt - a["t"] >= MIN_ABSTAND_S + 2.0
                if not dringend:
                    return None
            self._abschliessen(a, jetzt)
        if jetzt - self.t_wechsel < MIN_ABSTAND_S:
            return None
        wahl = self._waehle(self.kandidaten(jetzt, pos, faces, owner_pid))
        if wahl is None:
            return None
        score, absicht, grund, ziel, ausl = wahl
        dwell = {"LOOK_AT": self.r.uniform(8, 20), "LISTEN_TO": self.r.uniform(8, 18), "LOOK_DIR": self.r.uniform(6, 12), "SEARCH": self.r.uniform(7, 12), "RUHE": self.r.uniform(20, 40)}[absicht]
        self.arm = "kand" if (self.kand is not None and self.r.random() < 0.2) else "akt"
        self.aktuell = {"t": jetzt, "bis": jetzt + dwell, "absicht": absicht, "grund": grund, "ziel": ziel, "ausloeser": ausl, "gefunden": False, "mg": False, "arm": self.arm, "zelle": None}
        self.t_wechsel = jetzt
        if absicht == "RUHE":
            self.t_ruhe = jetzt
        if absicht == "LOOK_DIR":
            c = zelle(ziel["pan"], ziel["tilt"])
            self.aktuell["zelle"] = c
            self.besuche[c] = (self._besuch(c, jetzt) + 1.0, jetzt)
        self.protokoll.append((jetzt, absicht, grund, ziel))
        del self.protokoll[:-500]
        self.ab[self.arm][2] += 1
        return {"absicht": absicht, "grund": grund, "ziel": ziel, "dwell": dwell, "ausloeser": ausl}

    # ---------------------------------------------------------------- Ergebnis / Lernen
    def _bewerte_laufend(self, a, jetzt, faces):
        if a["gefunden"]:
            return
        if a["ziel"].get("schirm"):
            if any(z[0] == a["ziel"]["schirm"] for z in self.schirm_ziele) and jetzt - a["t"] >= 3.0:
                a["gefunden"] = True                                 # das Video lief wirklich noch, als der Kopf hinsah
            return
        if a["absicht"] in ("LOOK_DIR", "SEARCH", "RUHE") and faces and jetzt - a["t"] >= 1.5:
            a["gefunden"] = True
            if a["zelle"] is not None:
                self.fund[a["zelle"]] = self.fund.get(a["zelle"], 0) + 1
        elif a["absicht"] in ("LOOK_AT", "LISTEN_TO") and any(f.get("person_id") == a["ziel"].get("person_id") or f["track"] == a["ziel"].get("track") for f in faces) and jetzt - a["t"] >= 2.0:
            if a["absicht"] == "LOOK_AT" or any(f.get("spricht") for f in faces):
                a["gefunden"] = True

    def _abschliessen(self, a, jetzt):
        r = 1.0 if a["gefunden"] else 0.0
        if not a["gefunden"] and a["absicht"] == "LOOK_DIR" and a["grund"].startswith("Stimme") and a["ziel"].get("pan") is not None:
            for pid, o in list(self.ort_person.items()):                       # gemerkter Ort war falsch -> vergessen statt immer wieder hinsehen
                if abs(o[0] - a["ziel"]["pan"]) < 1.0 and abs(o[1] - a["ziel"]["tilt"]) < 1.0:
                    self.ort_person.pop(pid, None)
        if a["mg"]:
            r = min(1.0, r + 0.5)
            self.mg_aufgegriffen += 1
        if a["absicht"] == "RUHE":
            r = 0.5                      # Ruhe ist weder Erfolg noch Misserfolg
        grund = self._lern_sperre(a, r, jetzt)
        if grund:
            self.uebersprungen[grund] = self.uebersprungen.get(grund, 0) + 1
            return
        g = self.kand if (a["arm"] == "kand" and self.kand is not None) else self.g
        g.lernen(a["ausloeser"], r, self.lernrate)
        self.blicke_gesamt += 1
        self.funde_gesamt += 1 if a["gefunden"] else 0
        arm = self.ab[a["arm"]]
        arm[0] += 1
        arm[1] += 1.0 if a["gefunden"] else 0.0
        if a["absicht"] in ("LOOK_AT", "LISTEN_TO"):
            self._gewoehne("p%s" % a["ziel"].get("person_id", "t%s" % a["ziel"].get("track")), jetzt)
        if a["ziel"].get("schirm"):
            self._gewoehne("s%d" % a["ziel"]["schirm"], jetzt)
        self._kandidat_pruefen()

    BRAUCHT = {"sprecher": ("sehen", "hoeren"), "mund": ("sehen",), "gesicht_neu": ("sehen",), "partner": ("sehen",), "neugier": ("sehen",), "bewegung": ("sehen",), "ruhe": (), "schirm": ("sehen", "schirm")}

    def _lern_sperre(self, a, r, jetzt):
        """Schutz vor Lernen aus Nichts: (1) fehlt ein Sinn, den der Ausloeser braucht -> nichts lernen; (2) niemand da (3 min kein Gesicht und keine Stimme) -> kein Ergebnis sagt etwas;
        (3) Stimmen kommen, aber seit 20 min kein Gesicht (Kamera schaut woanders/blind): der Misserfolg liegt an der Lage, nicht am Ausloeser -> kein Absenken."""
        for sinn in self.BRAUCHT.get(a["ausloeser"], ()):
            if not self.sinne.get(sinn, True):
                return "sinn_%s_aus" % sinn
        if jetzt - max(self.t_gesicht, self.t_stimme) > 180:
            return "niemand_da"
        if r < 0.5 and a["ausloeser"] in ("sprecher", "mund", "gesicht_neu", "partner") and jetzt - self.t_gesicht > 1200:
            return "kein_gesicht_seit_20min"
        return None

    def _kandidat_pruefen(self):
        """alle 60 eigenen Blicke ohne Kandidat: Kandidat = aktuelle Schaetzung q; nach je 40 Blicken beider Arme entscheiden"""
        if self.kand is None:
            if self.ab["akt"][0] >= 60:
                self.kand = self.g.kopie()
                self.ab = {"akt": [0, 0.0, 0], "kand": [0, 0.0, 0]}
            return
        a, k = self.ab["akt"], self.ab["kand"]
        if a[0] >= 80 and k[0] >= 80:
            ra, rk = a[1] / a[0], k[1] / k[0]
            pp = (a[1] + k[1]) / (a[0] + k[0])
            z = (rk - ra) / math.sqrt(max(pp * (1 - pp), 1e-9) * (1.0 / a[0] + 1.0 / k[0]))
            if rk >= 1.15 * ra and z >= 1.28 and k[2] <= 1.2 * a[2] * (k[0] / max(1, a[0])) + 3:      # deutlich mehr Funde je Blick (einseitig ~90 %) UND nicht hektischer
                self.kand.speichern(self.ordner)
                self.g = self.kand
                self._log("uebernommen", {"version": self.g.version, "funde_je_blick_akt": round(ra, 3), "funde_je_blick_kand": round(rk, 3), "z": round(z, 2)})
            else:
                self._log("verworfen", {"funde_je_blick_akt": round(ra, 3), "funde_je_blick_kand": round(rk, 3), "z": round(z, 2)})
            self.kand = None
            self.ab = {"akt": [0, 0.0, 0], "kand": [0, 0.0, 0]}

    def _log(self, art, d):
        os.makedirs(self.ordner, mode=0o700, exist_ok=True)
        p = os.path.join(self.ordner, "blicklernen.jsonl")
        with open(p, "a") as fh:
            fh.write(json.dumps(dict(d, t=int(self.uhr()), art=art)) + "\n")
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass

    def zeile(self):
        a = self.aktuell
        if not a:
            return "Blickwille: kein eigener Blick (Machine God fuehrt)" if self.uhr() < self.mg_bis else "Blickwille: wartet"
        z = a["ziel"]
        if z.get("schirm"):
            return "schaue Video auf Schirm %d%s" % (z["schirm"], (": " + z["text"]) if z.get("text") else "")
        wohin = {"LOOK_AT": "schaue zu einem Gesicht", "LISTEN_TO": "hoere zu / schaue zum Sprecher", "LOOK_DIR": "schaue nach Pan %d Tilt %d" % (z.get("pan", 0), z.get("tilt", 0)), "SEARCH": "suche", "RUHE": "ruhe"}[a["absicht"]]
        return "%s: %s" % (wohin, a["grund"])
