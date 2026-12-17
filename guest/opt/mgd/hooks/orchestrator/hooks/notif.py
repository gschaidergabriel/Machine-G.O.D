#!/usr/bin/env python3
# MGD port of ~/.claude/orchestrator/hooks/notif.py (72h EINS2)
"""UserPromptSubmit: <task-notification>-Bloecke -> Ledger; Limit-Erkennung; WIEDERANLAUF-Block bei 'usage limit has reset'.
Fuer normale Nutzer-Prompts: keine Ausgabe."""
import os as _mo, sys as _ms; _ms.path.insert(0, _mo.environ.get("MGD_HOOKS_DIR", "/opt/mgd/hooks")); import mgd_hookenv  # noqa: E402,F401  (MGD port)
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
import ledger as L


def wiederanlauf_block(con):
    rows = L.unterbrochene(con)
    if not rows:
        return ("WIEDERANLAUF (Ledger): Das Limit ist zurueckgesetzt. Laut Ledger ist KEIN Agent unterbrochen. "
                "Pruefe kurz `agenten status`; setze nur die unterbrochene Hauptarbeit fort, sonst nichts.")
    z = ["WIEDERANLAUF (Ledger): Das Limit ist zurueckgesetzt. Unterbrochene Agents:"]
    for r in rows:
        z.append(f"- {r['name'] or r['id']} (Id {r['id']}, autorun={r['autorun']}): {L.fortschritt_text(r)}")
    z.append("Starte jetzt jeden Agent mit autorun=ja ODER (in interaktiver Sitzung) jeden unterbrochenen Agent per "
             "SendMessage-Resume fort (Fallback: neuer Agent mit dem Prompt aus `agenten wiederanlauf <id>`), "
             "ohne dass Andreas fragen muss. Nichts erneut erledigen, was Bericht/Stand schon enthaelt. "
             "Neue Agents mit [LEDGER name=.. autorun=.. bericht=..]-Kopfzeile starten.")
    return "\n".join(z)


def lauf(d):
    prompt = d.get("prompt") or ""
    if not isinstance(prompt, str) or not prompt:
        return
    ausgabe = None
    con = L.db()
    with con:
        for n in L.parse_benachrichtigungen(prompt):
            aid = n["task_id"]
            row = con.execute("SELECT * FROM agent WHERE id=?", (aid,)).fetchone() if aid else None
            if not row:
                L.log(f"notif: unbekannte task-id {aid!r} (kein Agent im Ledger) status={n['status']}")
                continue
            text = (n["result"] or n["summary"] or "")
            gesamt = (n["summary"] + "\n" + n["result"])
            st = n["status"]
            if st == "completed":
                if L.ist_limit_text(gesamt, kurz_nur=True):
                    st = "limit"
                else:
                    L.setze_status(con, aid, "fertig", letzter_stand=text[:4000], fehler_art=None,
                                   **({"ausgabe_datei": n["output_file"]} if n["output_file"] and not row["ausgabe_datei"] else {}))
                    L.event(con, aid, "fertig", L.kurz(n["summary"] or text, 300))
            if st in ("failed", "error", "limit") or (st not in ("completed",) and L.ist_limit_text(gesamt)):
                if L.ist_limit_text(gesamt) or st == "limit":
                    reset = L.parse_reset(gesamt)
                    L.setze_status(con, aid, "unterbrochen", fehler_art="rate_limit", reset_zeit=reset,
                                   letzter_stand=(row["letzter_stand"] or text)[:4000])
                    L.limit_eintragen(con, gesamt, reset)
                    L.event(con, aid, "unterbrochen", f"Limit; Reset {reset}; {L.kurz(gesamt, 200)}")
                else:
                    L.setze_status(con, aid, "fehler", fehler_art="fehler", letzter_stand=text[:4000])
                    L.event(con, aid, "fehler", L.kurz(gesamt, 300))
            elif st in ("killed", "stopped", "cancelled", "canceled"):
                L.setze_status(con, aid, "unterbrochen", fehler_art=st, letzter_stand=(row["letzter_stand"] or text)[:4000])
                L.event(con, aid, "unterbrochen", st)
            elif st not in ("completed",):
                L.event(con, aid, "notif-" + (st or "?"), L.kurz(gesamt, 200))
            L.aktualisiere_fortschritt(con, aid)
            L.log(f"notif: {aid} status={n['status']}")
        if L.RESET_FERTIG_RE.search(prompt):
            ausgabe = wiederanlauf_block(con)
            L.log("notif: Limit-Reset erkannt -> Wiederanlauf-Block")
    if ausgabe:
        print(L.kontext_json("UserPromptSubmit", ausgabe))


if __name__ == "__main__":
    L.hook_main("notif", lauf)
