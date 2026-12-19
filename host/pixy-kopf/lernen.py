"""lernen.py -- Selbstlernen der Kopf-Motorik im Dauerbetrieb (lokal, nur Zahlen, 0600).
1. Jede echte Folge-Bewegung ist ein Beispiel (Fehler vorher, Befehl, Fehler 1-2,6 s danach) -> beispiele.jsonl (Ringpuffer ~4000).
2. Nachtraining im Hintergrund (nice, mem-guard, nur bei Ruhe/Last): S nachziehen, Kandidat trainieren -> Vorpruefung (Simulator + echte Zustaende) -> Schattenbetrieb
   (der Kandidat rechnet an den echten Entscheidungen mit, bewegt nichts) -> Uebernahme nur wenn messbar besser (>=5 %), sonst verwerfen. Regler = letzter Rueckfall, jede Version bleibt (Rueckweg `pixy-kopf motorik N`).
3. Fortschritt: stuendliche Kennzahlen (kpi.jsonl): mittlerer Zielfehler, Zeit-bis-Ziel; eine Zeile davon geht an Machine God.
4. Sanftes Erkunden: kleine Auslenkungen (<= 4 Grad) nur wenn der Kopf ruhig zentriert ist, max. 12/Tag, mindestens 5 min Abstand.
5. Sprecher-Zielwahl: ob das Gesicht mit der meisten Mundbewegung wirklich der Sprecher war (Stimme bestaetigt) -> waehlt das Gewicht (20/40/80)."""
import json
import math
import os
import random
import subprocess
import time

import numpy as np

import motorik as M

BEISPIELE = os.path.join(M.MDIR, "beispiele.jsonl")
KPI = os.path.join(M.MDIR, "kpi.jsonl")
STAND = os.path.join(M.MDIR, "lernstand.json")
PROTOKOLL = os.path.join(M.MDIR, "lernprotokoll.jsonl")
NACH_NEUEN = int(os.environ.get("PIXY_NACH_NEUEN", "150"))
SCHATTEN_MIN, SCHATTEN_MAX, BESSER_FAKTOR = 40, 240, 0.95


def _anhaengen(pfad, obj, max_zeilen=None):
    os.makedirs(os.path.dirname(pfad), mode=0o700, exist_ok=True)
    neu = not os.path.exists(pfad)
    with open(pfad, "a") as fh:
        fh.write(json.dumps(obj, separators=(",", ":")) + "\n")
    if neu:
        os.chmod(pfad, 0o600)
    if max_zeilen and os.path.getsize(pfad) > max_zeilen * 220:
        z = open(pfad).read().splitlines()
        if len(z) > max_zeilen:
            tmp = pfad + ".tmp"
            open(tmp, "w").write("\n".join(z[-int(max_zeilen * 0.8):]) + "\n")
            os.chmod(tmp, 0o600)
            os.replace(tmp, pfad)


