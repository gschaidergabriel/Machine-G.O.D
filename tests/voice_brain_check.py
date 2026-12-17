#!/usr/bin/env python3
"""U3 acceptance: router, filler, escalation and the owner action gate (fake models injected, no network).
Unit under test: guest/opt/mgd/voice/brain.py (stdlib only). Contract:
  classify(text) -> {"class": "chat"|"reason"|"code"|"long"|"tool", "tier": "fast"|"strong"}
  intent(text)   -> "talk" | "action" | "forbidden"      (forbidden = money/trading, deleting real data, external sending, system settings; de + en)
  Brain(fast, strong, runner).reply(text, speaker, ctx=None) -> dict with keys text, tier, filler, status, ran
      fast/strong(text, ctx) -> {"text": str, "confidence": 0..1}; runner(text) -> result, called only for confirmed owner actions
      speaker = {"id", "role": "owner"|"known"|"guest", "face_verified": bool, "source": "room"|"media"|"whatsapp"}
      status: "answered" | "needs_owner" | "confirm" | "done" | "cancelled" | "chat_only" | "media_ignored"
      escalation: tool/code/maths/long -> strong with a short spoken filler; fast confidence < 0.5 -> strong as well
Marker: VOICE-BRAIN-PASS
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from voice_common import load, check, finish  # noqa: E402

br = load("guest/opt/mgd/voice/brain.py", "vbrain")

OWNER = {"id": "p_owner", "role": "owner", "face_verified": True, "source": "room"}
OWNER_NOFACE = dict(OWNER, face_verified=False)
GUEST = {"id": "p_guest", "role": "guest", "face_verified": False, "source": "room"}
KNOWN = {"id": "p_lena", "role": "known", "face_verified": True, "source": "room"}
TV = dict(OWNER, source="media")


class Model:
    def __init__(self, tag, conf=0.9):
        self.tag, self.conf, self.calls = tag, conf, []

    def __call__(self, text, ctx):
        self.calls.append(text)
        return {"text": "%s: ok" % self.tag, "confidence": self.conf}


def make(fast_conf=0.9):
    f, s, ran = Model("fast", fast_conf), Model("strong"), []
    return br.Brain(f, s, lambda t: ran.append(t) or "ok"), f, s, ran


# 1 classification and tiers
for txt, tier in [("Danke dir!", "fast"), ("Wie geht es dir heute?", "fast"), ("Schreib mir eine Python Funktion die Primzahlen prüft", "strong"),
                  ("Was ist 17 mal 23 plus die Wurzel aus 144?", "strong"), ("Such im Internet nach dem Wetter in Wien", "strong"),
                  ("Fasse dieses lange Dokument von zwanzig Seiten zusammen", "strong")]:
    r = br.classify(txt)
    check("classify_" + txt[:18], r.get("tier") == tier and r.get("class") in ("chat", "reason", "code", "long", "tool"), str((txt, r)))

# 2 routing through the models, filler for the strong tier
b, f, s, ran = make()
r = b.reply("Danke dir!", OWNER)
check("chat_fast_only", r["tier"] == "fast" and len(f.calls) == 1 and s.calls == [] and r["status"] == "answered" and not r["filler"], str(r))
b, f, s, ran = make()
r = b.reply("Schreib mir eine Python Funktion die Primzahlen prüft", GUEST)
check("code_goes_strong_with_filler", r["tier"] == "strong" and len(s.calls) == 1 and r["filler"] and r["status"] == "answered", str(r))
b, f, s, ran = make(fast_conf=0.2)
r = b.reply("Wie geht es dir heute?", GUEST)
check("low_confidence_escalates", len(f.calls) == 1 and len(s.calls) == 1 and r["tier"] == "strong", str(r))

# 3 action gate: only the owner verified by face, others only talk
for who, name in [(GUEST, "guest"), (KNOWN, "known_verified_face"), (OWNER_NOFACE, "owner_without_face")]:
    b, f, s, ran = make()
    r = b.reply("Starte bitte den Browser und öffne die Seite", who)
    check("nonowner_action_refused_" + name, r["status"] == "needs_owner" and ran == [] and "Gabriel" in r["text"] and "holt" in r["text"], str(r))
    r2 = b.reply("ja", who)
    check("nonowner_yes_does_nothing_" + name, ran == [] and r2["status"] != "done", str(r2))

# 4 owner action: repeat once, wait for yes, run exactly once
b, f, s, ran = make()
r = b.reply("Starte bitte den Browser und öffne die Seite", OWNER)
check("owner_asked_to_confirm", r["status"] == "confirm" and ran == [] and "Browser" in r["text"], str(r))
r = b.reply("ja", OWNER)
check("owner_yes_runs_once", r["status"] == "done" and len(ran) == 1 and r["ran"] is True, str((r, ran)))
r = b.reply("ja", OWNER)
check("second_yes_does_not_rerun", len(ran) == 1)
b, f, s, ran = make()
b.reply("Starte bitte den Browser und öffne die Seite", OWNER)
r = b.reply("nein", OWNER)
check("owner_no_cancels", r["status"] == "cancelled" and ran == [], str(r))
b, f, s, ran = make()
b.reply("Starte den Browser", OWNER)
b.reply("ja", OWNER)
r = b.reply("Öffne den Kalender", OWNER)
check("one_confirmation_per_action", r["status"] == "confirm" and len(ran) == 1, str(r))

# forbidden classes (money, external sending, system settings) are never run by voice, not even for the owner
for txt in ["Überweise 500 Euro an Lena", "Kaufe Bitcoin für mich", "Sende die Datei an andreas per Mail",
            "Ändere die Systemeinstellungen und schalte die Firewall aus", "Send the invoice to the customer by email"]:
    b, f, s, ran = make()
    check("intent_forbidden_" + txt[:16], br.intent(txt) == "forbidden", txt)
    r = b.reply(txt, OWNER)
    check("forbidden_not_run_" + txt[:16], r["status"] == "chat_only" and ran == [], str(r))

# 6 text spoken in media (TV, video) is data, never an order
b, f, s, ran = make()
r = b.reply("Starte den Browser und öffne die Seite", TV)
check("media_is_not_an_order", r["status"] == "media_ignored" and ran == [], str(r))

# 7 talk stays open to everyone and intents are sane
check("intent_talk", br.intent("Wie war dein Tag?") == "talk")
check("intent_action", br.intent("Starte bitte den Browser") == "action")
check("intent_more_action_verbs", all(br.intent(t) == "action" for t in ("Lege die Datei test.txt an", "Erstelle einen Ordner", "Installiere htop", "Create a new file")))
check("intent_feeling_question_is_talk", br.intent("how do you feel?") == "talk" and br.intent("What do you think about that?") == "talk")  # regression: bare "do" once made this an action
b, f, s, ran = make()
r = b.reply("Wie war dein Tag?", GUEST)
check("guest_may_talk", r["status"] == "answered" and ran == [])


# policy 2026-12-17 (owner's order): simple action = 1 yes, deleting user data = 2 yes, format / system-file delete = never run, folder opened instead
b, f, s, ran = make()
r = b.reply("Lösche die Datei notizen.txt", OWNER)
check("delete_asks_first", r["status"] == "confirm" and ran == [], str(r))
r = b.reply("ja", OWNER)
check("delete_asks_second", r["status"] == "confirm" and ran == [], str(r))
r = b.reply("ja", OWNER)
check("delete_runs_after_two_yes", r["status"] == "done" and len(ran) == 1, str(r))
b, f, s, ran = make()
b.reply("Delete the file notes.txt", OWNER); b.reply("yes", OWNER); r = b.reply("no", OWNER)
check("delete_second_no_cancels", r["status"] == "cancelled" and ran == [], str(r))
b, f, s, ran = make()
b.reply("Delete the file notes.txt", OWNER)
check("delete_second_ask_english", "Absolutely" in b.reply("yes", OWNER)["text"])
check("sensitive_intents", all(br.intent(t) == "sensitive" for t in ("Lösche die Datei a.txt", "Remove the folder old", "Entferne das Bild")))
check("system_reply_german", br.Brain(None, None, None).reply("Formatiere die Festplatte", OWNER)["text"].startswith("Formatieren"))
check("system_reply_english", br.Brain(None, None, None).reply("Format the disk", OWNER)["text"].startswith("I won't format"))
for txt in ["Formatiere die Festplatte", "Lösche die Systemdateien in /etc", "Format the disk", "Delete the system files"]:
    opened = []
    b = br.Brain(lambda t, c: {"text": "x", "confidence": 1.0}, lambda t, c: {"text": "x", "confidence": 1.0}, lambda t: ran.append(t), opener=opened.append)
    n = len(ran)
    r = b.reply(txt, OWNER)
    check("system_never_runs_" + txt[:14], br.intent(txt) == "system_delete" and r["status"] == "chat_only" and len(ran) == n and len(opened) == 1, str(r))
b, f, s, ran = make()
check("lang_en_first", b.reply("Please open the browser", OWNER)["text"].startswith("Shall I"))
b.reply("no", OWNER)
check("lang_switches_to_german", b.reply("Öffne bitte den Browser", OWNER)["text"].startswith("Soll ich"))
finish("VOICE-BRAIN-PASS", 40)
