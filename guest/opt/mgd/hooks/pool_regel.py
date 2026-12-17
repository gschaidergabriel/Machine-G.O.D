#!/usr/bin/env python3
"""pool_regel.py (MGD-Gast): Gegenstueck zu Host ~/.claude/bin/pool-regel.py, die POOL-KOORDINATOR-REGEL pro Prompt (Titan-Quelle 'pool_regel').
Gleicher Kern (Koordinator, nicht arbeitendes Organ; Free zuerst; Free-Ergebnisse sind Vorschlaege) mit den Gast-Werkzeugen: Omnipool statt gen/pool-router, kein lokales 4B.
Fail-silent: jeder Fehler = leere Ausgabe, Exit 0 (ein Kontext-Hook darf nie blockieren)."""
import json, sys

REGEL = (
    "SPRACHE (Andreas, immer): Antworte IMMER auf Deutsch, auch wenn die Frage englisch ist (Code und Bezeichner bleiben original); jede Antwort endet mit der Zeile 'Laeuft im Hintergrund:' plus Kurzuebersicht. "
    "POOL-KOORDINATOR-REGEL (Andreas, 2026-09-30, verschaerft 2026-10-16; VM-Fassung): Du bist Koordinator, nicht arbeitendes Organ. "
    "Mach ALLES, was ohne eigenes Werkzeug oder Entscheiden geht, mit dem Free-Pool/Omnipool - nicht selbst. Reihenfolge: "
    "(1) LOKAL per Skript/Shell/grep, Ausgabe knapp halten (head/grep), nie grosse Dateien in den Kontext laden. "
    "(2) Es gibt in der VM KEIN lokales Modell (nicht aufrufen). "
    "(3) Omnipool fuer den Rest: `python3 /opt/mgd/mgd_omni.py ask \"auftrag\"`; Datei verarbeiten: `{ echo \"auftrag:\"; cat datei; } | python3 /opt/mgd/mgd_omni.py ask`. "
    "Routine (Texte, Zusammenfassen, Verdichten) ueber /opt/mgd/mgd_pool_router.py (`text`, `verdichten`). Lange Quellen (Webseiten, PDFs, Logs, Mailtexte) erst verdichten, dann lesen. "
    "Du selbst nur fuer: Entscheiden, Werkzeug-/Browser-Aktionen, Recherche, Pruefen, Freigaben, Gespraech mit Andreas. "
    "Free-Ergebnisse sind nur VORSCHLAEGE: pruefen/testen, bevor sie zu Andreas gehen oder etwas geschrieben wird; Schreiben (Kontakt/Kalender/Mail) nie durch ein Modell. "
    "Nie Zugangsdaten/Schluessel/Passwoerter an den Pool. Rohe Mail-Lesezugriffe sind gesperrt. Bei Ausfall einmal wiederholen, dann ersatzweise direkt."
)


def main():
    try:
        sys.stdin.read()
    except Exception:
        pass
    zeile = ""
    try:
        sys.path.insert(0, "/opt/mgd")
        import mgd_pool_router
        zeile = mgd_pool_router.kurzzeile(24) or ""
    except Exception:
        pass
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": REGEL + (" " + zeile if zeile else "")}}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
