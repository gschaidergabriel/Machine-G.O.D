"""regler.py -- reine Regel-Logik des PIXY-Kopfes (keine Hardware, keine Uhr: Zeit kommt von aussen -> testbar).
Ziel: das erkannte Gesicht sanft in die Bildmitte bringen. Totzone, Schrittbegrenzung, Wartezeit nach jeder Bewegung (das Bild ist ~0,5 s alt),
Grenzen, Ruhestellung wenn niemand da ist, Suchlauf wenn jemand eben noch da war."""
import math

PAN_MIN, PAN_MAX = -140.0, 140.0         # Hardware +-150, 10 Grad Reserve
TILT_MIN, TILT_MAX = -55.0, 80.0         # unter -85 deckt die Firmware die Linse ab (Privatfalle) -> weit davor stoppen


def klemme(v, lo, hi):
    return max(lo, min(hi, v))


class Kal:
    """Vorzeichen: +1 = Kamera dreht sich in Richtung des Fehlers, wenn der Winkelfehler positiv ist (Gesicht rechts/unten im Bild -> Pan/Tilt-Befehl +)."""
    def __init__(self, pan_vz=1.0, tilt_vz=1.0, pan_skala=1.0, tilt_skala=1.0, bekannt=False):
        self.pan_vz, self.tilt_vz, self.pan_skala, self.tilt_skala, self.bekannt = pan_vz, tilt_vz, pan_skala, tilt_skala, bekannt

    def als_dict(self):
        return {"pan_vz": self.pan_vz, "tilt_vz": self.tilt_vz, "pan_skala": self.pan_skala, "tilt_skala": self.tilt_skala, "bekannt": self.bekannt}

    @classmethod
    def aus_dict(cls, d):
        try:
            return cls(float(d.get("pan_vz", 1.0)), float(d.get("tilt_vz", 1.0)), float(d.get("pan_skala", 1.0)), float(d.get("tilt_skala", 1.0)), bool(d.get("bekannt", False)))
        except Exception:
            return cls()


def winkelfehler(cx_px, cy_px, w, h, f_px):
    """Gesichtsmitte (Pixel) -> Winkel (Grad) gegen die Bildmitte. x>0 = Gesicht rechts im Bild, y>0 = unten."""
    ex = math.degrees(math.atan2(cx_px - w / 2.0, f_px))
    ey = math.degrees(math.atan2(cy_px - h / 2.0, f_px))
    return ex, ey


