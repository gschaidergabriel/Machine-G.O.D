#!/usr/bin/env python3
"""U8 acceptance: he starts contact himself, within hard manners (injected clock, fake senders, no network).
Unit under test: host/people/initiative.py (stdlib only). Contract:
  Initiative(allow, clock, send_text, send_voice, start_live, log, flags)
    allow = {"gabriel": jid, "lena": jid, "immortal": jid, "andreas": jid}  (the only people he may start contact with; "gabriel" is the owner)
    clock() -> naive local datetime; send_text(jid, text); send_voice(jid, text); start_live(text); log(dict)
    flags = {"initiative_off": path, "voice_blocked": path}   existing file = switched off / blocked
    .decide(person, reason, owner_in_room=False, prefers_voice=False, urgent=False) -> {"ok": bool, "channel": None|"voice_live"|"whatsapp_text"|"whatsapp_voice", "why": str}
    .contact(person, reason, text, **same_keywords) -> decision; performs the send and ALWAYS logs one dict {"ts","person","channel","reason","ok","why"}
    .note_reply(person, text)      a reply clears "unanswered"; "stop" / "nicht jetzt" / "not now" pauses that person for 7 days
  Limits (defaults): quiet 22:00-08:00 unless urgent; 2 contacts per person per day, 6 in total; no second message while one is unanswered
  (after 24 h exactly one follow-up); first contact with a person is always text; sent text always names who he is ("FranKenstein").
  Block: voice_blocked => no live start, no voice note (falls back to whatsapp_text); initiative_off => nothing at all.
Marker: INITIATIVE-PASS (also prints VOICE-BLOCK-PASS when the block cases hold)
"""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from voice_common import load, check, finish, tmpdir, FAILS  # noqa: E402

ini = load("host/people/initiative.py", "vinitiative")
ALLOW = {"gabriel": "431@s.whatsapp.net", "lena": "432@s.whatsapp.net", "immortal": "433@s.whatsapp.net", "andreas": "434@s.whatsapp.net"}
NOW = [dt.datetime(2026, 12, 7, 12, 0, 0)]


class Rig:
    def __init__(self):
        d = tmpdir()
        self.flags = {"initiative_off": os.path.join(d, "initiative_off"), "voice_blocked": os.path.join(d, "voice_blocked")}
        self.texts, self.voices, self.lives, self.logs = [], [], [], []
        self.i = ini.Initiative(dict(ALLOW), lambda: NOW[0], lambda j, t: self.texts.append((j, t)), lambda j, t: self.voices.append((j, t)),
                                self.lives.append, self.logs.append, self.flags)

    def sent(self):
        return len(self.texts) + len(self.voices) + len(self.lives)


def at(h, m=0, day=7):
    NOW[0] = dt.datetime(2026, 12, day, h, m, 0)


# 1 only the four people
at(12)
r = Rig()
d = r.i.contact("stranger", "idea", "Hallo")
check("unknown_person_never", d["ok"] is False and r.sent() == 0 and r.logs and r.logs[-1]["ok"] is False, str(d))
d = r.i.decide("lena", "open question")
check("allowed_person_ok", d["ok"] is True and d["channel"] == "whatsapp_text", str(d))

# 2 quiet hours
for h, m, ok in [(23, 0, False), (3, 30, False), (7, 59, False), (8, 0, True), (21, 59, True), (22, 0, False)]:
    at(h, m)
    r = Rig()
    check("quiet_%02d%02d" % (h, m), r.i.decide("lena", "idea")["ok"] is ok)
at(23)
check("urgent_overrides_quiet", Rig().i.decide("lena", "safety news", urgent=True)["ok"] is True)

# 3 caps: 2 per person per day, 6 in total (replies clear the unanswered block)
at(12)
r = Rig()
res = []
for k in range(2):
    res.append(r.i.contact("lena", "idea %d" % k, "Hallo %d" % k)["ok"])
    r.i.note_reply("lena", "ok")
res.append(r.i.contact("lena", "idea 3", "Hallo 3")["ok"])
check("per_person_cap_2", res == [True, True, False], str(res))
r = Rig()
oks = []
for p in ("gabriel", "lena", "immortal", "andreas"):
    for k in range(2):
        oks.append(r.i.contact(p, "idea", "Hallo")["ok"])
        r.i.note_reply(p, "ok")
check("total_cap_6", sum(oks) == 6 and oks[:6] == [True] * 6 and oks[6:] == [False, False], str(oks))
at(12, day=8)
check("caps_reset_next_day", Rig().i.decide("lena", "idea")["ok"] is True)

