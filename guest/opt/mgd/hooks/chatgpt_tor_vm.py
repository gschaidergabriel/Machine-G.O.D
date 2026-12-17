#!/usr/bin/env python3
"""chatgpt_tor_vm.py (MGD-Gast): Gegenstueck zu Host ~/.claude/hooks/chatgpt_tor.py ("ChatGPT ZUERST"), ohne Host-Werkzeuge.
Der Host-Hook verweist auf `chatgpt status`/Work-Gate und den Skill chatgpt; beides gibt es in der VM nicht (ChatGPT steht hinter dem Omnipool, Adapter am Host).
UserPromptSubmit: eine Zeile (Omnipool = Free-Pool, dahinter ChatGPT/Free-Modelle, zuerst; das Haupt-Modell nur fuer Werkzeuge/Messen/Pruefen/Entscheiden).
PreToolUse: keine Sperre (das Work-Gate liegt am Host, in der VM kann der Chrome-Weg kein ChatGPT-Work anfordern).
Abschalter: ~/.cache/chatgpt-tor/AUS. Fail-open: jeder Fehler = leere Ausgabe, Exit 0."""
import json, os, sys

AUS = os.path.expanduser("~/.cache/chatgpt-tor/AUS")
ZEILE = ("FREE-POOL ZUERST (Omnipool, frei, kein Extrageld; dahinter ChatGPT und Free-Modelle): `python3 /opt/mgd/mgd_omni.py ask \"...\"` -> erst dann das Haupt-Modell "
         "(nur Werkzeuge/Messen/Pruefen/Entscheiden). Free-Ergebnisse sind Vorschlaege: selbst pruefen. Nie Geheimnisse oder Privates Dritter hin.")


def main():
    try:
        d = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        d = {}
    if os.path.exists(AUS):
        return
    ev = d.get("hook_event_name") or ("PreToolUse" if "tool_name" in d else "UserPromptSubmit" if "prompt" in d else "")
    if ev == "UserPromptSubmit":
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": ZEILE}}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
