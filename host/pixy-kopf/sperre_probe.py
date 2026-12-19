#!/usr/bin/env python3
"""sperre_probe.py -- einmalige Messung: sperren -> entsperren -> Retina sieht wieder -> sperren. NUR wenn blick/SPERRE_FREIGABE existiert UND Andreas am Platz ist (Kopf erkennt ihn).
Ergebnis (Zahlen/Text) in blick/sperrprobe.json und auf stdout. Bei polkit-Dialog/Passwortforderung: Abbruch und Meldung, nichts wird umgangen."""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sperre as SP


def kopf(*a):
    r = subprocess.run(["pixy-kopf"] + list(a), capture_output=True, text=True, timeout=60)
    return json.loads(r.stdout or "{}")


def retina_ok():
    sys.path.insert(0, os.path.expanduser("~/vision"))
    import retina_sicht as RS
    h = RS.hook_sicht()
    return None if h is None else h.get("zustand")


def main():
    sp = SP.Sperre()
    out = {"zeit": time.strftime("%Y-%m-%d %H:%M:%S")}
    if not sp.erlaubt():
        print("Freigabedatei fehlt oder Notaus aktiv:", sp.freigabe)
        return 2
    st = kopf("status")
    if not any(g["person"] == "Andreas" for g in st.get("gesichter", [])):
        print("Andreas ist nicht im Bild - Messung nur mit Andreas am Platz")
        return 3
    out["vorher_retina"] = retina_ok()
    t0 = time.time()
    out["sperren_ok"] = sp.sperren("Messung")
    time.sleep(3)
    out["gesperrt_hint"] = sp.gesperrt()
    out["retina_gesperrt"] = retina_ok()
    ok, text = sp.entsperren("Messung (Sperre sperren->entsperren->sperren)", True)
    out["entsperren"] = [ok, text]
    time.sleep(6)
    out["gesperrt_nach_entsperren"] = sp.gesperrt()
    out["retina_entsperrt"] = retina_ok()
    sp.t_entsperrt = None
    out["wieder_sperren_ok"] = sp.sperren("Messung Ende")
    time.sleep(2)
    out["gesperrt_am_ende"] = sp.gesperrt()
    out["dauer_s"] = round(time.time() - t0, 1)
    json.dump(out, open(os.path.join(SP.BDIR, "sperrprobe.json"), "w"))
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if out["gesperrt_am_ende"] and ok else 1


if __name__ == "__main__":
    sys.exit(main())
