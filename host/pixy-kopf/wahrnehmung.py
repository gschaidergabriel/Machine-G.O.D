#!/usr/bin/env python3
"""wahrnehmung.py -- was der PIXY-Kopf ueber das blosse Gesicht hinaus wahrnimmt, als Zahlen und Worte fuer Machine God (nie ein Bild):
- Koerpersprache des Menschen: Nicken / Kopfschuetteln aus der Posenfolge (Nick-/Gierwinkel je Bild) -- ein stummes Ja/Nein; lesbar erst ab ~5 Bildern/s
- Aufmerksamkeit: schaut mich an / schaut weg (seitlich, vertikal) aus Gier/Nick
- Ort im Raum: Richtung vom Kopf-Nullpunkt aus (Pan + Bildwinkel, rechts positiv) und Abstand -> "rechts von mir, nah"
- Anwesenheit: seit wann eine erkannte Person da ist, wann sie ging und wie lange sie da war (Ereignisse kommt/geht in kopf.db)
- Sehqualitaet: Bildrate des Gesichts-Helfers (so weiss der Kopf selbst, ob er Koerpersprache ueberhaupt lesen kann)
Alles reine Zahlen/Text im Arbeitsspeicher; Ereignisse (Zeit, Art, Person) in kopf.db (0600). Zeiten: t = Aufnahmezeit der Helfer-Nachricht."""
import collections
import math
import time

NICK_GRAD = 5.0             # Nicken: der Nickwinkel schwingt um mindestens 5 Grad ...
SCHUETTEL_GRAD = 10.0       # Schuetteln: der Gierwinkel um mindestens 10 Grad ...
FENSTER_S = 1.8             # ... innerhalb dieses Fensters ...
MIN_UMKEHR = 2              # ... mit mindestens 2 Richtungswechseln (eine einzelne Drehung ist keine Geste)
RAUSCHEN_GRAD = 1.0         # kleinere Aenderungen zaehlen nicht als Richtungswechsel
MIN_PROBEN = 5
MIN_RATE_HZ = 5.0           # darunter ist eine 1-2-Hz-Kopfbewegung nicht abtastbar (gemessen vorher: 2 Bilder/s)
GESTE_HALT_S = 3.0          # eine erkannte Geste gilt so lange als "gerade eben"
GESTE_PAUSE_S = 2.5         # dieselbe Spur meldet fruehestens danach die naechste Geste
ZU_MIR_GRAD = 15.0          # |Gier| und |Nick| darunter = schaut mich an
MITTE_GRAD = 12.0           # |Azimut| darunter = vor mir
NAH_CM, FERN_CM = 70, 150
ABWESEND_S = 90.0           # so lange kein Bild einer Person = sie ist gegangen
ABWESEND_MERKEN_S = 1800.0  # Abgaenge bleiben so lange im Stand sichtbar


def umkehrungen(werte, rauschen=RAUSCHEN_GRAD):
    """-> (Zahl der Richtungswechsel, Amplitude) einer Winkelfolge; Aenderungen unter `rauschen` Grad gelten als Stillstand"""
    if len(werte) < 3:
        return 0, 0.0
    richtung, n = 0, 0
    for a, b in zip(werte, werte[1:]):
        d = b - a
        if abs(d) < rauschen:
            continue
        r = 1 if d > 0 else -1
        if richtung and r != richtung:
            n += 1
        richtung = r
    return n, max(werte) - min(werte)


def geste_aus_pose(proben, jetzt, fenster=FENSTER_S):
    """proben = [(t, nick, gier)] -> 'nickt' | 'schuettelt den Kopf' | None; nur das Fenster der letzten `fenster` s zaehlt"""
    p = [x for x in proben if jetzt - x[0] <= fenster]
    if len(p) < MIN_PROBEN:
        return None
    nick = [x[1] for x in p if x[1] is not None]
    gier = [x[2] for x in p if x[2] is not None]
    un, an = umkehrungen(nick) if len(nick) >= 3 else (0, 0.0)
    ug, ag = umkehrungen(gier) if len(gier) >= 3 else (0, 0.0)
    if un >= MIN_UMKEHR and an >= NICK_GRAD and an >= 0.8 * ag:
        return "nickt"
    if ug >= MIN_UMKEHR and ag >= SCHUETTEL_GRAD and ag > an:
        return "schuettelt den Kopf"
    return None


