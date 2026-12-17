"""blicksim.py -- Simulator fuer den Blickwillen (kein Hardware-Zugriff). Welt: Gesichter erscheinen in Pan/Tilt-Zellen (mit Raten je Zelle), bleiben 20-60 s, sprechen zeitweise;
Stimmen hoert der Kopf immer, sehen kann er nur, was in seinem Sichtfeld (+-32 Grad Pan, +-18 Grad Tilt um die Kopfstellung) liegt."""
import math
import random

import blickwille as BW


class Welt:
    def __init__(self, raten, seed=0, owner_pid=1):
        self.r = random.Random(seed)
        self.raten = raten                # {(pan,tilt): Wahrscheinlichkeit je Sekunde, dass dort ein Gesicht erscheint}
        self.gesichter = []               # dict(pid, c, bis, sprech_bis, track, neu)
        self.n_track = 0
        self.owner = owner_pid
        self.owner_c = (0, 15)
        self.pos = (0.0, 15.0)

    def tick(self, t):
        for c, p in self.raten.items():
            if self.r.random() < p and not any(f["c"] == c for f in self.gesichter):
                self.n_track += 1
                pid = self.owner if c == self.owner_c else 100 + self.n_track % 5
                self.gesichter.append({"pid": pid, "c": c, "bis": t + self.r.uniform(20, 60), "sprech_bis": 0.0, "track": self.n_track, "neu": True, "gesehen": False})
        self.gesichter = [f for f in self.gesichter if f["bis"] > t]
        for f in self.gesichter:
            if t > f["sprech_bis"] and self.r.random() < 0.02:
                f["sprech_bis"] = t + self.r.uniform(3, 8)

    def sichtbar(self, t):
        out = []
        for f in self.gesichter:
            if abs(f["c"][0] - self.pos[0]) <= 32 and abs(f["c"][1] - self.pos[1]) <= 18:
                out.append({"track": f["track"], "person_id": f["pid"], "spricht": t < f["sprech_bis"], "neu": f["neu"] and not f["gesehen"], "pan_ort": float(f["c"][0]), "tilt_ort": float(f["c"][1])})
                f["gesehen"] = True
        return out

    def stimmen(self, t):
        return [f["pid"] for f in self.gesichter if t < f["sprech_bis"]]


def lauf(raten, dauer_s=3600.0, seed=0, bw=None, tick=0.5, t_start=1000.0):
    w = Welt(raten, seed)
    t = [t_start]
    bw = bw or BW.Blickwille(uhr=lambda: t[0], rng=random.Random(seed + 1), ordner="/tmp/blicksim-%d" % seed)
    bw.uhr = lambda: t[0]
    pos_ziel, t_an = w.pos, 0.0
    wechsel, ruhe_s, funde, kette = 0, 0.0, 0, []
    letzter = None
    while t[0] < t_start + dauer_s:
        w.tick(t[0])
        if t[0] >= t_an:
            w.pos = pos_ziel
        for pid in w.stimmen(t[0]):
            bw.sprecher(pid, t[0])
        fz = w.sichtbar(t[0]) if t[0] >= t_an else []
        a = bw.schritt(t[0], w.pos, fz, w.owner)
        if a:
            wechsel += 1
            z = a["ziel"]
            if a["absicht"] in ("LOOK_AT", "LISTEN_TO"):
                tgt = next((f for f in w.gesichter if f["track"] == z.get("track") or f["pid"] == z.get("person_id")), None)
                pos_ziel = (float(tgt["c"][0]), float(tgt["c"][1])) if tgt else w.pos
            elif a["absicht"] == "LOOK_DIR":
                pos_ziel = (z["pan"], z["tilt"])
            elif a["absicht"] == "SEARCH":
                pos_ziel = (w.pos[0] + w.r.choice([-30, 30]), w.pos[1])
            else:
                pos_ziel = (0.0, 8.0)
            t_an = t[0] + 1.2
            kette.append((t[0], a["absicht"], a["grund"], zelle_s(pos_ziel)))
            letzter = a
        if bw.aktuell and bw.aktuell["absicht"] == "RUHE":
            ruhe_s += tick
        t[0] += tick
    gef = sum(1 for x in bw.protokoll)    # nur Anzahl
    return {"t_ende": t[0], "wechsel_je_min": wechsel / (dauer_s / 60.0), "ruhe_anteil": ruhe_s / dauer_s, "kette": kette, "bw": bw, "welt": w}


def zelle_s(p):
    return BW.zelle(*p)
