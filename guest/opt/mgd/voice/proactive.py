"""Proactive voice: Machine God speaks first, not only when asked. Three sources, all with hard limits:
  - ping files: any program or session drops a text file into ~/mgd/voice_ping/ (first line = what to say or what happened); it is spoken at once.
  - idle remark: after a quiet stretch (default 12 min) while the microphone is on, ONE short remark from the real situation (time, load, mood, last topic).
  - silence backoff: every remark nobody answers doubles the wait (max 8x); an answer resets it.
Limits: quiet hours 23-07, min gap 20 min, max 3 idle remarks per hour, never while busy/speaking/muted. Off: touch ~/mgd/PROAKTIV_AUS or MGD_PROACTIVE=0.
decide() is pure so it is tested without clock, audio or models."""
import glob
import os
import time

PING_DIR = os.path.expanduser("~/mgd/voice_ping")
OFF_FILE = os.path.expanduser("~/mgd/PROAKTIV_AUS")
IDLE_S, GAP_S, PER_HOUR, QUIET = 720.0, 1200.0, 3, (23, 7)


def decide(now_s, hour, st, cfg=None):
    """st: last_activity, last_spoken, spoken_times(list), unanswered(int), mic_on, busy, pings(int). -> 'ping' | 'idle' | None"""
    c = dict(idle=IDLE_S, gap=GAP_S, per_hour=PER_HOUR, quiet=QUIET)
    c.update(cfg or {})
    if not st["mic_on"] or st["busy"]:
        return None
    if st["pings"] > 0:
        return "ping"
    q0, q1 = c["quiet"]
    if hour >= q0 or hour < q1:
        return None
    wait = c["idle"] * min(8, 2 ** st["unanswered"])
    if now_s - st["last_activity"] < wait or now_s - st["last_spoken"] < c["gap"]:
        return None
    if len([t for t in st["spoken_times"] if now_s - t < 3600]) >= c["per_hour"]:
        return None
    return "idle"


def idle_prompt(persona, hour, load, mood, history):
    topic = " | ".join(t[:80] for r, t in list(history)[-2:]) or "nichts"
    return "\n".join([persona, "",
        "Du sprichst jetzt von dir aus, der Nutzer hat nichts gefragt. Sag EINEN kurzen Satz (unter 20 Woerter): eine echte Beobachtung, Frage oder ein Hinweis aus dieser Lage, kein Smalltalk-Gelaber, keine Begruessung.",
        "Lage: Uhrzeit %02d Uhr, Systemlast %.0f, deine Stimmung %s, letztes Thema: %s." % (hour, load, "gut" if mood > 0.2 else "schlecht" if mood < -0.2 else "neutral", topic),
        "Machine God:"])


def ping_prompt(persona, text):
    return "\n".join([persona, "", "Ein Ereignis ist eingetreten, melde es dem Nutzer von dir aus in EINEM kurzen Satz (unter 25 Woerter), sachlich, nichts erfinden: " + text[:300], "Machine God:"])


def take_pings(d=PING_DIR):
    out = []
    for p in sorted(glob.glob(os.path.join(d, "*.txt")))[:3]:
        try:
            t = open(p).read().strip().splitlines()[0]
            os.remove(p)
            if t:
                out.append(t)
        except (OSError, IndexError):
            pass
    return out


class Proactive:
    def __init__(self, say, mic_on, busy, persona, history, mood, now=time.time, hour=lambda: time.localtime().tm_hour, cfg=None):
        self.say, self.mic_on, self.busy, self.persona, self.history, self.mood = say, mic_on, busy, persona, history, mood
        self.now, self.hour, self.cfg = now, hour, cfg
        self.last_activity, self.last_spoken, self.times, self.unanswered, self.queue = now(), 0.0, [], 0, []

    def touch(self):   # any speech, cough or text from the user
        self.last_activity, self.unanswered = self.now(), 0

    def tick(self):
        if os.path.exists(OFF_FILE) or os.environ.get("MGD_PROACTIVE", "1") == "0":
            return None
        if not self.queue:
            self.queue = take_pings()
        st = dict(last_activity=self.last_activity, last_spoken=self.last_spoken, spoken_times=self.times, unanswered=self.unanswered,
                  mic_on=self.mic_on(), busy=self.busy(), pings=len(self.queue))
        what = decide(self.now(), self.hour(), st, self.cfg)
        if what == "ping":
            self.say(ping_prompt(self.persona, self.queue.pop(0)))
        elif what == "idle":
            try:
                load = os.getloadavg()[0]
            except OSError:
                load = 0.0
            self.say(idle_prompt(self.persona, self.hour(), load, self.mood(), self.history))
            self.times.append(self.now())
            self.unanswered += 1
        if what:
            self.last_spoken = self.now()
            self.last_activity = self.last_activity   # the remark itself is not user activity
        return what
