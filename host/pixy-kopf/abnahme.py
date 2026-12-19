#!/usr/bin/env python3
"""abnahme.py -- misst, ob der PIXY-Kopf wirklich arbeitet. Andreas sitzt dazu 20 Sekunden vor der Kamera und spricht kurz (Teil 3). Aenderungen: Kopf wird kurz geschwenkt und zurueckgestellt.
Aufruf: python3 abnahme.py [--ohne-person]   -> Exit 0 = alles bestanden"""
import json
import math
import os
import subprocess
import sys
import time
import urllib.request

OHNE = "--ohne-person" in sys.argv
erg = []


def pruef(name, ok, detail=""):
    erg.append(ok)
    print("%-6s %s %s" % ("OK" if ok else "FEHLT", name, detail))


def kopf(*a):
    r = subprocess.run(["pixy-kopf"] + list(a), capture_output=True, text=True, timeout=90)
    try:
        return json.loads(r.stdout)
    except Exception:
        return {"ok": False, "roh": r.stdout[-200:] + r.stderr[-200:]}


def vm_geraete():
    r = urllib.request.Request("http://127.0.0.1:8867/api/retina/devices", headers={"X-MGD": "1"})
    return json.loads(urllib.request.urlopen(r, timeout=5).read())


print("== Teil 1: Dienste, Kopf, Mikrofon")
s = kopf("status")
pruef("pixy-kopf-Dienst antwortet", s.get("ok"), "Bilder %s" % s.get("bilder"))
pz = subprocess.run(["pixy", "status"], capture_output=True, text=True).stdout
pruef("pixy status an", "zuletzt: an" in pz, pz.strip().replace("\n", " | "))
p0, t0 = s.get("pan"), s.get("tilt")
a = kopf("schau", "winkel", "10", "5", "--sekunden", "8")
time.sleep(1.5)
s2 = kopf("status")
pruef("Pan/Tilt gesetzt und zurueckgelesen", s2.get("pan") == 10.0 and s2.get("tilt") == 5.0, "pan %s tilt %s" % (s2.get("pan"), s2.get("tilt")))
kopf("schau", "winkel", str(p0), str(t0), "--sekunden", "1")
kopf("folgen")
wav = "/tmp/abnahme_mic.wav"
subprocess.run("timeout 4 pw-record --target @DEFAULT_SOURCE@ --rate 16000 --channels 1 --format s16 %s" % wav, shell=True, capture_output=True)
try:
    import struct, wave
    w = wave.open(wav)
    d = w.readframes(w.getnframes())
    sm = struct.unpack("<%dh" % (len(d) // 2), d)
    rms = math.sqrt(sum(x * x for x in sm) / max(1, len(sm)))
    pruef("Mikrofon-Pegel > 0", rms > 0.5, "RMS %.1f" % rms)
except Exception as e:
    pruef("Mikrofon-Pegel > 0", False, str(e))
finally:
    try:
        os.remove(wav)
    except OSError:
        pass

print("== Teil 2: Machine God")
try:
    v1 = vm_geraete()
    mine = {x["name"]: x for x in v1["devices"] if x["name"].startswith("PIXY Kopf")}
    pruef("Geraete 'PIXY Kopf Augen/Ohren' freigegeben", len(mine) == 2 and all(x["approved"] for x in mine.values()), str({k: x["approved"] for k, x in mine.items()}))
    l1 = v1["status"]["lines_in_ram"]
    time.sleep(25)
    l2 = vm_geraete()["status"]["lines_in_ram"]
    pruef("lines_in_ram steigt", l2 > l1, "%s -> %s" % (l1, l2))
except Exception as e:
    pruef("Machine-God-Retina erreichbar", False, str(e))

print("== Teil 3: Andreas vor dem Kopf (Gesicht, Stimme)")
if OHNE:
    print("ausgelassen (--ohne-person)")
else:
    print("   ... 20 s messen: bitte vor der Kamera sitzen und 10 Sekunden sprechen")
    sp = 0
    gesehen = 0
    namen = set()
    t0 = time.time()
    stimmen = set()
    fehl = []
    while time.time() - t0 < 20:
        st = kopf("status")
        g = st.get("gesichter") or []
        if g:
            gesehen += 1
            namen |= {x["person"] for x in g}
            b = g[0]["box"]
            fehl.append((math.degrees(math.atan2(b[0] + b[2] / 2 - 640, 992)), math.degrees(math.atan2(b[1] + b[3] / 2 - 360, 992))))
            sp += sum(1 for x in g if x["spricht"])
        if st.get("stimme") and time.time() - st["stimme"][0] < 20:
            stimmen.add(st["stimme"][1])
        time.sleep(1)
    pruef("Gesicht erkannt als Andreas", "Andreas" in namen, "gesehen in %d von 20 s, Namen %s" % (gesehen, sorted(namen)))
    pruef("Mundbewegung bemerkt", sp > 0, "%d Sekunden mit 'spricht'" % sp)
    for _ in range(10):                                      # Nachlauf: retina-self schreibt die Aeusserung erst ~3-6 s nach dem Satzende
        st = kopf("status")
        if st.get("stimme") and time.time() - st["stimme"][0] < 20:
            stimmen.add(st["stimme"][1])
        time.sleep(1)
    drin = sum(1 for a, b in fehl if abs(a) <= 8 and abs(b) <= 8)
    pruef("Stimme als Andreas erkannt", "Andreas" in stimmen, "Stimmen: %s" % sorted(stimmen))
    pruef("Gesicht ist zentriert (innerhalb 8 Grad)", bool(fehl) and drin / len(fehl) >= 0.7, "%d von %d Messungen" % (drin, len(fehl)))
print("== Ergebnis: %d von %d bestanden" % (sum(erg), len(erg)))
sys.exit(0 if all(erg) else 1)
