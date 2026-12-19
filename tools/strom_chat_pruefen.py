#!/usr/bin/env python3
"""strom_chat_pruefen: prueft die Chat-Antworten von Machine God (docs/umzug/strom-chat/strom-<lauf>-<aufgabe>.log) auf die erwarteten Kernzahlen (Quelle: Werkzeugausgabe, Toleranz wie im Auftrag).
Aufruf: strom_chat_pruefen.py <lauf>   (z. B. f1). Exit 0 = alle vorhandenen Antworten bestanden."""
import re, sys, os
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "umzug", "strom-chat")
def volltext(conv):
    """vollstaendige Antwort aus dem Chat-Verlauf der VM (die Log-Datei kuerzt Ereignisse)"""
    import json, urllib.request
    try:
        req = urllib.request.Request("http://127.0.0.1:8861/api/chat/history?conv=" + conv, headers={"X-MGD": "1"})
        jobs = json.load(urllib.request.urlopen(req, timeout=20)).get("jobs", [])
        for j in reversed(jobs):
            if j.get("state") == "done" and isinstance(j.get("answer"), str):
                return j["answer"]
    except Exception:
        pass
    return None
def antwort(pfad):
    t = open(pfad, encoding="utf-8").read()
    i = t.rfind("[result]")
    kurz = t[i + 8:] if i >= 0 else ""
    conv = os.path.basename(pfad)[:-4]
    voll = volltext(conv)
    if voll:
        open(pfad[:-4] + ".antwort.txt", "w", encoding="utf-8").write(voll)
    return (voll or kurz), ("STATE done" in t) or bool(voll), t
def hat(t, *alts):
    t = t.replace(".", ",").replace(" ", " ")
    return any(re.search(a, t, re.I) for a in alts)
REGELN = {
 "1": [("22,70 ct brutto normal", r"22,7\d?\s*ct"), ("14,31 ct Sozialtarif", r"14,3\d?\s*ct"), ("Einspeisung 14,87/7,75 ct", r"14,87|7,75"), ("unterm Strich ~57 EUR", r"\b5[0-9]\s*(€|eur)|57"), ("Quelle/Stand", r"quelle|stand|19,12,2026")],
 "2": [("nicht pro Monat / Jahreskontingent", r"nicht (als )?(pro|monats)|jahreskontingent|kein monats"), ("2900 kWh", r"2[ ,]?900"), ("22,70 ct", r"22,7\d?"), ("14,31 ct", r"14,3\d?"), ("Einspeisung brutto 14,87", r"14,87"), ("wann: nachtraeglich/Folgemonat", r"nachtr|folgemonat|im nachhinein|naechsten monat|nächsten monat")],
 "3": [("echt 49,6 kWh", r"49,6"), ("Quote 69/72 %", r"\b(69|72)\s*%"), ("Jahr ca. 8.0xx", r"8[ ,]?0\d\d|8,0\d\d|8016"), ("GAT 11.165/11.697", r"11[ ,]?165|11[ ,]?697"), ("Einschraenkung Stichprobe/Winter", r"stichprobe|winter|nur 8 tage|8 tage")],
 "4": [("Bezug Spot 744 / Sozial 404", r"744"), ("404", r"\b404\b"), ("Gesamtergebnis -183..-288 oder Vorteil 87..192", r"183|288|\b87\b|\b192\b|\b177\b"), ("offene Frage Sozialtarif Spot", r"offen|ungekl|unklar|nicht gekl"), ("Fazit schlechter/teurer", r"teurer|schlechter|nicht (guenstiger|günstiger)|mehr als|-18\d|-28\d|nein")],
 "5": [("Original 49,6", r"49,6"), ("Kopie 64,3", r"64,3"), ("Quote Kopie 83/79 %", r"\b(83|79)\s*%"), ("Aenderung genannt", r"aender|änder|unterschied|steig|hoeher|höher|mehr")],
}
def main(lauf):
    ok_all, n = True, 0
    for k in sorted(REGELN):
        for v in ("a", "b"):
            p = os.path.join(D, "strom-%s-%s%s.log" % (lauf, k, v))
            if not os.path.exists(p):
                continue
            n += 1
            a, done, roh = antwort(p)
            fehlt = [n_ for n_, *alts in ((r[0], r[1]) for r in REGELN[k]) if not hat(a, *alts)]
            werkzeug = ("mgd-strom-call" in roh) or ("ECHTE DATEN" in roh)
            ok = done and not fehlt
            ok_all &= ok
            print("%s%s: %s%s" % (k, v, "PASS" if ok else "FAIL", ("  fehlt: " + "; ".join(fehlt)) if fehlt else ""), "| beendet" if done else "| NICHT beendet")
    print("test:%d" % (0 if ok_all and n else 1), "%d Antworten" % n)
    return 0 if ok_all and n else 1
if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "f1"))