def aufmerksamkeit(gier, nick):
    """-> 'zu mir' | 'weg seitlich' | 'weg vertikal' | None (ohne Pose)"""
    if gier is None:
        return None
    if abs(gier) > ZU_MIR_GRAD:
        return "weg seitlich"
    if nick is not None and abs(nick) > ZU_MIR_GRAD:
        return "weg vertikal"
    return "zu mir"


def ort(ex, pan, pan_rechts_plus, abstand_cm):
    """Bildwinkel ex (Grad, >0 = rechts im Bild) + Kopf-Pan -> Richtung vom Kopf-Nullpunkt aus (rechts positiv) in Grad und Worten"""
    az = ((pan if pan_rechts_plus else -pan) if pan is not None else 0.0) + ex
    richtung = "vor mir" if abs(az) <= MITTE_GRAD else ("rechts von mir" if az > 0 else "links von mir")
    ent = None if abstand_cm is None else ("nah" if abstand_cm < NAH_CM else ("fern" if abstand_cm > FERN_CM else "normal"))
    return {"azimut_grad": round(az), "richtung": richtung, "entfernung": ent}


def bildwinkel(box, w, h, fpx):
    """Gesichtsmitte -> Winkel gegen die Bildmitte (Grad, rechts positiv); 0 ohne Brennweite"""
    try:
        if not (w and fpx):
            return 0.0
        return math.degrees(math.atan2(box[0] + box[2] / 2.0 - w / 2.0, fpx))
    except Exception:
        return 0.0


class Anwesenheit:
    """wer ist seit wann da, wer ging wann (nur erkannte Personen); Ereignisse kommt/geht landen in kopf.db (Personen.log)"""
    def __init__(self, personen=None, uhr=time.time):
        self.p, self.uhr = personen, uhr
        self.da = {}                                   # pid -> {"seit": t, "zuletzt": t}
        self.weg = {}                                  # pid -> {"von": t, "bis": t}
        self.ereignisse = collections.deque(maxlen=40)  # (t, art, pid)

    def _log(self, t, art, pid, text):
        self.ereignisse.append((t, art, pid))
        if self.p is not None:
            try:
                self.p.log(art, pid, text)
            except Exception:
                pass

    def sehen(self, pid, t):
        if pid is None:
            return
        e = self.da.get(pid)
        if e is None:
            self.da[pid] = {"seit": t, "zuletzt": t}
            w = self.weg.pop(pid, None)
            self._log(t, "kommt", pid, "kommt" if w is None else "kommt wieder (war %d s weg)" % round(t - w["bis"]))
        else:
            e["zuletzt"] = t

    def takt(self, t):
        for pid, e in list(self.da.items()):
            if t - e["zuletzt"] > ABWESEND_S:
                self.da.pop(pid)
                self.weg[pid] = {"von": e["seit"], "bis": e["zuletzt"]}
                self._log(e["zuletzt"], "geht", pid, "geht (war %d s da)" % round(e["zuletzt"] - e["seit"]))
        for pid in [k for k, w in self.weg.items() if t - w["bis"] > ABWESEND_MERKEN_S]:
            self.weg.pop(pid)

    def seit_s(self, pid, t):
        e = self.da.get(pid)
        return None if e is None else round(t - e["seit"])

    def stand(self, t, anzeige=lambda pid: str(pid)):
        return {"anwesend": [{"person_id": pid, "person": anzeige(pid), "seit_s": round(t - e["seit"])} for pid, e in self.da.items()],
                "abwesend": [{"person_id": pid, "person": anzeige(pid), "vor_s": round(t - w["bis"]), "dauer_s": round(w["bis"] - w["von"])} for pid, w in self.weg.items()],
                "ereignisse": [{"vor_s": round(t - a), "art": art, "person": anzeige(pid)} for a, art, pid in list(self.ereignisse)[-6:]]}


