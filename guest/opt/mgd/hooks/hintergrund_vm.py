#!/usr/bin/env python3
"""hintergrund_vm.py (MGD-Gast): Gegenstueck zu Host ~/.claude/star/tools/hintergrund.py (Dauerregel: jede Antwort endet mit "Laeuft im Hintergrund:" + Uebersicht).
Der Host-Hook liest Host-Dinge (Architekt-Log, systemctl --user, Host-Prozessnamen) und waere im Gast falsch. Diese Fassung liest NUR den Gast:
Agent-Ledger (~/.claude/orchestrator/ledger.db, Status laeuft/unterbrochen), Arbeitspakete der unified.db (stand=laeuft, juenger als 12 h), laufende mgd-*-Prozesse
(ps), Timer (systemctl, falls vorhanden; sonst Zeitgeber aus /opt/mgd/*.timer-Namen nur als Hinweis). Nur lesend, stdlib, kein Netz, kein Modell, fail-silent (Exit 0).
Aufruf: hintergrund_vm.py [--hook|--text]. Umgebung: MGD_UNIFIED_DB, ORCH_HOME, MGD_PS_FILE (Tests: Datei statt `ps`)."""
import json, os, re, sqlite3, subprocess, sys, time

HOME = os.path.expanduser("~")
DB = os.environ.get("MGD_UNIFIED_DB") or os.path.join(HOME, ".local", "share", "agentzero", "unified.db")
LEDGER = os.path.join(os.environ.get("ORCH_HOME") or os.path.join(HOME, ".claude", "orchestrator"), "ledger.db")
JETZT = time.time()
DIENSTE = {  # Prozessmuster -> Klartext (Gast-Dienste, siehe guest/*.service)
    "mgd-gui": "Oberflaeche/Chat (mgd-gui)", "mgd-immune": "Immunsystem", "mgd-relay": "Relay (Rechner-zu-Rechner)", "mgd-status": "Statusdienst",
    "mgd-improver": "Selbstverbesserer", "mgd_loop": "Loop (Werkstatt)", "mgd_kamera": "Kamera-Zubringer", "mgd_dbd": "DB-Dienst",
    "mgd_okulus": "Okulus (Sehen/Hoeren)", "mgd_cdaemon": "Kanal-Daemon", "mgd_mailsrv": "Mail-Dienst", "mgd_mailwatch": "Mail-Wache",
    "mgd_eea": "Lern-Optimierer (EEA)", "mgd_bio": "Bio-Schicht", "mgd_collectors": "Sammler", "bio_bench": "Bio-Messlauf", "eea_bench": "EEA-Messlauf",
}