class Regler:
    TOTZONE_X, TOTZONE_Y = 3.5, 4.0        # Grad: innerhalb davon keine Bewegung
    GAIN = 0.55                            # Anteil des Fehlers, der je Schritt ausgeglichen wird
    SCHRITT_MAX = 9.0                      # Grad je Schritt
    WARTE_S = 1.1                          # nach einer Bewegung: Bilder, die davor aufgenommen wurden, ignorieren
    VERLOREN_S = 2.5                       # so lange gilt ein Gesicht als "noch da", ohne neues Bild
    SUCHE_NACH_S = 14.0                    # ab dann Suchlauf (wenn Gesicht vor kurzem da war; kurze Ausfaelle der Erkennung nicht mit Wandern beantworten)
    SUCHE_MAX_S = 90.0                     # danach Ruhestellung
    RUHE_NACH_S = 90.0
    RUHE = (0.0, 8.0)                      # Ruhestellung (Pan, Tilt): geradeaus, leicht nach oben
    SUCHE_PUNKTE = [(0, 8), (-35, 8), (35, 8), (-70, 8), (70, 8), (0, 22), (-35, 22), (35, 22), (0, -8), (-35, -8), (35, -8)]
    SUCHE_DWELL_S = 3.0
    GAIN_GLATT, SCHRITT_GLATT_MAX, WARTE_GLATT_S = 0.8, 30.0, 0.2   # glatt (bewegung.py faehrt weich zur Zielpose): volle Zielpose je frischem Bild, kaum Wartezeit (Bildzeit kompensiert der Aufrufer)

    def __init__(self, kal=None):
        self.kal = kal or Kal()
        self.suche_erlaubt = True          # Blickwille setzt False: dann sucht/ruht der Regler nicht von selbst (der Blickwille entscheidet)
        self.netz = None                   # Motorik-Netz (motorik.py); None = proportionaler Regler
        self.glatt = False                 # True (kopfd): Bewegungsschicht faehrt die Zielpose in 1-Grad-Schritten an; dann kein Netz, groessere Schritte, kaum Wartezeit
        self.letzter_fehler = None
        self.modus = "folgen"              # folgen | halten (Befehl schau) | aus
        self.halte_bis = 0.0
        self.ziel_pos = None
        self.t_letzte_bewegung = 0.0
        self.t_gesehen = 0.0               # letzte Zeit, zu der ein Ziel-Gesicht da war
        self.t_suche_start = None
        self.such_i = 0
        self.t_such_schritt = 0.0
        self.zustand = "ruhe"

    def folge_schritt(self, ex, ey, jetzt, pan, tilt):
        """Haken fuer die Motorik: aus dem Bildfehler (Grad) den Befehlsschritt (dPan, dTilt) in Grad. Hier: proportionaler Regler mit Totzone (Rueckfall/Standard bis das Netz besser ist)."""
        if self.netz is not None and not self.glatt:
            return self.netz.entscheide(ex, ey, jetzt)
        gain, smax = (self.GAIN_GLATT, self.SCHRITT_GLATT_MAX) if self.glatt else (self.GAIN, self.SCHRITT_MAX)
        dx = 0.0 if abs(ex) <= self.TOTZONE_X else klemme(gain * ex * self.kal.pan_vz / max(self.kal.pan_skala, 0.2), -smax, smax)
        dy = 0.0 if abs(ey) <= self.TOTZONE_Y else klemme(gain * ey * self.kal.tilt_vz / max(self.kal.tilt_skala, 0.2), -smax, smax)
        return dx, dy

    def warte(self):
        return self.WARTE_GLATT_S if self.glatt else (self.netz.warte if self.netz is not None else self.WARTE_S)

    def befehl_halten(self, pan, tilt, jetzt, sekunden=30.0):
        self.modus, self.ziel_pos, self.halte_bis = "halten", (klemme(pan, PAN_MIN, PAN_MAX), klemme(tilt, TILT_MIN, TILT_MAX)), jetzt + sekunden
        self.zustand = "halten"

    def befehl_folgen(self):
        self.modus, self.ziel_pos, self.halte_bis = "folgen", None, 0.0
        self.t_suche_start = None

    def schritt(self, jetzt, pos, ziel):
        """pos = (pan, tilt) in Grad (gelesen). ziel = None oder dict(ts=Aufnahmezeit, cx, cy, w, h, f). -> neuer (pan, tilt) oder None (nichts tun)."""
        pan, tilt = pos
        if not self.t_gesehen:
            self.t_gesehen = jetzt                        # beim Start so tun, als waere eben jemand dagewesen: dann sucht der Kopf einmal
        if self.modus == "aus":
            self.zustand = "aus"
            return None
        if self.modus == "halten":
            if jetzt >= self.halte_bis:
                self.befehl_folgen()
            else:
                tp, tt = self.ziel_pos
                if abs(tp - pan) >= 1.0 or abs(tt - tilt) >= 1.0:
                    self.t_letzte_bewegung = jetzt
                    return (tp, tt)
                return None
        if ziel is not None and ziel["ts"] > self.t_letzte_bewegung + self.warte() and jetzt - ziel["ts"] <= self.VERLOREN_S:
            self.t_gesehen, self.t_suche_start = jetzt, None
            ex, ey = winkelfehler(ziel["cx"], ziel["cy"], ziel["w"], ziel["h"], ziel["f"])
            if (self.netz is None or self.glatt) and abs(ex) <= self.TOTZONE_X and abs(ey) <= self.TOTZONE_Y:
                self.zustand = "zentriert"
                self.letzter_fehler = (ex, ey, jetzt)
                return None
            self.letzter_fehler = (ex, ey, jetzt)
            dx, dy = self.folge_schritt(ex, ey, jetzt, pan, tilt)
            npan, ntilt = klemme(pan + dx, PAN_MIN, PAN_MAX), klemme(tilt + dy, TILT_MIN, TILT_MAX)
            self.zustand = "folgt"
            if round(npan) == round(pan) and round(ntilt) == round(tilt):
                if abs(ex) <= self.TOTZONE_X and abs(ey) <= self.TOTZONE_Y:
                    self.zustand = "zentriert"
                return None
            self.t_letzte_bewegung = jetzt
            return (npan, ntilt)
        if ziel is not None and jetzt - ziel["ts"] <= self.VERLOREN_S:
            return None                                   # Bild noch vor der Bewegung aufgenommen: warten
        # kein (frisches) Gesicht
        if not self.suche_erlaubt:
            self.zustand = "verloren"
            return None
        weg = jetzt - self.t_gesehen if self.t_gesehen else 1e9
        if weg < self.SUCHE_NACH_S:
            self.zustand = "verloren"
            return None
        if self.t_gesehen and weg < self.SUCHE_MAX_S:
            if self.t_suche_start is None:
                self.t_suche_start, self.such_i, self.t_such_schritt = jetzt, 0, 0.0
                self.such_basis = (pan, tilt)
            self.zustand = "suche"
            if jetzt - self.t_such_schritt >= self.SUCHE_DWELL_S and jetzt > self.t_letzte_bewegung + self.WARTE_S:
                lokal = [(0, 0), (-12, 0), (12, 0), (0, 10), (0, -10), (-12, 10), (12, 10), (-25, 0), (25, 0)]
                if self.such_i < len(lokal):
                    bp, bt = getattr(self, "such_basis", (0.0, 8.0))
                    p = (klemme(bp + lokal[self.such_i][0], PAN_MIN, PAN_MAX), klemme(bt + lokal[self.such_i][1], TILT_MIN, TILT_MAX))
                else:
                    p = self.SUCHE_PUNKTE[(self.such_i - len(lokal)) % len(self.SUCHE_PUNKTE)]
                self.such_i += 1
                self.t_such_schritt = self.t_letzte_bewegung = jetzt
                return (float(p[0]), float(p[1]))
            return None
        # lange niemand: Ruhestellung
        self.zustand = "ruhe"
        if weg >= self.RUHE_NACH_S and (abs(pan - self.RUHE[0]) > 1.0 or abs(tilt - self.RUHE[1]) > 1.0) and jetzt > self.t_letzte_bewegung + 2.0:
            self.t_letzte_bewegung = jetzt
            return self.RUHE
        return None
