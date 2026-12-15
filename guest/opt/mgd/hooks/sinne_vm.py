#!/usr/bin/env python3
"""sinne_vm.py (MGD-Gast): Gegenstueck zu Host ~/.claude/sinne_hook.py (Titan-Quelle 'sinne_hook': Koerper-Zeile + Sicht-Zeile).
Koerper = der Gast selbst (Last, RAM, Platte, Uptime; /proc, gemessen). Sicht = NUR TEXT aus Okulus (okulus_zustand 'line', nicht aelter als 15 min) und der
eigenen Retina (okulus_beobachtung.retina_text, letzte Zeile, nicht aelter als 15 min). Nie Bilder, nie die Retina eines anderen Rechners; Retina-Text wird nicht
woertlich weitergegeben, nur Okulus-Urteil + Kurzzeile (<= 300 Zeichen). Fail-silent, Exit 0, nur lesend (mode=ro), stdlib.
Umgebung: MGD_OKULUS_DB (Default ~/.local/share/gwt-immune/okulus.db), MGD_PROC (Tests: Ersatz fuer /proc)."""
import json, os, sqlite3, sys, time

HOME = os.path.expanduser("~")
ODB = os.environ.get("MGD_OKULUS_DB") or os.path.join(HOME, ".local", "share", "gwt-immune", "okulus.db")
PROC = os.environ.get("MGD_PROC", "/proc")
MAX_AGE = 900


def koerper():
    try:
        la = open(os.path.join(PROC, "loadavg")).read().split()[:3]
        mi = {}
        for z in open(os.path.join(PROC, "meminfo")):
            k, _, v = z.partition(":")
            mi[k] = int(v.split()[0])
        up = float(open(os.path.join(PROC, "uptime")).read().split()[0])
        du = os.statvfs("/")
        frei = du.f_bavail * du.f_frsize / 2**30
        proz = 100 - 100 * du.f_bavail / max(1, du.f_blocks)
        return "Koerper (Gast-VM, gemessen): Last %s/%s/%s, RAM frei %d von %d MB, Platte / %d%% belegt (%.1f GB frei), Uptime %.1f h." % (
            la[0], la[1], la[2], mi.get("MemAvailable", 0) // 1024, mi.get("MemTotal", 0) // 1024, proz, frei, up / 3600)
    except Exception:
        return ""


def sicht():
    if not os.path.exists(ODB):
        return ""
    try:
        c = sqlite3.connect("file:%s?mode=ro" % ODB, uri=True, timeout=1.5)
        c.execute("PRAGMA query_only=ON")
        z = dict(c.execute("SELECT k, v FROM okulus_zustand WHERE k IN ('line','line_ts')").fetchall())
        out = ""
        ts = float(z.get("line_ts") or 0)
        if z.get("line") and time.time() - ts <= MAX_AGE:
            out = "Sicht (Okulus, Text, vor %d min): %s" % ((time.time() - ts) // 60, " ".join(str(z["line"]).split())[:300])
        c.close()
        return out
    except Exception:
        return ""


def main():
    try:
        sys.stdin.read()
    except Exception:
        pass
    k, s = koerper(), sicht()
    if not (k or s):
        return
    text = "Dein Koerper und deine Sinne (du BIST dieser Gast-Rechner; Sicht nur als Text, nie Bild):\n  " + (k or "") + ("\n  " + s if s else "\n  Sicht: keine frische Okulus-Zeile (aelter als 15 min oder Okulus aus) - nichts behaupten.")
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": text}}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