class Wahrnehmung:
    """lebt im Kopf-Dienst: beobachte() je Helfer-Nachricht (unter d.lock), fuer_gesicht() und stand() fuer status und die Zeilen an Machine God"""
    def __init__(self, personen=None, uhr=time.time):
        self.uhr = uhr
        self.anw = Anwesenheit(personen, uhr)
        self.posen = {}                                   # track -> deque (t, nick, gier)
        self.gesten = {}                                  # track -> (t, geste)
        self.takte = collections.deque(maxlen=400)        # Ankunftszeiten der Helfer-Nachrichten
        self.n_gesten = collections.Counter()

    def rate_hz(self, jetzt=None, fenster=10.0):
        """Bilder/s aus den Nachrichten der letzten `fenster` s: (n-1)/Spanne, damit auch ein kurzer Schub richtig gemessen wird"""
        jetzt = self.uhr() if jetzt is None else jetzt
        ts = [t for t in self.takte if jetzt - t <= fenster]
        if len(ts) < 3 or ts[-1] - ts[0] < 0.5:
            return 0.0
        return round((len(ts) - 1) / (ts[-1] - ts[0]), 1)

    def lesbar(self, jetzt=None):
        return self.rate_hz(jetzt) >= MIN_RATE_HZ

    def beobachte(self, res, faces, t, jetzt=None):
        """res = Tracker.update(msg), faces = msg['faces'], t = Aufnahmezeit, jetzt = Ankunft"""
        jetzt = self.uhr() if jetzt is None else jetzt
        self.takte.append(jetzt)
        lebend = set()
        lesbar = self.lesbar(jetzt)
        for r, f in zip(res, faces):
            tid = r["track"]
            lebend.add(tid)
            if f.get("nick") is not None or f.get("gier") is not None:
                self.posen.setdefault(tid, collections.deque(maxlen=60)).append((t, f.get("nick"), f.get("gier")))
            if r.get("person_id") is not None:
                self.anw.sehen(r["person_id"], t)
            if lesbar:
                letzte = self.gesten.get(tid)
                if letzte is None or t - letzte[0] >= GESTE_PAUSE_S:
                    g = geste_aus_pose(self.posen.get(tid, ()), t)
                    if g:
                        self.gesten[tid] = (t, g)
                        self.n_gesten[g] += 1
        for tid in [k for k, q in self.posen.items() if k not in lebend and (not q or t - q[-1][0] > 10.0)]:
            self.posen.pop(tid, None)
            self.gesten.pop(tid, None)
        self.anw.takt(t)

    def geste(self, tid, t=None):
        t = self.uhr() if t is None else t
        g = self.gesten.get(tid)
        return g[1] if g and t - g[0] <= GESTE_HALT_S else None

    def fuer_gesicht(self, tid, person_id, f, glatt, pan, pan_rechts_plus, w, h, fpx, t=None):
        """Zusatzfelder eines Gesichts fuer status/zeilen: blick, geste, ort, seit_s"""
        t = self.uhr() if t is None else t
        g = glatt or {}
        gier, nick = g.get("gier", f.get("gier")), g.get("nick", f.get("nick"))
        return {"blick": aufmerksamkeit(gier, nick), "geste": self.geste(tid, t),
                "ort": ort(bildwinkel(f.get("box") or (0, 0, 0, 0), w, h, fpx), pan, pan_rechts_plus, g.get("abst", f.get("abst"))),
                "seit_s": self.anw.seit_s(person_id, t)}

    def stand(self, anzeige=lambda pid: str(pid), t=None):
        t = self.uhr() if t is None else t
        s = self.anw.stand(t, anzeige)
        s.update({"rate_hz": self.rate_hz(t), "koerpersprache_lesbar": self.lesbar(t), "gesten_gezaehlt": dict(self.n_gesten)})
        return s
