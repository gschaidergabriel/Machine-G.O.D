"""bewegung.py -- Bewegungsschicht des PIXY-Kopfes: aus Zielposen werden gleichmaessige, weich an- und auslaufende Fahrten
(1-Grad-Schritte der Firmware im 10-Hz-Takt) statt eines einzigen Sprungs je Befehl. Reine Logik, keine Hardware, Zeit von aussen (testbar).
Gemessen 2026-12-22 an der PIXY: absolute Pan/Tilt-Befehle im 1-Grad-Raster werden mit 10 Hz angenommen, keiner geht verloren (20 Grad in 1,8 s);
der Rueckgabewert der Firmware ist der zuletzt BEFOHLENE Wert, nicht die physische Lage. Darum fuehrt diese Schicht Buch ueber die befohlene Bahn
(verlauf) und schaetzt die physische Lage zu einer Bildzeit mit der Motorverzoegerung LAG_S (pose_bei)."""
import collections
import math

TEMPO = {"ruhig": (9.0, 30.0), "blick": (14.0, 45.0), "geste": (20.0, 120.0)}   # Tempo-Profil: (Hoechstgeschwindigkeit Grad/s, Beschleunigung Grad/s^2); geste = nicken/schuetteln
SCHRITT_MAX = 2.0                                       # Grad je Takt hoechstens, auch wenn ein Takt spaet kommt (gemessen: dt 0,2 s gab 5-Grad-Spruenge)
LAG_S = 0.25                                            # geschaetzte Verzoegerung Motor hinter dem Befehl
V_MIN = 1.5                                             # Grad/s: darunter kaeme im 1-Grad-Raster nichts mehr an


