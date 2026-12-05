"""Initiative: he starts contact himself, within hard manners (injected clock, fake senders, no network).

Initiative(allow, clock, send_text, send_voice, start_live, log, flags)
  allow = {"gabriel": jid, "lena": jid, "immortal": jid, "andreas": jid}
  clock() -> naive local datetime
  send_text(jid, text); send_voice(jid, text); start_live(text)
  log(dict)
  flags = {"initiative_off": path, "voice_blocked": path}  existing file = switched off / blocked

  .decide(person, reason, owner_in_room=False, prefers_voice=False, urgent=False) -> {"ok": bool, "channel": None|"voice_live"|"whatsapp_text"|"whatsapp_voice", "why": str}
  .contact(person, reason, text, **same_keywords) -> decision; performs the send and ALWAYS logs one dict {"ts","person","channel","reason","ok","why"}
  .note_reply(person, text)      a reply clears "unanswered"; "stop" / "nicht jetzt" / "not now" pauses that person for 7 days

Limits (defaults): quiet 22:00-08:00 unless urgent; 2 contacts per person per day, 6 in total; no second message while one is unanswered (after 24 h exactly one follow-up); first contact with a person is always text; sent text always names who he is ("FranKenstein").
Block: voice_blocked => no live start, no voice note (falls back to whatsapp_text); initiative_off => nothing at all.
"""
import datetime as dt
import os


class Initiative:
    def __init__(self, allow, clock, send_text, send_voice, start_live, log, flags):
        self.allow = allow
        self.clock = clock
        self.send_text = send_text
        self.send_voice = send_voice
        self.start_live = start_live
        self.log = log
        self.flags = flags

        self._contacts_today = {}  # person -> count
        self._total_today = 0
        self._last_contact_day = None
        self._unanswered = {}  # person -> (ts, followup_sent)
        self._replied = set()  # people who have replied
        self._paused = {}  # person -> pause_until (datetime)

    def _now(self):
        return self.clock()

    def _check_day_reset(self):
        now = self._now()
        today = now.date()
        if self._last_contact_day != today:
            self._contacts_today = {}
            self._total_today = 0
            self._last_contact_day = today

    def _is_quiet(self, now):
        return now.hour >= 22 or now.hour < 8

    def _is_paused(self, person, now):
        if person in self._paused:
            if now < self._paused[person]:
                return True
            else:
                del self._paused[person]
        return False

    def _check_switches(self):
        if os.path.exists(self.flags.get("initiative_off", "")):
            return "initiative_off"
        if os.path.exists(self.flags.get("voice_blocked", "")):
            return "voice_blocked"
        return None

    def _can_contact_person(self, person, now):
        if person not in self.allow:
            return False, "unknown person"
        if self._is_paused(person, now):
            return False, "paused"
        self._check_day_reset()
        if self._contacts_today.get(person, 0) >= 2:
            return False, "per_person_cap"
        if self._total_today >= 6:
            return False, "total_cap"
        if person in self._unanswered:
            ts, followup_sent = self._unanswered[person]
            if (now - ts).total_seconds() < 24 * 3600:
                return False, "unanswered"
            if followup_sent:
                return False, "followup_sent"
        return True, ""

    def _choose_channel(self, person, owner_in_room, prefers_voice, voice_blocked):
        if person == "gabriel" and owner_in_room and not voice_blocked:
            return "voice_live"
        if person in self._replied and prefers_voice and not voice_blocked:
            return "whatsapp_voice"
        return "whatsapp_text"

    def _send(self, channel, jid, text):
        if channel == "whatsapp_text":
            self.send_text(jid, text)
        elif channel == "whatsapp_voice":
            self.send_voice(jid, text)
        elif channel == "voice_live":
            self.start_live(text)

    def _make_log(self, person, channel, reason, ok, why):
        return {
            "ts": self._now().isoformat(),
            "person": person,
            "channel": channel,
            "reason": reason,
            "ok": ok,
            "why": why,
        }

    def decide(self, person, reason, owner_in_room=False, prefers_voice=False, urgent=False):
        now = self._now()

        switch = self._check_switches()
        if switch == "initiative_off":
            log_entry = self._make_log(person, None, reason, False, "initiative_off")
            self.log(log_entry)
            return {"ok": False, "channel": None, "why": "initiative_off"}

        voice_blocked = switch == "voice_blocked"

        can, why = self._can_contact_person(person, now)
        if not can:
            log_entry = self._make_log(person, None, reason, False, why)
            self.log(log_entry)
            return {"ok": False, "channel": None, "why": why}

        if self._is_quiet(now) and not urgent:
            log_entry = self._make_log(person, None, reason, False, "quiet_hours")
            self.log(log_entry)
            return {"ok": False, "channel": None, "why": "quiet_hours"}

        channel = self._choose_channel(person, owner_in_room, prefers_voice, voice_blocked)
        return {"ok": True, "channel": channel, "why": "ok"}

    def contact(self, person, reason, text, owner_in_room=False, prefers_voice=False, urgent=False):
        decision = self.decide(person, reason, owner_in_room, prefers_voice, urgent)

        if not decision["ok"]:
            return decision

        channel = decision["channel"]
        jid = self.allow[person]

        # A voice note needs a person who has replied before; the first message is text
        if channel == "whatsapp_voice" and person not in self._replied:
            channel = "whatsapp_text"

        # Ensure text names who he is
        if channel == "whatsapp_text" and "FranKenstein" not in text:
            text = f"FranKenstein: {text}"

        self._send(channel, jid, text)

        # Update tracking
        now = self._now()
        self._check_day_reset()
        self._contacts_today[person] = self._contacts_today.get(person, 0) + 1
        self._total_today += 1
        self._unanswered[person] = (now, person in self._unanswered)  # a send while still unanswered is the one follow-up

        log_entry = self._make_log(person, channel, reason, True, "ok")
        self.log(log_entry)

        return decision

    def note_reply(self, person, text):
        now = self._now()
        text_lower = text.lower().strip()

        if any(w in text_lower for w in ("stop", "nicht jetzt", "not now")):
            self._paused[person] = now + dt.timedelta(days=7)
            self._unanswered.pop(person, None)
        else:
            self._replied.add(person)
            if person in self._unanswered:
                del self._unanswered[person]
