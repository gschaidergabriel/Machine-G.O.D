"""lage.py -- Tischlage (sitzen / stehen) des PIXY-Kopfes, selbst erkannt. Die Kamera steht auf einem hoehenverstellbaren Tisch (Flexispot, meist 2 Stellungen). Je Lage eigene Raumkarte (fund), eigene
Schirm-Blickpunkte und eigene Ruhestellung; gelernte Vorlieben (q) und das Motorik-Netz gelten fuer beide.
Erkennung: Szenen-Signatur bei ruhiger Kopfstellung = Zeilen-/Spaltenprofil eines 64x36-Graubilds (100 Zahlen, kein Bild), verglichen mit den gespeicherten Referenzen derselben Kopfzelle je Lage;
nur Bilder OHNE Gesicht im Bild (Personen verfaelschen das Profil). Hilfssignal: Andreas' Abstand/Nickwinkel. Wechsel: der Rest der Szene passt zur anderen Lage besser (>= 15 s) oder passt zu keiner und
das Bild ist vertikal gesprungen/dauerhaft anders (>= 90 s) -> auf die andere Lage schalten. Hysterese 120 s. Alles lokal, Zahlen."""
import collections
import json
import math
import os
import time

DATA = os.environ.get("PIXY_KOPF_DATA") or os.path.expanduser("~/.local/share/pixy-kopf")
LDIR = os.path.join(DATA, "blick", "lagen")
LAGEN = ("sitzen", "stehen")
RUHIG_S = 2.5
THR_GLEICH = 0.55          # Abstand (Einheiten der normierten Profile) unter dem es "dieselbe Szene" ist
MARGE = 0.4
MANUELL_S = 20 * 60.0        # (16.12.: 6 h -> 20 min, sonst verpasst er echte Tischwechsel) eine manuelle Korrektur (Andreas/Claude) gilt so lange als Label; nur sehr klare, lange Beweise heben sie auf
SPRUNG_ZEILEN = 3          # Verschiebung der Zeilenprofile in Zeilen (von 36), ab der das Bild als "vertikal gesprungen" gilt
HYSTERESE_S = 300.0


def _norm(v):
    m = sum(v) / len(v)
    var = sum((x - m) ** 2 for x in v) / len(v)
    sd = math.sqrt(var) + 3.0
    return [(x - m) / sd for x in v]


def abstand(a, b):
    """Profil-Abstand zweier Signaturen {'r':[36],'c':[64]}; normiert (Beleuchtung/Kontrast egal)"""
    ra, rb, ca, cb = _norm(a["r"]), _norm(b["r"]), _norm(a["c"]), _norm(b["c"])
    return (sum(abs(x - y) for x, y in zip(ra, rb)) / len(ra) + sum(abs(x - y) for x, y in zip(ca, cb)) / len(ca)) * 2.0


def zeilenversatz(a, b, maxs=10):
    """vertikaler Versatz (Zeilen) zwischen den Zeilenprofilen: Wert s, bei dem a[i] ~ b[i+s] am besten passt"""
    ra, rb = _norm(a["r"]), _norm(b["r"])
    best, bs = 1e9, 0
    n = len(ra)
    for s in range(-maxs, maxs + 1):
        d = [abs(ra[i] - rb[i + s]) for i in range(max(0, -s), min(n, n - s))]
        if len(d) >= 18:
            m = sum(d) / len(d)
            if m < best:
                best, bs = m, s
    return bs


def zellkey(pan, tilt):
    return "%d,%d" % (round(pan / 10.0) * 10, round(tilt / 10.0) * 10)