class Bewegung:
    def __init__(self, pan=0.0, tilt=0.0):
        self.ist = (float(round(pan)), float(round(tilt)))   # zuletzt befohlene (= gelesene) Lage im Raster
        self.x = [float(pan), float(tilt)]                     # feine Bahnposition
        self.soll = None                                       # Zielpose oder None (steht)
        self.tempo = "ruhig"
        self.v = 0.0                                           # Bahngeschwindigkeit entlang der Strecke
        self.t_letzt = None
        self.verlauf = collections.deque(maxlen=600)           # (t, pan, tilt) befohlen, aufsteigend
        self.schritte = self.fahrten = 0
        self.max_sprung = 0.0                                  # groesster Einzelschritt in Grad (Mass fuer Ruckeln; Ziel <= 2)
        self.plan = collections.deque()                        # Gesten-Plan: (pan, tilt, tempo, halt_s) absolute Zwischenposen, nacheinander
        self.halt_bis = None                                   # waehrend einer Geste: Pause nach einem Schritt bis zu dieser Zeit
        self.halt_aktuell = 0.0
        self.geste = None                                      # Name der laufenden Geste oder None
        self.gesten_zahl = 0

    # ---------------------------------------------------------------- Eingang
    def sync(self, pos):
        """gelesene Lage uebernehmen, wenn sie von der befohlenen abweicht (jemand anders hat bewegt, z. B. Kalibrierung/Firmware). -> True wenn uebernommen"""
        if abs(pos[0] - self.ist[0]) < 1.5 and abs(pos[1] - self.ist[1]) < 1.5:
            return False
        self.ist = (float(round(pos[0])), float(round(pos[1])))
        self.x = [float(pos[0]), float(pos[1])]
        self.v = 0.0
        return True

    def ziel(self, pan, tilt, tempo="ruhig", von_geste=False):
        if self.geste is not None and not von_geste:
            return                                             # waehrend einer Geste hat der Regler Pause (sie dauert < 3 s)
        z = (float(pan), float(tilt))
        if self.soll is None:
            if abs(z[0] - self.x[0]) < 0.5 and abs(z[1] - self.x[1]) < 0.5:
                return
            self.fahrten += 1
        elif abs(z[0] - self.soll[0]) < 0.5 and abs(z[1] - self.soll[1]) < 0.5:
            self.tempo = tempo if TEMPO[tempo][0] > TEMPO[self.tempo][0] else self.tempo
            return
        elif (z[0] - self.x[0]) * (self.soll[0] - self.x[0]) + (z[1] - self.x[1]) * (self.soll[1] - self.x[1]) < 0:
            self.v = 0.0                                   # Umkehr: neu anfahren statt mit voller Fahrt die Richtung zu wechseln
        self.soll, self.tempo = z, tempo

    def stopp(self):
        self.soll, self.v = None, 0.0
        self.plan.clear()
        self.geste, self.halt_bis = None, None

    def unterwegs(self):
        return self.soll is not None or bool(self.plan)

    # ---------------------------------------------------------------- Gesten
    def folge(self, schritte_abs, name="geste"):
        """eine Geste starten: absolute Zwischenposen [(pan, tilt, tempo, halt_s)] nacheinander anfahren; der letzte Schritt ist die Ausgangslage.
        Laeuft schon eine, wird sie ersetzt. -> True"""
        self.plan.clear()
        self.plan.extend((float(p), float(t), tempo if tempo in TEMPO else "geste", max(0.0, float(h))) for p, t, tempo, h in schritte_abs)
        self.geste, self.halt_bis, self.v = (name if self.plan else None), None, 0.0
        self.soll = None
        if self.plan:
            self.gesten_zahl += 1
        return bool(self.plan)

    def geste_laeuft(self):
        return self.geste is not None

    def _naechster_schritt(self, jetzt):
        if self.halt_bis is not None and jetzt < self.halt_bis:
            return False
        self.halt_bis = None
        if not self.plan:
            self.geste = None
            return False
        p, t, tempo, h = self.plan.popleft()
        self.halt_aktuell = h
        self.soll, self.tempo, self.v = (p, t), tempo, 0.0
        return True

    # ---------------------------------------------------------------- Takt
    def tick(self, jetzt):
        """-> (pan, tilt) ganzzahlig zum Senden oder None. Trapezprofil: anfahren mit a, hoechstens v_max, bremsen so, dass die Fahrt genau am Ziel endet."""
        dt = 0.1 if self.t_letzt is None else min(max(jetzt - self.t_letzt, 0.0), 0.3)
        self.t_letzt = jetzt
        if self.soll is None and self.geste is not None:
            if not self._naechster_schritt(jetzt):
                return None
        if self.soll is None:
            return None
        dx, dy = self.soll[0] - self.x[0], self.soll[1] - self.x[1]
        dist = math.hypot(dx, dy)
        v_max, a = TEMPO[self.tempo]
        if dist <= 1e-6 or dt <= 0:
            self.x, self.soll, self.v = list(self.soll), None, 0.0
            self._schritt_fertig(jetzt)
            return self._sende(jetzt)
        self.v = max(V_MIN, min(self.v + a * dt, v_max, math.sqrt(2.0 * a * dist) + V_MIN))
        s = min(self.v * dt, dist, SCHRITT_MAX)
        self.x[0] += dx / dist * s
        self.x[1] += dy / dist * s
        if s >= dist - 1e-6:
            self.x, self.soll, self.v = list(self.soll), None, 0.0
            self._schritt_fertig(jetzt)
        return self._sende(jetzt)

    def _schritt_fertig(self, jetzt):
        if self.geste is not None:
            self.halt_bis = jetzt + self.halt_aktuell
            if not self.plan and self.halt_aktuell <= 0:
                self.geste = None

    def _sende(self, jetzt):
        neu = (float(round(self.x[0])), float(round(self.x[1])))
        if neu == self.ist:
            return None
        self.max_sprung = max(self.max_sprung, abs(neu[0] - self.ist[0]), abs(neu[1] - self.ist[1]))
        self.ist = neu
        self.schritte += 1
        self.verlauf.append((jetzt, neu[0], neu[1]))
        return neu

    # ---------------------------------------------------------------- Auskunft
    def pose_bei(self, t):
        """befohlene Lage, die zur Zeit t physisch anlag (Befehl LAG_S frueher): fuer Bildfehler, die auf ein aelteres Bild gehoeren"""
        t -= LAG_S
        p = None
        for tv, pan, tilt in self.verlauf:
            if tv <= t:
                p = (pan, tilt)
            else:
                break
        if p is not None:
            return p
        return (self.verlauf[0][1], self.verlauf[0][2]) if self.verlauf else self.ist

    def stand(self):
        return {"unterwegs": self.soll is not None, "soll": self.soll, "ist": self.ist, "tempo": self.tempo, "v_grad_s": round(self.v, 1),
                "schritte": self.schritte, "fahrten": self.fahrten, "max_sprung_grad": self.max_sprung, "geste": self.geste, "plan": len(self.plan), "gesten": self.gesten_zahl}
