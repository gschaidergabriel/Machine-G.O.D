"""motorik.py -- Kopf-Motorik als kleines neuronales Netz (numpy, kein torch noetig). Machine God gibt nur ABSICHTEN (-> absicht.py); die Motorik setzt
"gewuenschte Blickaenderung in Grad" (Bildfehler des Ziel-Gesichts bzw. Soll-Versatz) in Pan/Tilt-Befehle um.
Wie ein Koerper gelernt:  (a) Motor-Babbling an der echten Hardware (kopfd 'babbeln') -> Vorwaertsmodell (Befehl -> Bildverschiebung, Verzoegerung, Anstiegszeit, Rauschen);
(b) Nachahmung des bisherigen Reglers als Startwert; (c) Feintuning mit Belohnung (schnell, ohne Ueberschwingen, geringer Restfehler) im aus (a) gefitteten Simulator (Evolutionsstrategie);
(d) Vergleich mit dem Regler an der Hardware -- das Netz wird nur Standard, wenn es besser ist; der Regler bleibt Rueckfall.
Inferenz: 7 -> 16 -> 16 -> 2 tanh, < 0,1 ms. Gewichte versioniert unter ~/.local/share/pixy-kopf/motorik/ (v001.json ..., aktiv.json zeigt auf die aktive Version, leer = Regler)."""
import glob
import json
import math
import os
import random
import sys
import time

import numpy as np

DATA = os.environ.get("PIXY_KOPF_DATA") or os.path.expanduser("~/.local/share/pixy-kopf")
MDIR = os.path.join(DATA, "motorik")
SCHRITT_MAX = 9.0
GAIN_PID, TOTZONE = 0.55, (3.5, 4.0)
WARTE_S = 1.1


class Netz:
    N_IN, N_H, N_OUT = 7, 16, 2
    warte = 0.8              # Netz wertet Bilder schon 0,8 s nach dem Befehl aus (Motor ist nach ~0,75 s fertig, gemessen); der Regler wartet 1,1 s

    def __init__(self, w=None, seed=0):
        r = np.random.RandomState(seed)
        if w is None:
            w = [r.randn(self.N_IN, self.N_H) * 0.4, np.zeros(self.N_H), r.randn(self.N_H, self.N_H) * 0.3, np.zeros(self.N_H), r.randn(self.N_H, self.N_OUT) * 0.1, np.zeros(self.N_OUT)]
        self.w = [np.asarray(x, np.float64) for x in w]
        self.reset()

    def reset(self):
        self.prev = (0.0, 0.0)
        self.t_cmd = -1e9
        self.e_prev = None
        self.t_prev = -1e9

    # ---- Netz
    def vor(self, x):
        h1 = np.tanh(x @ self.w[0] + self.w[1])
        h2 = np.tanh(h1 @ self.w[2] + self.w[3])
        return np.tanh(h2 @ self.w[4] + self.w[5]) * SCHRITT_MAX

    def flat(self):
        return np.concatenate([a.ravel() for a in self.w])

    def setze_flat(self, v):
        i = 0
        out = []
        for a in self.w:
            n = a.size
            out.append(np.asarray(v[i:i + n]).reshape(a.shape))
            i += n
        self.w = out

    def kopie(self):
        n = Netz([a.copy() for a in self.w])
        return n

    # ---- Merkmale/Entscheidung (Zustand: letzte Entscheidung)
    def merkmale(self, ex, ey, jetzt):
        dex = dey = 0.0
        if self.e_prev is not None and jetzt - self.t_prev < 4.0:
            dex, dey = ex - self.e_prev[0], ey - self.e_prev[1]
        return np.array([ex / 15.0, ey / 15.0, self.prev[0] / SCHRITT_MAX, self.prev[1] / SCHRITT_MAX, min(max(jetzt - self.t_cmd, 0.0), 4.0) / 4.0, dex / 10.0, dey / 10.0])

    def entscheide(self, ex, ey, jetzt, tot=True):
        """-> (dPan, dTilt) in Grad (ganzzahlig, UVC-Raster); (0,0) = nichts tun"""
        x = self.merkmale(ex, ey, jetzt)
        o = self.vor(x)
        d = (int(round(o[0])), int(round(o[1])))
        if abs(o[0]) < 0.6:
            d = (0, d[1])
        if abs(o[1]) < 0.6:
            d = (d[0], 0)
        self.e_prev, self.t_prev = (ex, ey), jetzt
        if d != (0, 0):
            self.prev, self.t_cmd = (float(d[0]), float(d[1])), jetzt
        return d

    def speichern(self, pfad, meta=None):
        os.makedirs(os.path.dirname(pfad), mode=0o700, exist_ok=True)
        with open(pfad, "w") as fh:
            json.dump({"w": [a.tolist() for a in self.w], "meta": meta or {}, "arch": [self.N_IN, self.N_H, self.N_H, self.N_OUT]}, fh)
        os.chmod(pfad, 0o600)

    @classmethod
    def laden(cls, pfad):
        d = json.load(open(pfad))
        n = cls(d["w"])
        n.meta = d.get("meta", {})
        return n


