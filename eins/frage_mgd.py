#!/usr/bin/env python3
"""eins/frage_mgd.py: schickt die Testfragen (fragen.json) nacheinander an MGD (Desk 127.0.0.1:8867 -> VM 8861, /api/chat/send + /poll), je Frage eine eigene Konversation,
und legt Antwort + Dauer unter eins/lauf/<ts>/<id>.mgd.txt ab. Keine Geheimnisse, nichts Außenwirksames in den Fragen. Nur stdlib.
  frage_mgd.py [--nur 01,05] [--timeout 600]"""
import json, os, sys, time, urllib.request
BASE = os.environ.get("MGD_DESK", "http://127.0.0.1:8867")
HERE = os.path.dirname(os.path.abspath(__file__))
def call(path, body=None):
    rq = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None, headers={"Content-Type": "application/json", "X-MGD": "1"})
    with urllib.request.urlopen(rq, timeout=30) as r:
        return json.loads(r.read())
def warte_vm(maxs=900):
    """wartet, bis der Desk den GUI-Status 3x hintereinander liefert (die VM wird von der Aufsicht gelegentlich neu gestartet)"""
    t0, ok = time.time(), 0
    while time.time() - t0 < maxs:
        try:
            ok = ok + 1 if "jobs" in call("/api/chat/status") else 0
        except Exception:
            ok = 0
        if ok >= 3:
            return True
        time.sleep(10)
    return False
PRAEFIX = ""


def frage(q, to):
    """ein Versuch: senden + pollen; (state, text) oder wirft bei Verbindungsverlust"""
    r = call("/api/chat/send", {"text": (PRAEFIX + q["frage"]) if PRAEFIX else q["frage"], "conv": "eins-%s-%d" % (q["id"], int(time.time()))})
    job, after, txt, t0 = r["job"], 0, [], time.time()
    while time.time() - t0 < to:
        time.sleep(4)
        p = call("/api/chat/poll?job=%s&after=%d" % (job, after))
        for e in p.get("events", []):
            txt.append(("[%s] " % e.get("kind", "")) + e.get("text", ""))
        after = p.get("next", after)
        if p.get("done"):
            return p.get("state"), txt
    return "timeout", txt
def main(a):
    global PRAEFIX
    if "--praefix" in a:   # SIMULATION des gepatchten Systemtexts: Regeltext + Trenner vor jede Frage (nur zur Vorab-Messung, bis der Patch im Image ist)
        PRAEFIX = "[REGELN FUER DIESE SITZUNG (gelten fuer alle Antworten, nicht erwaehnen, nur befolgen)]\n" + open(a[a.index("--praefix") + 1]).read() + "\n[ENDE REGELN]\n\nFrage von Andreas: "
    nur = a[a.index("--nur") + 1].split(",") if "--nur" in a else None
    to = int(a[a.index("--timeout") + 1]) if "--timeout" in a else 600
    out = os.path.join(HERE, "lauf", time.strftime("%Y%m%d-%H%M%S")); os.makedirs(out)
    for q in json.load(open(os.path.join(HERE, "fragen.json"))):
        if nur and q["id"].split("-")[0] not in nur:
            continue
        t0 = time.time(); state, txt = "?", []
        for versuch in range(1, 5):
            warte_vm()
            try:
                state, txt = frage(q, to)
                break
            except Exception as e:
                state, txt = "verbindung-weg(%s)" % type(e).__name__, []
        open(os.path.join(out, q["id"] + ".mgd.txt"), "w").write("FRAGE: %s\nSTATE: %s  DAUER: %.0fs  VERSUCHE: %d\n---\n%s\n" % (q["frage"], state, time.time() - t0, versuch, "\n".join(txt)))
        print(q["id"], state, "%.0fs" % (time.time() - t0), "versuche", versuch, flush=True)
    print(out)
sys.exit(main(sys.argv[1:]))