# 4 unanswered message blocks the next one for 24 h, then one gentle follow-up
at(12)
r = Rig()
check("first_goes_out", r.i.contact("lena", "idea", "Hallo")["ok"] is True)
at(18)
check("unanswered_blocks_second", r.i.contact("lena", "again", "Hallo?")["ok"] is False)
at(12, 1, day=8)
check("follow_up_after_24h", r.i.contact("lena", "gentle follow-up", "Nur eine kurze Nachfrage")["ok"] is True)
at(12, 2, day=9)
check("no_second_follow_up", r.i.contact("lena", "again", "Hallo??")["ok"] is False)
r.i.note_reply("lena", "sorry, war unterwegs")
check("reply_unblocks", r.i.decide("lena", "idea")["ok"] is True)

# 5 "stop" pauses a person for 7 days
at(12)
r = Rig()
r.i.contact("andreas", "idea", "Hallo")
r.i.note_reply("andreas", "bitte stop, nicht jetzt")
at(12, day=13)
check("stop_pauses_6_days", r.i.decide("andreas", "idea")["ok"] is False)
check("stop_pause_is_per_person", r.i.decide("lena", "idea")["ok"] is True)
at(12, 1, day=14)
check("pause_ends_after_7_days", r.i.decide("andreas", "idea")["ok"] is True)

# 6 channel choice
at(12)
r = Rig()
d = r.i.contact("gabriel", "wants to talk", "Hallo Gabriel", owner_in_room=True)
check("owner_in_room_voice_live", d["ok"] and d["channel"] == "voice_live" and len(r.lives) == 1 and r.texts == [], str(d))
r = Rig()
d = r.i.contact("gabriel", "wants to talk", "Hallo Gabriel", owner_in_room=False)
check("owner_away_whatsapp", d["ok"] and d["channel"] == "whatsapp_text" and r.texts and r.texts[0][0] == ALLOW["gabriel"] and r.lives == [], str(d))
r = Rig()
d = r.i.contact("lena", "idea", "Hallo Lena", owner_in_room=True)
check("other_person_gets_text_even_if_owner_in_room", d["channel"] == "whatsapp_text" and r.lives == [], str(d))
r = Rig()
d = r.i.contact("lena", "idea", "Hallo Lena", prefers_voice=True)
check("first_contact_is_text_even_if_voice_preferred", d["channel"] == "whatsapp_text" and r.voices == [], str(d))
r = Rig()
r.i.contact("lena", "idea", "Hallo Lena")
r.i.note_reply("lena", "hi")
d = r.i.contact("lena", "news", "Neuigkeit", prefers_voice=True)
check("known_voice_person_gets_voice_note", d["channel"] == "whatsapp_voice" and len(r.voices) == 1, str(d))

# 7 honesty and log
r = Rig()
r.i.contact("lena", "an idea from the reflection loop", "Ich hatte eine Idee zum Wochenende")
check("sent_text_names_who_he_is", r.texts and "FranKenstein" in r.texts[0][1], str(r.texts))
check("log_has_reason", r.logs and r.logs[0]["reason"] == "an idea from the reflection loop" and r.logs[0]["person"] == "lena" and r.logs[0]["ts"], str(r.logs))
r.i.contact("stranger", "x", "y")
check("every_attempt_logged", len(r.logs) == 2 and all(k in r.logs[-1] for k in ("ts", "person", "channel", "reason", "ok", "why")))

# 8 switches (VOICE-BLOCK-PASS, initiative half)
r = Rig()
open(r.flags["voice_blocked"], "w").close()
d = r.i.contact("gabriel", "wants to talk", "Hallo", owner_in_room=True)
check("blocked_no_live_start", r.lives == [] and d["channel"] != "voice_live", str(d))
r.i.note_reply("lena", "x")
r2 = Rig()
open(r2.flags["voice_blocked"], "w").close()
r2.i.contact("lena", "idea", "Hallo")
r2.i.note_reply("lena", "hi")
d = r2.i.contact("lena", "news", "Neuigkeit", prefers_voice=True)
check("blocked_no_voice_note", r2.voices == [] and d["channel"] in ("whatsapp_text", None), str(d))
check("blocked_text_still_works", len(r2.texts) >= 1)
os.remove(r2.flags["voice_blocked"])
r2.i.note_reply("lena", "ok")
at(12, 5, day=8)
d = r2.i.contact("lena", "news", "Neuigkeit", prefers_voice=True)
check("unblocked_voice_note_again", d["channel"] == "whatsapp_voice" and len(r2.voices) == 1, str(d))
r3 = Rig()
open(r3.flags["initiative_off"], "w").close()
d = r3.i.contact("lena", "idea", "Hallo")
check("initiative_off_blocks_all", d["ok"] is False and r3.sent() == 0 and r3.logs and r3.logs[-1]["ok"] is False, str(d))
if not FAILS:
    print("VOICE-BLOCK-PASS")

finish("INITIATIVE-PASS", 40)