class Lerner:
    def __init__(self, kopfd, uhr=time.time, verzeichnis=None):
        self.k, self.uhr = kopfd, uhr
        if verzeichnis:
            M.MDIR = verzeichnis
            globals().update(BEISPIELE=os.path.join(verzeichnis, "beispiele.jsonl"), KPI=os.path.join(verzeichnis, "kpi.jsonl"), STAND=os.path.join(verzeichnis, "lernstand.json"), PROTOKOLL=os.path.join(verzeichnis, "lernprotokoll.jsonl"))
        self.offen = []                      # laufende Beispiele
        import collections
        self.cmd_zeiten = collections.deque(maxlen=50)
        self.stall = 0
        self.st = self._lade()
        self.t_fehler = 0.0                  # bis wohin d.fehler schon in die KPI eingeflossen ist
        self.kpi = {"fehler": [], "locks": [], "t_stoer": None, "t_letzt": 0.0, "stunde": int(self.uhr() // 3600)}
        self.shadow = None                   # dict(kand=Netz, version, n, r_act, r_kand, P)
        self.kand_live = None
        self.t_zentriert = None
        self.proc = None
        self.hits = self.st.setdefault("sprecher", {"20": [0, 0], "40": [0, 0], "80": [0, 0]})

    def _lade(self):
        try:
            return json.load(open(STAND))
        except Exception:
            return {"beispiele_gesamt": 0, "beim_letzten_training": 0, "erkundet": {}, "kandidat": None}

    def _speichere(self):
        tmp = STAND + ".tmp"
        os.makedirs(os.path.dirname(STAND), mode=0o700, exist_ok=True)
        json.dump(self.st, open(tmp, "w"))
        os.chmod(tmp, 0o600)
        os.replace(tmp, STAND)

    # ---------------------------------------------------------------- 1. Beispiele
    def beobachte(self, jetzt, pos, neu, regler, version, ziel_tid):
        """aufgerufen nach jedem Regler-Schritt (unter dem Kopfd-Lock)"""
        if neu is None or regler.zustand != "folgt" or not regler.letzter_fehler:
            return
        ex, ey, _ = regler.letzter_fehler
        cmd = (round(neu[0]) - round(pos[0]), round(neu[1]) - round(pos[1]))
        if cmd == (0, 0):
            return
        self.cmd_zeiten.append(jetzt)
        self.offen.append({"t": jetzt, "vor": [round(ex, 2), round(ey, 2)], "cmd": list(cmd), "pos": [pos[0], pos[1]], "mod": "netz" if regler.netz is not None else "regler", "ver": version, "tid": ziel_tid})
        if self.shadow is not None and self.kand_live is not None:
            c = self.kand_live.entscheide(ex, ey, jetzt)
            P = self.shadow["P0"]                   # vertrauenswuerdiges Modell (Babbling), nicht das vom Kandidaten selbst nachgezogene
            self.kand_live.prev, self.kand_live.t_cmd = (float(cmd[0]), float(cmd[1])), jetzt        # Zustand an das echt Ausgefuehrte angleichen
            ra = max(abs(ex + P["S_pan"] * cmd[0]), abs(ey + P["S_tilt"] * cmd[1]))
            rk = max(abs(ex + P["S_pan"] * c[0]), abs(ey + P["S_tilt"] * c[1]))
            self.shadow["n"] += 1
            self.shadow["r_act"] += ra
            self.shadow["r_kand"] += rk

    def tick(self, jetzt=None):
        jetzt = jetzt or self.uhr()
        k = self.k
        fertig = [b for b in self.offen if jetzt - b["t"] >= 2.7]
        self.offen = [b for b in self.offen if jetzt - b["t"] < 2.7]
        for b in fertig:
            # Fenster endet VOR dem naechsten Befehl (sonst steckt dessen Wirkung mit im Beispiel -> verzerrte Verstaerkung)
            t_next = min([z for z in self.cmd_zeiten if z > b["t"] + 0.05] or [b["t"] + 2.6])
            ende = min(b["t"] + 2.6, t_next)
            ser = [(t, ex, ey) for t, ex, ey in list(k.fehler) if b["t"] + 0.9 <= t <= ende]
            nach = None if not ser else [round(float(np.median([s[1] for s in ser])), 2), round(float(np.median([s[2] for s in ser])), 2)]
            b["nach"] = nach
            b["ok"] = bool(nach is not None and k.ziel and k.ziel.get("track") == b["tid"])
            # Stillstands-Waechter: Befehl >= 4 Grad, aber das Bild bewegt sich gar nicht -> Motor/Kopf reagiert nicht. Solche Beispiele werden NICHT zum Lernen benutzt.
            if b["ok"] and max(abs(b["cmd"][0]), abs(b["cmd"][1])) >= 4:
                wirk = abs(b["nach"][0] - b["vor"][0]) + abs(b["nach"][1] - b["vor"][1])
                if wirk < 0.25 * (abs(b["cmd"][0]) + abs(b["cmd"][1])):
                    self.stall += 1
                    b["ok"], b["stall"] = False, True
                else:
                    self.stall = 0
            if self.stall >= 5 and k.regler.modus != "aus":
                k.regler.modus = "aus"
                k.status_text["kopf"] = "STOPP: Kopf reagiert nicht auf Befehle (%d Schritte ohne Bildbewegung) - Regler aus, USB-Stecker der PIXY ziehen/stecken" % self.stall
                _anhaengen(PROTOKOLL, {"t": int(self.uhr()), "art": "stillstand", "stall": self.stall})
            _anhaengen(BEISPIELE, b, 4000)
            self.st["beispiele_gesamt"] = self.st.get("beispiele_gesamt", 0) + 1
        self._kpi(jetzt)
        if fertig:
            self._speichere()
        self._pruefe_schatten()
        self._plane_training(jetzt)
        self._erkunden(jetzt)

    # ---------------------------------------------------------------- 3. KPI
    def _kpi(self, jetzt):
        k = self.k
        for t, ex, ey in list(k.fehler):
            if t <= self.t_fehler:
                continue
            self.t_fehler = t
            e = max(abs(ex), abs(ey))
            self.kpi["fehler"].append(e)
            ks = self.kpi
            if e > 6.0 and ks["t_stoer"] is None:
                ks["t_stoer"] = t
            elif e <= 5.0 and ks["t_stoer"] is not None:
                dt = t - ks["t_stoer"]
                if dt < 8.0:
                    ks["locks"].append(dt)
                ks["t_stoer"] = None
            elif ks["t_stoer"] is not None and t - ks["t_stoer"] > 8.0:
                ks["t_stoer"] = None
        st = int(jetzt // 3600)
        if st != self.kpi["stunde"] and self.kpi["fehler"]:
            f = np.array(self.kpi["fehler"])
            z = {"t": int(jetzt), "version": self._version(), "bilder": len(f), "zielfehler_mittel": round(float(f.mean()), 2), "zielfehler_p90": round(float(np.percentile(f, 90)), 2),
                 "lock_s_median": None if not self.kpi["locks"] else round(float(np.median(self.kpi["locks"])), 2), "locks": len(self.kpi["locks"]), "beispiele": self.st.get("beispiele_gesamt", 0)}
            _anhaengen(KPI, z, 2000)
            self.kpi.update(fehler=[], locks=[], stunde=st)
        elif st != self.kpi["stunde"]:
            self.kpi["stunde"] = st

    def _version(self):
        try:
            return json.load(open(os.path.join(M.MDIR, "aktiv.json"))).get("version")
        except Exception:
            return None

    def kpi_zeile(self):
        """eine Kurzzeile fuer Machine God: Verlauf der letzten Tage"""
        try:
            z = [json.loads(l) for l in open(KPI)][-48:]
        except Exception:
            return None
        if not z:
            return None
        tage = {}
        for x in z:
            tage.setdefault(time.strftime("%d.%m.", time.localtime(x["t"])), []).append(x)
        teile = []
        for tag, L in list(tage.items())[-3:]:
            fe = np.mean([x["zielfehler_mittel"] for x in L])
            lk = [x["lock_s_median"] for x in L if x["lock_s_median"] is not None]
            teile.append("%s %.1f° %s" % (tag, fe, ("%.1fs" % np.median(lk)) if lk else "-"))
        return "Motorik v%s lernt: Zielfehler/Zeit-bis-Ziel %s; %d Beispiele" % (self._version(), " | ".join(teile), self.st.get("beispiele_gesamt", 0))

    # ---------------------------------------------------------------- 2. Nachtraining + Schatten
    def _plane_training(self, jetzt):
        if self.proc is not None:
            if self.proc.poll() is None:
                return
            rc = self.proc.returncode
            self.proc = None
            self._training_fertig(rc)
            return
        neu = self.st.get("beispiele_gesamt", 0) - self.st.get("beim_letzten_training", 0)
        if self.stall > 0 or neu < NACH_NEUEN or self.shadow is not None or self.k.regler.netz is None:
            return
        if jetzt - self.st.get("t_letztes_training", 0) < 1800:
            return
        try:
            if os.getloadavg()[0] > 14 or subprocess.run([os.path.expanduser("~/.local/bin/mem-guard")], timeout=10).returncode != 0:
                return
        except Exception:
            return
        self.st["t_letztes_training"] = jetzt
        self.st["beim_letzten_training"] = self.st.get("beispiele_gesamt", 0)
        self._speichere()
        self.proc = subprocess.Popen(["nice", "-n", "12", os.path.expanduser("~/.local/share/retina-venv/bin/python"), os.path.join(os.path.dirname(os.path.abspath(__file__)), "motorik.py"), "nachtrain"],
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def _training_fertig(self, rc):
        try:
            b = json.load(open(os.path.join(M.MDIR, "kandidat.json")))
        except Exception:
            b = None
        _anhaengen(PROTOKOLL, {"t": int(self.uhr()), "art": "training_fertig", "rc": rc, "bericht": b})
        if rc == 0 and b and b.get("vorpruefung_ok"):
            self._starte_schatten(b)

    def _starte_schatten(self, b):
        P = b["P"]
        P["Lobs"] = P.get("Lobs", 0.35)
        kand = M.Netz.laden(os.path.join(M.MDIR, "v%03d.json" % b["version"]))
        self.shadow = {"version": b["version"], "n": 0, "r_act": 0.0, "r_kand": 0.0, "P": P, "P0": b.get("P0") or P, "t": self.uhr()}
        self.kand_live = kand.kopie()

    def _pruefe_schatten(self):
        s = self.shadow
        if s is not None and self.stall > 0:
            self.shadow = self.kand_live = None            # Beobachtung unbrauchbar (Kopf reagiert nicht)
            return
        if s is None or s["n"] < SCHATTEN_MIN:
            return
        ra, rk = s["r_act"] / s["n"], s["r_kand"] / s["n"]
        if rk <= BESSER_FAKTOR * ra:
            self.uebernehmen(s["version"], "Schatten: vorhergesagter Restfehler %.2f° statt %.2f° (%d echte Entscheidungen)" % (rk, ra, s["n"]))
        elif s["n"] >= SCHATTEN_MAX:
            _anhaengen(PROTOKOLL, {"t": int(self.uhr()), "art": "verworfen", "version": s["version"], "rest_kand": round(rk, 3), "rest_aktiv": round(ra, 3), "n": s["n"]})
            self.shadow = self.kand_live = None

    def uebernehmen(self, version, grund):
        alt = self._version()
        n = M.Netz.laden(os.path.join(M.MDIR, "v%03d.json" % version))
        self.k.regler.netz = n
        M.setze_aktiv(version)
        _anhaengen(PROTOKOLL, {"t": int(self.uhr()), "art": "uebernommen", "version": version, "vorher": alt, "grund": grund})
        self.shadow = self.kand_live = None

    # ---------------------------------------------------------------- 4. sanftes Erkunden
    def _erkunden(self, jetzt):
        k = self.k
        if k.regler.zustand != "zentriert" or k.regler.modus != "folgen" or k.regler.netz is None:
            self.t_zentriert = None
            return
        if self.t_zentriert is None:
            self.t_zentriert = jetzt
        tag = time.strftime("%Y%m%d", time.localtime(jetzt))
        ek = self.st["erkundet"]
        if jetzt - self.t_zentriert < 45 or jetzt - ek.get("t", 0) < 300 or ek.get("tag") == tag and ek.get("n", 0) >= 12:
            return
        if os.getloadavg()[0] > 14 or self.proc is not None:
            return
        pos = k.kopf.lies()
        dp, dt = random.choice([-4, -3, 3, 4]), random.choice([-3, 0, 3])
        k.kopf.setze(pos[0] + dp, pos[1] + dt)
        k.regler.t_letzte_bewegung = jetzt - 0.3              # das Zuruecksteuern ist selbst ein Beispiel
        ek.update(t=jetzt, tag=tag, n=(ek.get("n", 0) + 1) if ek.get("tag") == tag else 1)
        self._speichere()
        self.t_zentriert = None

    # ---------------------------------------------------------------- 5. Sprecher-Zielwahl
    def faktor(self):
        """Gewicht der Mundbewegung bei 'schau zu sprecher': meist das bisher beste, 10 % Erkunden"""
        if random.random() < 0.1:
            return float(random.choice(list(self.hits)))
        best = max(self.hits, key=lambda f: (self.hits[f][0] + 1) / (self.hits[f][1] + 2))
        return float(best)

    def sprecher_ergebnis(self, faktor, treffer):
        key = str(int(faktor))
        if key in self.hits:
            self.hits[key][1] += 1
            self.hits[key][0] += 1 if treffer else 0
            self._speichere()
