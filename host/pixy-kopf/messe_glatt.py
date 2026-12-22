#!/usr/bin/env python3
"""messe_glatt.py -- misst die Laufruhe des Befehlsstroms: schickt dem Dienst einen Blickbefehl (schau links) und liest die Pan/Tilt-Werte 20x je Sekunde zurueck.
Ergebnis (JSON): groesster Sprung zwischen zwei Lesungen (Grad), Gesamtweg, Dauer bis Stillstand. Danach zurueck zur Ruhe und ins Folgen.
Ehrliche Grenze: die Firmware meldet den zuletzt BEFOHLENEN Wert, nicht die physische Lage -- gemessen wird also die Glaette des Befehlsstroms (vorher: ein Sprung
von bis zu 25 Grad je Befehl; mit bewegung.py: 1-2 Grad je 0,1 s). Aufruf: messe_glatt.py [--ziel rechts|links] [--sekunden 8]"""
import json
import os
import sys
import time

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import uvc  # noqa: E402


SOCK = os.environ.get("PIXY_KOPF_STEUER") or "/run/user/%d/pixy-kopf/steuer.sock" % os.getuid()


def steuer(req, frist=30):
    """wie bin/pixy-kopf frage(): eine JSON-Zeile an den Steuer-Socket, eine zurueck"""
    import socket
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(frist)
    try:
        s.connect(SOCK)
    except OSError:
        return {"ok": False, "fehler": "pixy-kopf-Dienst laeuft nicht"}
    s.sendall((json.dumps(req) + "\n").encode())
    buf = b""
    while b"\n" not in buf:
        d = s.recv(65536)
        if not d:
            break
        buf += d
    s.close()
    return json.loads(buf.decode() or "{}")


def main():
    ziel = sys.argv[sys.argv.index("--ziel") + 1] if "--ziel" in sys.argv else "links"
    sek = float(sys.argv[sys.argv.index("--sekunden") + 1]) if "--sekunden" in sys.argv else 8.0
    k = uvc.Kopf()
    start = k.lies()
    a = steuer({"cmd": "schau", "ziel": ziel, "sekunden": 30})
    if not a.get("ok"):
        print(json.dumps({"ok": False, "fehler": a}))
        return 1
    t0, letzte, proben, max_sprung, t_still = time.time(), start, [], 0.0, None
    while time.time() - t0 < sek:
        time.sleep(0.05)
        p = k.lies()
        d = max(abs(p[0] - letzte[0]), abs(p[1] - letzte[1]))
        max_sprung = max(max_sprung, d)
        proben.append((round(time.time() - t0, 2), p[0], p[1]))
        if d > 0:
            t_still = None
        elif t_still is None:
            t_still = time.time() - t0
        letzte = p
    ende = k.lies()
    weg = abs(ende[0] - start[0]) + abs(ende[1] - start[1])
    steuer({"cmd": "ruhe"})
    time.sleep(0.5)
    steuer({"cmd": "folgen"})
    out = {"ok": True, "start": start, "ende": ende, "weg_grad": weg, "max_sprung_grad": max_sprung, "proben": len(proben),
           "stillstand_nach_s": None if t_still is None else round(t_still - 0.05, 2), "glatt": bool(max_sprung <= 2.0 and weg >= 10.0)}
    print(json.dumps(out))
    return 0 if out["glatt"] else 2


if __name__ == "__main__":
    sys.exit(main())