def _dauer(s):
    s = int(max(0, s))
    return "%d s" % s if s < 90 else ("%d min" % (s // 60) if s < 5400 else "%.1f h" % (s / 3600))


def _zahl(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def agenten_ledger():
    if not os.path.exists(LEDGER):
        return None
    try:
        c = sqlite3.connect("file:%s?mode=ro" % LEDGER, uri=True, timeout=1.5)
        c.execute("PRAGMA query_only=ON")
        cols = [r[1] for r in c.execute("PRAGMA table_info(agent)")]
        if "status" not in cols:
            return None
        rows = c.execute("SELECT name, beschreibung, status, gestartet FROM agent WHERE status IN ('laeuft','unterbrochen') ORDER BY gestartet DESC LIMIT 20").fetchall()
        c.close()
    except Exception:
        return None
    out = []
    for name, besch, st, g in rows:
        if st == "laeuft" and g:
            try:
                t = time.mktime(time.strptime(str(g)[:19], "%Y-%m-%dT%H:%M:%S"))
                if JETZT - t > 12 * 3600:
                    st = "laeuft? (aelter 12 h, vermutlich verwaist)"
            except Exception:
                pass
        out.append("%s [%s]" % (re.sub(r"\s+", " ", str(name or besch or "?"))[:60], st))
    return out


def arbeitspakete():
    try:
        c = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=1.5)
        c.execute("PRAGMA query_only=ON")
        rows = c.execute("SELECT auftrag, erstellt, geaendert FROM entityos_arbeitspaket WHERE stand='laeuft' LIMIT 60").fetchall()
        c.close()
    except Exception:
        return None, 0
    live, alt = [], 0
    for auf, er, ge in sorted(rows, key=lambda r: _zahl(r[2]), reverse=True):
        a = JETZT - (_zahl(er) or _zahl(ge))
        if a > 12 * 3600:
            alt += 1
            continue
        live.append("%s (seit %s)" % (re.sub(r"\s+", " ", str(auf))[:80], _dauer(a)))
    return live, alt


def prozesse():
    try:
        if os.environ.get("MGD_PS_FILE"):
            ps = open(os.environ["MGD_PS_FILE"]).read().splitlines()
        else:
            ps = subprocess.run(["ps", "-eo", "pid,etimes,args"], capture_output=True, text=True, timeout=2).stdout.splitlines()[1:]
    except Exception:
        return []
    out, seen = [], set()
    for z in ps:
        t = z.strip().split(None, 2)
        if len(t) < 3 or t[0] == str(os.getpid()) or "hintergrund_vm" in t[2] or "grep" in t[2] or t[2].startswith(("bash -c", "/bin/bash -c")):
            continue
        for k, name in DIENSTE.items():
            if k in t[2] and name not in seen:
                seen.add(name)
                try:
                    out.append("%s (seit %s)" % (name, _dauer(float(t[1]))))
                except ValueError:
                    out.append(name)
    return out


def timer():
    try:
        r = subprocess.run(["systemctl", "list-timers", "--no-pager", "--no-legend"], capture_output=True, text=True, timeout=2).stdout
    except Exception:
        return []
    return ["%s: %s" % (m.group(1), " ".join(m.group(0).split()[:4])) for m in re.finditer(r"(mgd-[\w-]+)\.timer", r)][:6]


def bericht():
    z = []
    ag = agenten_ledger()
    ap, alt = arbeitspakete()
    teile = (ag or []) + (ap or [])
    z.append("Agenten/Auftraege: " + (" | ".join(teile) if teile else ("keiner laeuft" if (ag is not None or ap is not None) else "nicht ermittelbar (Ledger/DB nicht lesbar)")))
    pr = prozesse()
    z.append("Dienste/Programme im Gast: " + (" | ".join(pr) if pr else "keine auffaelligen Prozesse gefunden"))
    tm = timer()
    z.append("Zeitgesteuert: " + (" | ".join(tm) if tm else "keine mgd-Timer sichtbar (Takt laeuft ueber mgd-loop/mgd-improver)"))
    if alt:
        z.append("(Hinweis: %d alte Auftraege stehen noch als 'laeuft', aelter als 12 h = verwaist, nicht aktiv)" % alt)
    return "\n".join(z)


def main():
    try:
        text = bericht()
    except Exception as e:
        text = "Hintergrund-Uebersicht nicht ermittelbar (%s)" % type(e).__name__
    if (sys.argv[1] if len(sys.argv) > 1 else "--text") == "--hook":
        try:
            sys.stdin.read()
        except Exception:
            pass
        kopf = ("[Hintergrund-Uebersicht (Gast) -- DAUERREGEL von Andreas: JEDE Antwort endet mit der Zeile 'Laeuft im Hintergrund:' gefolgt von kurzen, einfachen Worten "
                "zu dem, was gerade im Hintergrund laeuft (Agenten, Dienste, Zeitgesteuertes); laeuft nichts, sag das ausdruecklich. Auch bei Ein-Satz-Antworten. "
                "Nimm nur diese Daten, erfinde nichts:]\n")
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": kopf + text}}, ensure_ascii=False))
    else:
        print(text)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
