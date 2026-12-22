#!/usr/bin/env python3
"""messe_geste.py -- misst eine Geste live am Geraet: schickt dem Dienst `bewegung nicken` (oder --geste NAME) und liest Pan/Tilt 20x je Sekunde zurueck.
Ergebnis (JSON): Ausschlag in Grad, ob der Kopf in die Ausgangslage zurueckkehrt (<= 1 Grad), groesster Einzelschritt, Dauer. Gleiche ehrliche Grenze wie
messe_glatt.py: die Firmware meldet den zuletzt BEFOHLENEN Wert, gemessen wird der Befehlsstrom. Aufruf: messe_geste.py [--geste nicken|schuetteln] [--sekunden 4]"""
import json
import os
import sys
import time

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import uvc  # noqa: E402
from messe_glatt import steuer  # noqa: E402


def main():
    geste = sys.argv[sys.argv.index("--geste") + 1] if "--geste" in sys.argv else "nicken"
    sek = float(sys.argv[sys.argv.index("--sekunden") + 1]) if "--sekunden" in sys.argv else 4.0
    k = uvc.Kopf()
    time.sleep(0.3)
    p0 = k.lies()
    steuer({"cmd": "schau", "ziel": "winkel", "pan": p0[0], "tilt": p0[1], "sekunden": 30})   # erst die jetzige Lage halten: sonst faehrt der Blickwille weiter und 'zurueck' ist nicht messbar
    time.sleep(1.5)
    start = k.lies()
    a = steuer({"cmd": "bewegung", "wert": geste})
    if not a.get("ok"):
        print(json.dumps({"ok": False, "fehler": a}))
        return 1
    t0, letzte, proben, max_sprung, aus_pan, aus_tilt, t_letzt_bewegt = time.time(), start, 0, 0.0, 0.0, 0.0, 0.0
    while time.time() - t0 < sek:
        time.sleep(0.01)                                   # 100 Hz: bei 20 Hz fielen zwei 10-Hz-Takte in eine Probe (Alias-Sprung)
        p = k.lies()
        d = max(abs(p[0] - letzte[0]), abs(p[1] - letzte[1]))
        if d > 0:
            t_letzt_bewegt = time.time() - t0
        max_sprung = max(max_sprung, d)
        aus_pan = max(aus_pan, abs(p[0] - start[0]))
        aus_tilt = max(aus_tilt, abs(p[1] - start[1]))
        proben += 1
        letzte = p
    ende = k.lies()
    st = steuer({"cmd": "status"})
    steuer({"cmd": "folgen"})
    zurueck = abs(ende[0] - start[0]) <= 1.0 and abs(ende[1] - start[1]) <= 1.0
    achse = aus_tilt if geste.startswith("nick") else aus_pan
    out = {"ok": True, "geste": a.get("geste"), "plan_schritte": a.get("schritte"), "start": start, "ende": ende, "ausschlag_pan_grad": aus_pan, "ausschlag_tilt_grad": aus_tilt,
           "max_sprung_grad": max_sprung, "daemon_max_sprung_grad": ((st.get("bewegung") or {}).get("max_sprung_grad") if st.get("ok") else None), "proben": proben, "dauer_s": round(t_letzt_bewegt, 2), "zurueck": zurueck,
           "geste_ok": bool(zurueck and achse >= 4.0 and max_sprung <= 3.0 and proben >= 100)}
    print(json.dumps(out))
    return 0 if out["geste_ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
