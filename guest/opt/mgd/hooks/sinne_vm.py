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


STUFEN_DBS = ("okulus-kopf.db", "okulus-aussen-a.db", "okulus-aussen-b.db")     # Okulus in three pre-stages (2026-12-16): head / outdoor A / outdoor B, each with its own db next to the old okulus.db (archive)


def _zeile(db, n=300):
    """the fresh LAGE line of one Okulus db (<= MAX_AGE old) as (age_s, text) or None; read only"""
    if not os.path.exists(db):
        return None
    c = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=1.5)
    try:
        c.execute("PRAGMA query_only=ON")
        z = dict(c.execute("SELECT k, v FROM okulus_zustand WHERE k IN ('line','line_ts')").fetchall())
    finally:
        c.close()
    ts = float(z.get("line_ts") or 0)
    if z.get("line") and time.time() - ts <= MAX_AGE:
        return time.time() - ts, " ".join(str(z["line"]).split())[:n]
    return None


def sicht():
    try:
        teile = []
        for name in STUFEN_DBS:
            try:
                x = _zeile(os.path.join(os.path.dirname(ODB), name), 260)
            except Exception:
                x = None
            if x:
                teile.append("Sicht (Okulus, Text, vor %d min): %s" % (x[0] // 60, x[1]))
        if teile:                                                       # the three stages say whose senses they are (head vs outdoor eyes) in their own first words
            return "\n  ".join(teile)
        x = _zeile(ODB)                                                 # before the three stages (or rollback MGD_OKULUS_STUFEN=0): the single Okulus
        return "Sicht (Okulus, Text, vor %d min): %s" % (x[0] // 60, x[1]) if x else ""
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