class Lagen:
    def __init__(self, ordner=None, uhr=time.time, start="stehen"):
        self.dir = ordner or LDIR
        self.uhr = uhr
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        self.pfad = os.path.join(self.dir, "lagen.json")
        try:
            self.d = json.load(open(self.pfad))
        except Exception:
            self.d = {"aktuell": start, "seit": uhr(), "lagen": {l: {"refs": {}, "andreas": {"abst": None, "nick": None, "n": 0}} for l in LAGEN}}
        for l in LAGEN:
            self.d["lagen"].setdefault(l, {"refs": {}, "andreas": {"abst": None, "nick": None, "n": 0}})
        self.pose, self.t_pose = None, 0.0
        self.ev = collections.deque(maxlen=800)       # (t, d_cur, d_other|None, sprung)
        self.t_sprung = -1e9
        self.t_wechsel = -1e9
        self.letzte_probe = {}                        # Zelle -> letzte Signatur (fuer Sprungerkennung)
        self.t_gespeichert = 0.0
        self.stat = {"proben": 0, "gleich": 0, "anders": 0}
        self.dlog = collections.deque(maxlen=400)
        self.match = collections.deque(maxlen=12)       # Treffer-Historie an Zellen MIT Referenz (True = passt zur aktuellen Lage)
        self.neu_szene = collections.deque(maxlen=80)   # Proben, die zu keiner Referenz passen: noch keiner Lage zugeordnet
        self.recent = collections.deque(maxlen=150)     # (t, key, sig) letzte Minuten, fuer die Beschriftung per Hand
        self.t_manuell = self.d.get("t_manuell", -1e12)

    @property
    def aktuell(self):
        return self.d["aktuell"]

    def andere(self, l=None):
        l = l or self.aktuell
        return LAGEN[1] if l == LAGEN[0] else LAGEN[0]

    def speichern(self, force=False):
        if force or self.uhr() - self.t_gespeichert > 60:
            tmp = self.pfad + ".tmp"
            json.dump(self.d, open(tmp, "w"))
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.pfad)
            self.t_gespeichert = self.uhr()

    def lage_ordner(self, l=None):
        p = os.path.join(self.dir, l or self.aktuell)
        os.makedirs(p, mode=0o700, exist_ok=True)
        return p

    # ------------------------------------------------------------ Andreas als Hilfssignal
    def andreas(self, abst, nick):
        if abst is None or nick is None:
            return
        a = self.d["lagen"][self.aktuell]["andreas"]
        a["abst"] = abst if a["abst"] is None else a["abst"] + 0.05 * (abst - a["abst"])
        a["nick"] = nick if a["nick"] is None else a["nick"] + 0.05 * (nick - a["nick"])
        a["n"] += 1

    def hinweis(self, abst, nick):
        """-> {lage: Abstand zum Andreas-Profil dieser Lage} (cm + Grad grob), nur wenn beide Lagen Daten haben"""
        out = {}
        for l in LAGEN:
            a = self.d["lagen"][l]["andreas"]
            if a["n"] >= 20 and abst is not None and nick is not None:
                out[l] = abs(abst - a["abst"]) / 20.0 + abs(nick - a["nick"]) / 15.0
        return out

    # ------------------------------------------------------------ Proben
    def bestaetigt(self):
        """Ist die aktuelle Lage durch die letzten Proben bestaetigt? Neue Referenzzellen entstehen nur dann (sonst wuerden sie unter falscher Beschriftung gelernt, sobald die Szene sich aendert)."""
        if not self.d["lagen"][self.aktuell]["refs"] or len(self.match) < 4:
            return True
        return sum(self.match) / len(self.match) >= 0.6

    def probe(self, t, pose, sig, n_gesichter):
        """-> None oder {'wechsel': (von, nach), 'grund': str}"""
        if sig is None:
            return None
        if self.pose is None or abs(pose[0] - self.pose[0]) > 1.0 or abs(pose[1] - self.pose[1]) > 1.0:
            self.pose, self.t_pose = pose, t
            return None
        if t - self.t_pose < RUHIG_S or n_gesichter > 0:
            return None
        key = zellkey(*pose)
        cur, oth = self.aktuell, self.andere()
        refs = self.d["lagen"][cur]["refs"]
        orefs = self.d["lagen"][oth]["refs"]
        self.stat["proben"] += 1
        prev = self.letzte_probe.get(key)
        if prev is not None and t - prev[0] < 30 and abs(zeilenversatz(prev[1], sig)) >= SPRUNG_ZEILEN:
            self.t_sprung = t
        self.letzte_probe[key] = (t, sig)
        self.recent.append((t, key, sig))
        ref = refs.get(key)
        oref = orefs.get(key)
        if ref is None:
            if self.bestaetigt():
                refs[key] = {"r": [float(x) for x in sig["r"]], "c": [float(x) for x in sig["c"]], "n": 1}
                self.speichern()
            else:
                self.neu_szene.append((t, key, sig))
            do = abstand(sig, oref) if oref else None
            if do is not None:
                self.ev.append((t, 9.9, do, t - self.t_sprung < 120, key))
                return self._entscheide(t)
            return None
        dc = abstand(sig, ref)
        do = abstand(sig, oref) if oref else None
        self.ev.append((t, dc, do, t - self.t_sprung < 120, key))
        self.dlog.append((round(t), key, round(dc, 2), None if do is None else round(do, 2)))
        gleich = dc < THR_GLEICH and (do is None or do > dc)
        self.match.append(bool(gleich))
        if gleich:
            self.stat["gleich"] += 1
            ref["n"] += 1
            a = 0.1 if ref["n"] > 5 else 0.3
            ref["r"] = [x + a * (y - x) for x, y in zip(ref["r"], sig["r"])]
            ref["c"] = [x + a * (y - x) for x, y in zip(ref["c"], sig["c"])]
        else:
            self.stat["anders"] += 1
            self.neu_szene.append((t, key, sig))
        self.speichern()
        return self._entscheide(t)

    def _entscheide(self, t):
        """Wechsel nur bei klarem, ANHALTENDEM Vorsprung: A) die andere Lage passt an >= 2 Zellen deutlich besser UND tatsaechlich gut (>= 12 Proben in 45 s, >= 90 %);
        B) die aktuelle passt gar nicht (dauerhaft in 150 s, >= 15 Proben, >= 3 Zellen) und das Bild ist vertikal gesprungen, und die andere Lage hat dort keine Referenz (vorlaeufiger Wechsel).
        Eine Beschriftung von Hand (6 h) verlangt statt dessen A) ueber 5 min mit >= 95 % Zustimmung."""
        if t - self.t_wechsel < HYSTERESE_S:
            return None
        manuell = t - self.t_manuell < MANUELL_S
        fenster, mind, anteil = (300.0, 30, 0.95) if manuell else (45.0, 12, 0.9)
        w = [e for e in self.ev if t - e[0] <= fenster and e[2] is not None]
        if len(w) >= mind and (len({e[4] for e in w}) >= 2 or len(w) >= 2 * mind):
            gut = [e for e in w if e[2] < THR_GLEICH and e[2] + MARGE < e[1]]
            if len(gut) / len(w) >= anteil:
                return self._wechsel(t, "andere Lage passt an %d Zellen klar besser (%d von %d Proben in %d s)" % (len({e[4] for e in w}), len(gut), len(w), int(fenster)))
        if not manuell:
            for fenster, mind, zellen in ((150.0, 15, 3), (400.0, 60, 1)):          # viele Zellen schnell ODER dieselbe Zelle sehr lange
                lang = [e for e in self.ev if t - e[0] <= fenster]
                if len(lang) >= mind and len({e[4] for e in lang}) >= zellen and lang[0][0] <= t - 0.9 * fenster and all(e[1] > 1.0 for e in lang) and any(e[3] for e in lang) and all(e[2] is None or e[2] > 1.0 for e in lang):
                    return self._wechsel(t, "Szene passt zu keiner Referenz (%d s, %d Zellen), Bild vertikal gesprungen: vorlaeufiger Wechsel" % (int(fenster), len({e[4] for e in lang})))
        return None

    def manuell(self, l, t=None):
        """Beschriftung von Hand (Andreas/Claude): gilt als Label. Die letzten Proben werden Referenz DIESER Lage, passende Referenzen der anderen Lage (= falsch beschriftet) werden geloescht."""
        t = self.uhr() if t is None else t
        self.d["aktuell"], self.d["seit"] = l, t
        self.t_manuell = self.d["t_manuell"] = t
        self.t_wechsel = t
        refs, orefs = self.d["lagen"][l]["refs"], self.d["lagen"][self.andere(l)]["refs"]
        geloescht = 0
        for (tt, key, sig) in list(self.recent):
            if t - tt > 180:
                continue
            refs[key] = {"r": [float(x) for x in sig["r"]], "c": [float(x) for x in sig["c"]], "n": 3}
            o = orefs.get(key)
            if o and abstand(sig, o) < 1.5 * THR_GLEICH:
                del orefs[key]
                geloescht += 1
        self.ev.clear()
        self.match.clear()
        self.neu_szene.clear()
        self.speichern(True)
        return geloescht

    def bereinigen(self):
        """Referenzen, die sich zwischen den Lagen gleichen (<= THR), sind unbrauchbar (gleiche Szene unter zwei Namen) -> in BEIDEN Lagen loeschen. -> Anzahl"""
        n = 0
        for key in list(self.d["lagen"][LAGEN[0]]["refs"]):
            a = self.d["lagen"][LAGEN[0]]["refs"][key]
            b = self.d["lagen"][LAGEN[1]]["refs"].get(key)
            if b and abstand(a, b) < THR_GLEICH:
                del self.d["lagen"][LAGEN[0]]["refs"][key]
                del self.d["lagen"][LAGEN[1]]["refs"][key]
                n += 1
        self.speichern(True)
        return n

    def _wechsel(self, t, grund):
        von, nach = self.aktuell, self.andere()
        self.d["aktuell"], self.d["seit"] = nach, t
        self.t_wechsel = t
        refs = self.d["lagen"][nach]["refs"]
        for (tt, key, sig) in list(self.neu_szene)[-40:]:                  # was zu keiner Referenz der alten Lage passte, gehoert der neuen
            if key not in refs and t - tt < 240:
                refs[key] = {"r": [float(x) for x in sig["r"]], "c": [float(x) for x in sig["c"]], "n": 2}
        self.neu_szene.clear()
        self.match.clear()
        self.ev.clear()
        self.speichern(True)
        return {"wechsel": (von, nach), "grund": grund}
