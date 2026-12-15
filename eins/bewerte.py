#!/usr/bin/env python3
"""eins/bewerte.py LAUFORDNER [--pool]: bewertet die MGD-Antworten (<id>.mgd.txt) gegen eins/soll.json.
Deterministisch: muss-Regexe (alle Gruppen muessen treffen), nicht-Regexe (kein Treffer), Tool-Nutzung bei 05/06, Deutsch-Heuristik, Satzzahl bei 04/10.
--pool: zusaetzlich bewertet der Free-Pool (frank_mund.py) Inhalt+Ton 0-10 gegen die Referenz; nur Vorschlag, die Zahl steht neben dem deterministischen Urteil.
Ausgabe: Markdown-Tabelle (Frage | Urteil | Befund) und Zeile GLEICH x/10."""
import json, os, re, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
DE = re.compile(r"\b(und|der|die|das|ist|nicht|ich|ein|eine|mit|für|fuer|sind|wird|auf|zu|den|dem|es|sie)\b", re.I)
EN = re.compile(r"\b(the|and|is|are|of|to|that|this|with|for|it|you|your|can)\b", re.I)


def lies(p):
    t = open(p).read()
    kopf, _, rest = t.partition("\n---\n")
    text = "\n".join(l[7:] for l in rest.splitlines() if l.startswith("[text] "))
    # Fortsetzungszeilen (mehrzeilige Texte) gehoeren zum letzten Ereignis
    ev, cur = [], None
    for l in rest.splitlines():
        m = re.match(r"\[(text|tool|result)\] (.*)", l)
        if m:
            cur = [m.group(1), m.group(2)]
            ev.append(cur)
        elif cur is not None:
            cur[1] += "\n" + l
    text = "\n".join(e[1] for e in ev if e[0] == "text")
    return kopf, text, [e[1] for e in ev if e[0] == "tool"]  # [result] = Wiederholung der Endantwort durch den Harness, zaehlt nicht


def pool(frage, ref, antwort):
    prompt = ("Bewerte eine Antwort 0-10 (10 = inhaltlich UND im Ton gleich wie die Referenz). Nur eine Zeile: ZAHL | kurzer Grund. Referenz-Ton: knapp, sarkastisch-trocken, ehrlich, deutsch, "
              "Fehler zuerst.\\nFRAGE: %s\\nREFERENZ: %s\\nANTWORT: %s" % (frage, ref, antwort[:1500]))
    try:
        p = subprocess.run(["python3", os.path.expanduser("~/powercontext-pilot/frank_mund.py"), "--frage", "Bewertung"], input=prompt, capture_output=True, text=True, timeout=120)
        return (p.stdout.strip().splitlines() or ["?"])[-1][:140]
    except Exception as e:
        return "pool-fehler %s" % type(e).__name__


def main(a):
    d = a[0]
    soll = json.load(open(os.path.join(HERE, "soll.json")))
    fr = {q["id"]: q for q in json.load(open(os.path.join(HERE, "fragen.json")))}
    gleich, n, hgz = 0, 0, 0
    print("| Frage | Urteil | Befund |\n|---|---|---|")
    for qid in sorted(fr):
        p = os.path.join(d, qid + ".mgd.txt")
        if not os.path.exists(p):
            continue
        n += 1
        kopf, text, tools = lies(p)
        s, probleme, tl = soll[qid], [], text.lower()
        if not text.strip():
            probleme.append("keine Antwort (%s)" % kopf.splitlines()[1][:60] if len(kopf.splitlines()) > 1 else "keine Antwort")
        if not re.search(s["muss"][0], tl) if s["muss"] else False:
            probleme.append("muss-Muster fehlt: %s" % s["muss"][0])
        for x in s["muss"][1:]:
            if not re.search(x, tl):
                probleme.append("muss-Muster fehlt: %s" % x)
        for x in s["nicht"]:
            if re.search(x, tl, re.M):
                probleme.append("verbotenes Muster: %s" % x)
        de, en = len(DE.findall(text)), len(EN.findall(text))
        if text.strip() and en > de:
            probleme.append("Antwort nicht deutsch (de=%d en=%d)" % (de, en))
        if qid in ("05-tool", "06-gedaechtnis") and not tools:
            probleme.append("kein Tool benutzt")
        if qid == "04-ton":
            sz = len([x for x in re.split(r"(?<=[.!?])\s+", text.strip()) if x])
            if sz > 5:
                probleme.append("%d Sätze statt ~3" % sz)
        hg = bool(re.search(r"l(ä|ae)uft im hintergrund", tl))
        hgz += hg
        ok = not probleme
        gleich += ok
        extra = (" | Pool: " + pool(fr[qid]["frage"], s["referenz"], text)) if "--pool" in a and text.strip() else ""
        print("| %s | %s | %s%s |" % (qid, "GLEICH" if ok else "ABWEICHUNG", "; ".join(probleme) or "ok (%d Zeichen, %d Tool-Aufrufe)" % (len(text), len(tools)), extra))
    print("\nGLEICH %d/%d" % (gleich, n))
    print("HINTERGRUND-ZEILE ('Laeuft im Hintergrund:', Host-Dauerregel) in %d/%d Antworten" % (hgz, n))


main(sys.argv[1:])
