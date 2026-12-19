"""lernlauf.py -- Hardware-Teile des Motorik-Lernens, laufen als Thread im Kopfd: Motor-Babbling und A/B-Vergleich Regler gegen Netz.
Sicherheit: Grenzen wie der Regler (Pan +-140, Tilt -55..80), Abbruch bei `stopp`, am Ende Kopf zurueck auf die Ausgangsstellung und Regler wieder an.
Es werden nur Zahlen (Winkel, Zeiten) gespeichert, keine Bilder."""
import json
import os
import random
import time

import numpy as np

import motorik
import regler as RG


def _warte_gesicht(k, sek):
    t0 = time.time()
    while time.time() - t0 < sek:
        with k.lock:
            z = k.ziel
        if z and time.time() - z["ts"] < 1.2:
            return True
        time.sleep(0.2)
    return False


def _serie(k, t_cmd, von, bis):
    with k.lock:
        return [(round(t - t_cmd, 3), round(ex, 2), round(ey, 2)) for t, ex, ey in k.fehler if von <= t - t_cmd <= bis]


def babbeln(k, n=60, seed=1, stand=None):
    rng = random.Random(seed)
    stand = stand if stand is not None else {}
    stand.update({"laeuft": True, "i": 0, "n": n, "uebersprungen": 0})
    with k.lock:
        vor_modus = k.regler.modus
        k.regler.modus = "aus"
        base = k.kopf.lies()
    schritte = []
    try:
        for i in range(n):
            if k.regler.modus != "aus" or k.stop.is_set():
                stand["abbruch"] = True
                break
            if not _warte_gesicht(k, 8):
                stand["uebersprungen"] += 1
                with k.lock:
                    k.kopf.setze(*base)
                time.sleep(2.0)
                continue
            with k.lock:
                pos = k.kopf.lies()
            grosse = rng.choice([3, 6, 10, 14])
            dp = rng.uniform(-grosse, grosse) if rng.random() < 0.8 else 0.0
            dt = rng.uniform(-grosse * 0.7, grosse * 0.7) if rng.random() < 0.8 else 0.0
            ziel_p = RG.klemme(pos[0] + dp, base[0] - 26, base[0] + 26)
            ziel_t = RG.klemme(pos[1] + dt, base[1] - 16, base[1] + 16)
            dp, dt = round(ziel_p) - round(pos[0]), round(ziel_t) - round(pos[1])
            if dp == 0 and dt == 0:
                continue
            time.sleep(0.6)
            t_cmd = time.time()
            with k.lock:
                k.kopf.setze(pos[0] + dp, pos[1] + dt)
            time.sleep(3.4)
            ser = _serie(k, t_cmd, -1.2, 3.4)
            if len(ser) >= 4:
                schritte.append({"dp": dp, "dt": dt, "pos_vorher": pos, "serie": ser})
            stand["i"] = i + 1
            stand["brauchbar"] = len(schritte)
    finally:
        with k.lock:
            k.kopf.setze(*base)
            k.regler.modus = vor_modus if vor_modus != "aus" else "folgen"
            k.regler.befehl_folgen()
        stand["laeuft"] = False
    os.makedirs(motorik.MDIR, mode=0o700, exist_ok=True)
    pfad = os.path.join(motorik.MDIR, "babbeln-%s.json" % time.strftime("%Y%m%d-%H%M%S"))
    with open(pfad, "w") as fh:
        json.dump({"erzeugt": time.strftime("%Y-%m-%d %H:%M:%S"), "Lobs": 0.35, "schritte": schritte}, fh)
    os.chmod(pfad, 0o600)
    stand["datei"] = pfad
    return pfad


def _metrik(serie):
    """serie [(t, ex, ey)] ab Freigabe -> Zahlen wie im Simulator"""
    e0 = np.array([serie[0][1], serie[0][2]])
    hist = [(t, np.array([ex, ey])) for t, ex, ey in serie]
    return motorik.metriken(hist, e0), e0


def vergleich(k, n=12, netz=None, stand=None):
    """abwechselnd: Kopf um 8-14 Grad versetzen (Regler aus), 3 s warten, dann Regler X freigeben und 12 s messen. X = proportionaler Regler bzw. Netz."""
    stand = stand if stand is not None else {}
    stand.update({"laeuft": True, "i": 0, "n": 2 * n})
    rng = random.Random(5)
    with k.lock:
        vor_netz = k.regler.netz
        k.regler.modus = "aus"
        base = k.kopf.lies()
    res = {"regler": [], "netz": []}
    muster = [(12, 0), (-12, 0), (0, 9), (0, -9), (10, 7), (-10, -7), (14, 0), (-8, 5)]
    try:
        for i in range(2 * n):
            wer = "regler" if i % 2 == 0 else "netz"
            if k.stop.is_set():
                break
            dp, dt = muster[(i // 2) % len(muster)]
            if rng.random() < 0.5:
                dp, dt = -dp, -dt
            with k.lock:
                k.regler.modus = "aus"
                k.kopf.setze(base[0] + dp, base[1] + dt)
            time.sleep(3.3)
            if not _warte_gesicht(k, 6):
                stand["uebersprungen"] = stand.get("uebersprungen", 0) + 1
                continue
            with k.lock:
                k.regler.netz = netz.kopie() if wer == "netz" else None
                if k.regler.netz is not None:
                    k.regler.netz.reset()
                k.regler.t_letzte_bewegung = 0.0
                k.regler.befehl_folgen()
                t0 = time.time()
            time.sleep(12.0)
            with k.lock:
                ser = [(t - t0, ex, ey) for t, ex, ey in k.fehler if 0.0 <= t - t0 <= 12.0]
            if len(ser) >= 4:
                m, e0 = _metrik(ser)
                m["start"] = [round(float(e0[0]), 1), round(float(e0[1]), 1)]
                res[wer].append(m)
            stand["i"] = i + 1
    finally:
        with k.lock:
            k.regler.netz = vor_netz
            k.kopf.setze(*base)
            k.regler.modus = "folgen"
            k.regler.befehl_folgen()
        stand["laeuft"] = False
    def agg(L):
        ok = [m for m in L if m["erfolg"]]
        return {"n": len(L), "erfolg": round(len(ok) / max(1, len(L)), 2), "lock_s_median": None if not ok else round(float(np.median([m["lock_s"] for m in ok])), 2),
                "ueberschwingen_mittel": round(float(np.mean([m["ueberschwingen_grad"] for m in L])), 2) if L else None, "restfehler_mittel": round(float(np.mean([m["restfehler_grad"] for m in L])), 2) if L else None}
    out = {"regler": agg(res["regler"]), "netz": agg(res["netz"]), "roh": res}
    stand["ergebnis"] = {"regler": out["regler"], "netz": out["netz"]}
    pfad = os.path.join(motorik.MDIR, "vergleich-%s.json" % time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(motorik.MDIR, mode=0o700, exist_ok=True)
    with open(pfad, "w") as fh:
        json.dump(out, fh)
    os.chmod(pfad, 0o600)
    stand["datei"] = pfad
    return out