def naechste_version():
    v = [int(os.path.basename(p)[1:4]) for p in glob.glob(os.path.join(MDIR, "v[0-9][0-9][0-9].json"))]
    return (max(v) + 1) if v else 1


def aktives_netz():
    try:
        a = json.load(open(os.path.join(MDIR, "aktiv.json")))
        if a.get("version"):
            return Netz.laden(os.path.join(MDIR, "v%03d.json" % a["version"]))
    except Exception:
        pass
    return None


def setze_aktiv(version):
    os.makedirs(MDIR, mode=0o700, exist_ok=True)
    p = os.path.join(MDIR, "aktiv.json")
    with open(p, "w") as fh:
        json.dump({"version": version, "seit": time.time()}, fh)
    os.chmod(p, 0o600)


# ------------------------------------------------------------------ Vorwaertsmodell aus dem Babbling
def fit_plant(daten):
    """daten: Liste {dp, dt, pre:[(t,ex,ey)], post:[(t,ex,ey)]} (t relativ zum Befehl). -> dict(S_pan, S_tilt, L, tau, sigma, kopplung)"""
    X, Yx, Yy = [], [], []
    kurven = []
    sig = []
    for d in daten:
        pre = [(t, ex, ey) for t, ex, ey in d["serie"] if t < -0.2]
        spaet = [(t, ex, ey) for t, ex, ey in d["serie"] if 1.5 <= t <= 3.4]
        if len(pre) < 1 or len(spaet) < 1:
            continue
        e0 = np.array([np.median([p[1] for p in pre]), np.median([p[2] for p in pre])])
        e1 = np.array([np.median([p[1] for p in spaet]), np.median([p[2] for p in spaet])])
        X.append((d["dp"], d["dt"]))
        Yx.append(e1[0] - e0[0])
        Yy.append(e1[1] - e0[1])
        sig += [p[1] - e0[0] for p in pre] + [p[2] - e0[1] for p in pre]
        kurven.append((d, e0, e1))
    X = np.array(X)
    if len(X) < 6:
        raise ValueError("zu wenig brauchbare Babbel-Schritte (%d)" % len(X))
    A = np.c_[X, np.ones(len(X))]
    cx = np.linalg.lstsq(A, np.array(Yx), rcond=None)[0]
    cy = np.linalg.lstsq(A, np.array(Yy), rcond=None)[0]
    res = float(np.sqrt(np.mean((A @ cx - np.array(Yx)) ** 2) + np.mean((A @ cy - np.array(Yy)) ** 2)) / 2)
    # Zeitverhalten: normierte Antwort r(t) = (e(t)-e0) / (e1-e0) ueber alle Schritte mit klarem Hub
    grid = np.arange(-0.5, 3.4, 0.25)
    acc = [[] for _ in grid]
    for d, e0, e1 in kurven:
        for ax in (0, 1):
            hub = e1[ax] - e0[ax]
            if abs(hub) < 4.0:
                continue
            for t, ex, ey in d["serie"]:
                if -0.5 <= t < 3.4:
                    acc[int((t + 0.5) // 0.25)].append(((ex if ax == 0 else ey) - e0[ax]) / hub)
    r = np.array([np.median(a) if a else np.nan for a in acc])
    L = tau = None
    for g, v in zip(grid, r):
        if L is None and v is not None and v == v and v > 0.15:
            L = max(0.0, float(g))
        if tau is None and v == v and v >= 0.63:
            tau = float(g)
    L = 0.5 if L is None else L
    tau = max(0.2, (tau if tau is not None else 1.5) - L)
    return {"S_pan": float(cx[0]), "S_tilt": float(cy[1]), "kopplung_pan_auf_tilt": float(cy[0]), "kopplung_tilt_auf_pan": float(cx[1]), "versatz": [float(cx[2]), float(cy[2])],
            "L": L, "tau": tau, "sigma": float(np.std(sig)) if sig else 0.8, "rest_rmse_grad": res, "n": len(X), "antwortkurve": [[float(g), None if v != v else float(round(v, 3))] for g, v in zip(grid, r)]}


# ------------------------------------------------------------------ Simulator
class Sim:
    """Gesicht im Bild (e = Winkel zur Bildmitte in Grad, 2 Achsen). Befehl c (Grad) -> nach L Sekunden verschiebt sich e um S*c, erste Ordnung (tau). Bilder alle Tf s (+-Jitter,
    Ausfall p), mit Messrauschen sigma und Beobachtungsverzoegerung Lobs. Person bewegt sich (Zufallsgang / Sprung). Regel wie in Regler: nach einem Befehl WARTE_S keine Bilder auswerten."""
    def __init__(self, P, seed=0):
        self.P = P
        self.r = random.Random(seed)

    def episode(self, ctrl, e0, dauer=14.0, bewegung="still", dt=0.1):
        P, r = self.P, self.r
        S = np.array([P["S_pan"], P["S_tilt"]])
        e = np.array(e0, float)
        pend = []                       # (zeit_wirksam, c_vector)
        wirk = np.zeros(2)              # noch nicht angewandter Rest je laufendem Befehl: (rest, t_start, c)
        laufend = []
        v = np.zeros(2)
        t, t_bild, t_cmd = 0.0, 0.0, -9.0
        hist = []
        ctrl.reset()
        beob = None
        queue = []                      # (ankunft, e_gemessen)
        peak_over = 0.0
        sign0 = np.sign(e0)
        locked_t = None
        ncmd = 0
        self.ncmd = 0
        while t < dauer:
            # Person
            if bewegung == "langsam":
                v = 0.9 * v + np.array([r.gauss(0, 0.08), r.gauss(0, 0.06)])
            elif bewegung == "sprung" and r.random() < 0.01:
                e = e + np.array([r.uniform(-14, 14), r.uniform(-9, 9)])
            elif bewegung == "schnell":
                v = 0.9 * v + np.array([r.gauss(0, 0.25), r.gauss(0, 0.2)])
            e = e + v * dt
            # Antwort der Kamera auf laufende Befehle
            for lf in laufend:
                if t >= lf[1]:
                    d = lf[0] * (1 - math.exp(-dt / P["tau"]))
                    e = e + S * 0 + d
                    lf[0] = lf[0] - d
            laufend = [lf for lf in laufend if np.abs(lf[0]).max() > 0.02]
            # Bild
            if t >= t_bild:
                t_bild = t + 0.6 + r.uniform(-0.25, 0.4)
                if r.random() > 0.15:
                    queue.append((t + P.get("Lobs", 0.35), t, e + np.array([r.gauss(0, P["sigma"]), r.gauss(0, P["sigma"])])))
            while queue and queue[0][0] <= t:
                _, t_cap, m = queue.pop(0)
                if t_cap - t_cmd >= getattr(ctrl, "warte", WARTE_S):          # wie im echten Regler: zaehlt die AUFNAHMEZEIT des Bildes, nicht die Ankunft
                    c = ctrl.entscheide(m[0], m[1], t)
                    if c != (0, 0):
                        ncmd += 1
                        t_cmd = t
                        cv = np.array(c, float)
                        laufend.append([np.array([P["S_pan"] * cv[0] + P.get("kopplung_tilt_auf_pan", 0) * cv[1], P["S_tilt"] * cv[1] + P.get("kopplung_pan_auf_tilt", 0) * cv[0]]), t + P["L"]])
            hist.append((t, e.copy()))
            t += dt
        self.ncmd = ncmd
        return hist


def metriken(hist, e0, lock=5.0):
    e0 = np.array(e0, float)
    n = np.array([max(abs(e[0]), abs(e[1])) for _, e in hist])
    ts = np.array([t for t, _ in hist])
    lock_t = None
    for i in range(len(n)):
        if n[i] <= lock and (n[i:i + 15] <= lock + 1.5).all():
            lock_t = ts[i]
            break
    dom = int(np.argmax(np.abs(e0)))
    sgn = np.sign(e0[dom]) or 1.0
    over = 0.0
    if lock_t is not None:
        for t, e in hist:
            if t >= lock_t * 0.0:
                over = max(over, -sgn * e[dom])
    rest = float(np.mean(n[ts >= (lock_t if lock_t is not None else ts[-1] / 2)])) if len(n) else 99.0
    return {"lock_s": None if lock_t is None else float(lock_t), "ueberschwingen_grad": float(max(0.0, over)), "restfehler_grad": rest, "erfolg": lock_t is not None, "mittel_fehler_gesamt": float(np.mean(n))}


class PID:
    """der bisherige Regler, im Simulator (gleiche Formel wie Regler.folge_schritt) -- Vorzeichen/Skala aus dem Fit"""
    def __init__(self, P):
        self.P = P
        self.reset()

    def reset(self):
        pass

    def entscheide(self, ex, ey, t):
        dx = 0.0 if abs(ex) <= TOTZONE[0] else max(-SCHRITT_MAX, min(SCHRITT_MAX, GAIN_PID * ex / self.P["S_pan"] * -1.0))
        dy = 0.0 if abs(ey) <= TOTZONE[1] else max(-SCHRITT_MAX, min(SCHRITT_MAX, GAIN_PID * ey / self.P["S_tilt"] * -1.0))
        return (int(round(dx)), int(round(dy)))


class InversLehrer:
    """Inverses Modell aus dem Babbling: gewuenschte Blickaenderung -> Befehl = -Fehler / S (S = gemessene Verstaerkung), kleine Totzone (Rauschen + 1-Grad-Raster)."""
    def __init__(self, P, g=0.9, tot=1.5):
        self.P, self.g, self.tot = P, g, tot

    def reset(self):
        pass

    def entscheide(self, ex, ey, t):
        dx = 0.0 if abs(ex) <= self.tot else max(-SCHRITT_MAX, min(SCHRITT_MAX, -self.g * ex / self.P["S_pan"]))
        dy = 0.0 if abs(ey) <= self.tot else max(-SCHRITT_MAX, min(SCHRITT_MAX, -self.g * ey / self.P["S_tilt"]))
        return (int(round(dx)), int(round(dy)))


def zufallsstarts(n, seed):
    r = random.Random(seed)
    out = []
    for _ in range(n):
        out.append((r.choice([-1, 1]) * r.uniform(7, 15), r.choice([-1, 1]) * r.uniform(0, 10) * r.choice([0, 1])))
    return out


def bewerte(ctrl_fn, P, bewegung, n=24, seed=100):
    sim = Sim(P, seed)
    res = []
    for e0 in zufallsstarts(n, seed + 1):
        h = sim.episode(ctrl_fn(), e0, bewegung=bewegung)
        res.append(metriken(h, e0))
    ok = [m for m in res if m["erfolg"]]
    return {"n": n, "erfolg": len(ok) / n, "lock_s_median": float(np.median([m["lock_s"] for m in ok])) if ok else None, "ueberschwingen_mittel": float(np.mean([m["ueberschwingen_grad"] for m in res])),
            "restfehler_mittel": float(np.mean([m["restfehler_grad"] for m in res])), "fehler_gesamt_mittel": float(np.mean([m["mittel_fehler_gesamt"] for m in res]))}


def belohnung(m):
    lock = m["lock_s"] if m["lock_s"] is not None else 14.0
    return -(1.0 * lock + 1.6 * m["ueberschwingen_grad"] + 2.5 * m["restfehler_grad"] + 0.3 * m["mittel_fehler_gesamt"] + 0.12 * m.get("befehle", 0) + (6.0 if not m["erfolg"] else 0.0))


# ------------------------------------------------------------------ Training
def imitieren(P, netz, epochen=300, seed=1):
    """(b) Nachahmung des Reglers: Zustaende aus Simulator-Laeufen unter dem Regler (plus Rauschen) -> Netz lernt dessen Befehl."""
    rng = np.random.RandomState(seed)
    X, Y = [], []
    pid = InversLehrer(P)          # Startwert = inverses Vorwaertsmodell (ersetzt die Nachahmung des alten Reglers, die dessen Totzone 3,5 Grad mitgelernt hat)
    for _ in range(6000):
        ex, ey = rng.uniform(-25, 25), rng.uniform(-16, 16)
        pe = rng.choice([0.0, 1.0], p=[0.5, 0.5]) * rng.uniform(-9, 9, 2)
        x = np.array([ex / 15, ey / 15, pe[0] / SCHRITT_MAX, pe[1] / SCHRITT_MAX, rng.uniform(1.1, 4) / 4, rng.normal(0, 0.1), rng.normal(0, 0.1)])
        a = pid.entscheide(ex, ey, 0)
        X.append(x)
        Y.append(np.array(a, float) / SCHRITT_MAX)
    X, Y = np.array(X), np.array(Y)
    adam_fit(netz, X, Y, epochen)
    return netz


def adam_fit(netz, X, Y, epochen, lr=0.01, batch=256, seed=0):
    rng = np.random.RandomState(seed)
    m = [np.zeros_like(a) for a in netz.w]
    v = [np.zeros_like(a) for a in netz.w]
    t = 0
    for ep in range(epochen):
        idx = rng.permutation(len(X))
        for s in range(0, len(X), batch):
            b = idx[s:s + batch]
            x, y = X[b], Y[b]
            h1 = np.tanh(x @ netz.w[0] + netz.w[1])
            h2 = np.tanh(h1 @ netz.w[2] + netz.w[3])
            o = np.tanh(h2 @ netz.w[4] + netz.w[5])
            do = 2 * (o - y) / len(b) * (1 - o ** 2)
            g4 = h2.T @ do
            g5 = do.sum(0)
            dh2 = (do @ netz.w[4].T) * (1 - h2 ** 2)
            g2 = h1.T @ dh2
            g3 = dh2.sum(0)
            dh1 = (dh2 @ netz.w[2].T) * (1 - h1 ** 2)
            g0 = x.T @ dh1
            g1 = dh1.sum(0)
            gr = [g0, g1, g2, g3, g4, g5]
            t += 1
            for i in range(6):
                m[i] = 0.9 * m[i] + 0.1 * gr[i]
                v[i] = 0.999 * v[i] + 0.001 * gr[i] ** 2
                netz.w[i] = netz.w[i] - lr * (m[i] / (1 - 0.9 ** t)) / (np.sqrt(v[i] / (1 - 0.999 ** t)) + 1e-8)


def validiere(P, netz, seed=999, n=12):
    """feste Pruefaufgaben (still/langsam/sprung/schnell): mittlere Belohnung -- Auswahlkriterium (nicht im Training benutzt)"""
    sim = Sim(P, seed)
    tot = 0.0
    for i, e0 in enumerate(zufallsstarts(n, seed + 1)):
        m = metriken(sim.episode(netz.kopie(), e0, bewegung=("still", "langsam", "sprung", "schnell")[i % 4]), e0)
        m["befehle"] = sim.ncmd
        tot += belohnung(m)
    return tot / n


def es_feintuning(P, netz, generationen=40, pop=16, sigma=0.02, seed=3, protokoll=None, zeitlimit_s=240):
    """(c) Evolutionsstrategie (antithetisch) auf der Simulator-Belohnung: gemischte Aufgaben (still / langsam / Sprung)."""
    rng = np.random.RandomState(seed)
    theta = netz.flat().copy()
    t0 = time.time()

    def fitness(th, s):
        n = Netz()
        n.setze_flat(th)
        tot = 0.0
        sim = Sim(P, s)
        starts = zufallsstarts(6, s)
        for i, e0 in enumerate(starts):
            bew = ("still", "langsam", "sprung")[i % 3]
            m = metriken(sim.episode(n, e0, bewegung=bew), e0)
            m["befehle"] = sim.ncmd
            tot += belohnung(m)
        return tot / len(starts)
    best = (validiere(P, netz), theta.copy())
    if protokoll is not None:
        protokoll.append({"gen": -1, "validierung": round(float(best[0]), 3)})
    for g in range(generationen):
        eps = rng.randn(pop, theta.size)
        seeds = rng.randint(0, 10 ** 6)
        f_plus = np.array([fitness(theta + sigma * e, seeds) for e in eps])
        f_minus = np.array([fitness(theta - sigma * e, seeds) for e in eps])
        fit = np.concatenate([f_plus, f_minus])
        rank = (np.argsort(np.argsort(fit)) / (len(fit) - 1)) - 0.5
        grad = ((rank[:pop] - rank[pop:])[:, None] * eps).sum(0) / (pop * sigma)
        theta = theta + 0.01 * grad
        nn = Netz()
        nn.setze_flat(theta)
        f_now = validiere(P, nn)
        if f_now > best[0]:
            best = (f_now, theta.copy())
        if protokoll is not None:
            protokoll.append({"gen": g, "validierung": round(float(f_now), 3)})
        if time.time() - t0 > zeitlimit_s:
            break
    netz.setze_flat(best[1])
    return netz


# ------------------------------------------------------------------ Selbstlernen im Betrieb
def beispiele_lesen(pfad=None, max_n=4000):
    pfad = pfad or os.path.join(MDIR, "beispiele.jsonl")
    out = []
    try:
        for z in open(pfad):
            try:
                out.append(json.loads(z))
            except ValueError:
                pass
    except OSError:
        pass
    return out[-max_n:]


def fit_mit_beispielen(P0, beispiele):
    """Verstaerkungen S aus den Betriebsdaten nachziehen: Delta-Bildfehler = S * Befehl. Ausreisser (Person hat sich bewegt) werden verworfen (> 6 Grad neben dem bisherigen Modell).
    Rueckgabe (P_neu, n_benutzt). Die Betriebsdaten ziehen S nur mit Gewicht n/(n+30) vom alten Wert weg (Babbling bleibt der Anker)."""
    P = dict(P0)
    for ax, key, ci, ei in (("pan", "S_pan", 0, 0), ("tilt", "S_tilt", 1, 1)):
        xs, ys = [], []
        for b in beispiele:
            if not b.get("ok") or b.get("nach") is None:
                continue
            c = b["cmd"][ci]
            if abs(c) < 3:
                continue
            d = b["nach"][ei] - b["vor"][ei]
            if abs(d - P0[key] * c) > 6.0:
                continue
            xs.append(c)
            ys.append(d)
        n = len(xs)
        if n >= 30:
            x, y = np.array(xs, float), np.array(ys, float)
            s = float((x * y).sum() / (x * x).sum())
            w = n / (n + 30.0)
            P[key] = float(min(1.2 * P0[key], max(0.8 * P0[key], (1 - w) * P0[key] + w * s)))        # Anker: hoechstens +-20 % pro Nachtraining
        P["n_" + ax] = n
    return P, max(P.get("n_pan", 0), P.get("n_tilt", 0))


def vorhersage_rest(P, netz, zustaende):
    """mittlerer vorhergesagter Restfehler (max-Achse, Grad) nach EINEM Netz-Befehl an echten Betriebs-Zustaenden (e_vor), mit dem gefitteten Modell"""
    r = []
    for e in zustaende:
        n = netz.kopie()
        c = n.entscheide(e[0], e[1], 100.0)
        r.append(max(abs(e[0] + P["S_pan"] * c[0]), abs(e[1] + P["S_tilt"] * c[1])))
    return float(np.mean(r)) if r else None


def nachtrainieren(P0, beispiele, aktiv, seed=11):
    """-> (kandidat Netz, P_neu, bericht). Kandidat = Imitation des inversen Modells mit nachgezogenem S; Auswahl-Vorpruefung gegen das aktive Netz im Simulator (fest) und an echten Zustaenden."""
    P, n_ben = fit_mit_beispielen(P0, beispiele)
    P["Lobs"] = P0.get("Lobs", 0.35)
    kand = Netz(seed=seed)
    imitieren(P, kand)
    zustaende = [b["vor"] for b in beispiele if b.get("ok")][-300:]
    bericht = {"n_beispiele": len(beispiele), "n_fuer_S": n_ben, "S_alt": [P0["S_pan"], P0["S_tilt"]], "S_neu": [P["S_pan"], P["S_tilt"]]}
    if aktiv is not None:
        for nm, PP in (("", P), ("_p0", P0)):                         # Pruefung unter dem neuen UND dem vertrauenswuerdigen alten Modell (sonst beurteilt sich der Kandidat selbst)
            PP = dict(PP, Lobs=P.get("Lobs", 0.35))
            bericht["sim_aktiv" + nm] = validiere(PP, aktiv)
            bericht["sim_kandidat" + nm] = validiere(PP, kand)
            bericht["rest_aktiv" + nm] = vorhersage_rest(PP, aktiv, zustaende)
            bericht["rest_kandidat" + nm] = vorhersage_rest(PP, kand, zustaende)
    return kand, P, bericht


def main(a):
    """python3 motorik.py fit <babbel.json> | train <babbel.json> [--gen N] | sim <babbel.json> [<vNNN>]"""
    if len(a) < 2 and not (a and a[0] == "nachtrain"):
        print(main.__doc__)
        return 2
    if a[0] == "nachtrain":
        os.nice(5)
        aktiv = aktives_netz()
        meta = getattr(aktiv, "meta", {}) if aktiv is not None else {}
        P0 = meta.get("plant")
        if aktiv is None or not P0:
            print("kein aktives Netz mit Plant-Meta")
            return 3
        P0["Lobs"] = 0.35
        bsp = beispiele_lesen()
        kand, P, bericht = nachtrainieren(P0, bsp, aktiv)
        ok = False
        if bericht.get("sim_aktiv") is not None:
            def nicht_schlechter(sfx):
                return (bericht["sim_kandidat" + sfx] >= bericht["sim_aktiv" + sfx] - 0.05 * abs(bericht["sim_aktiv" + sfx])
                        and (bericht["rest_kandidat" + sfx] is None or bericht["rest_aktiv" + sfx] is None or bericht["rest_kandidat" + sfx] <= bericht["rest_aktiv" + sfx] * 1.02))
            ok = nicht_schlechter("") and nicht_schlechter("_p0")
        ver = naechste_version()
        kand.speichern(os.path.join(MDIR, "v%03d.json" % ver), {"plant": {k: v for k, v in P.items() if k != "antwortkurve"}, "eltern": aktiv.meta.get("version") if hasattr(aktiv, "meta") else None, "bericht": bericht, "erzeugt": time.strftime("%Y-%m-%d %H:%M:%S")})
        out = {"version": ver, "vorpruefung_ok": bool(ok), "P": {k: v for k, v in P.items() if k != "antwortkurve"}, "P0": {k: v for k, v in P0.items() if k != "antwortkurve"}, "bericht": bericht}
        with open(os.path.join(MDIR, "kandidat.json"), "w") as fh:
            json.dump(out, fh)
        os.chmod(os.path.join(MDIR, "kandidat.json"), 0o600)
        print(json.dumps(bericht))
        return 0
    cmd, pfad = a[0], a[1]
    daten = json.load(open(pfad))
    P = fit_plant(daten["schritte"])
    P["Lobs"] = daten.get("Lobs", 0.35)
    if cmd == "fit":
        print(json.dumps({k: v for k, v in P.items() if k != "antwortkurve"}, indent=1))
        return 0
    if cmd == "train":
        os.nice(10)
        gen = int(a[a.index("--gen") + 1]) if "--gen" in a else 40
        n = Netz(seed=7)
        imitieren(P, n)
        v_imit = bewerte(lambda: n.kopie(), P, "still")
        prot = []
        es_feintuning(P, n, generationen=gen, protokoll=prot)
        ver = naechste_version()
        meta = {"es_protokoll": prot[:3] + prot[-3:], "es_beste_validierung": max(p["validierung"] for p in prot), "plant": {k: v for k, v in P.items() if k != "antwortkurve"}, "quelle": os.path.basename(pfad), "erzeugt": time.strftime("%Y-%m-%d %H:%M:%S"), "generationen": len(prot), "nach_imitation_still": v_imit}
        n.speichern(os.path.join(MDIR, "v%03d.json" % ver), meta)
        print("gespeichert v%03d" % ver)
        a = ["sim", pfad, "v%03d" % ver]
        cmd = "sim"
    if cmd == "sim":
        ver = a[2] if len(a) > 2 else None
        n = Netz.laden(os.path.join(MDIR, ver + ".json")) if ver else None
        out = {}
        for bew in ("still", "langsam", "sprung", "schnell"):
            out[bew] = {"regler": bewerte(lambda: PID(P), P, bew)}
            if n is not None:
                out[bew]["netz"] = bewerte(lambda: n.kopie(), P, bew)
        print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
