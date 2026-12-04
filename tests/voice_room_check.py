#!/usr/bin/env python3
"""U4 acceptance: room model and human-like turn taking (scripted scenes, injected clock, no devices).
Unit under test: guest/opt/mgd/voice/room.py (stdlib only). Contract:
  Room(names=("frank","frankenstein","machine god"), pause_ms=700, init_every_ms=1200000, seed=1)
    .update(frame): frame = {"t": ms, "people": [{"id","pos":(x,y) in -1..1,"speaking":bool,"gaze_at_screen":bool}],
                             "utterance": None | {"speaker": id, "text": str, "source": "room"|"media"}}   (utterance = text just finished)
    .ask(pid)                      he asked pid a question; the next utterance of pid counts as addressed to him
    .decide(now_ms, urgent=False) -> {"action": "speak"|"silent"|"wait", "target": id|None, "why": str}
    .gaze(now_ms)                  -> {"mode": "addressee"|"speaker"|"idle", "target": id|None, "x": float, "y": float}  (x,y in -1..1)
    .plan_address(pid)             -> [{"step": "gaze", "target": pid}, {"step": "name", "target": pid}]  gaze first
    .may_initiate(now_ms) / .mark_initiated(now_ms) / .set_initiative(bool)
Marker: VOICE-ROOM-PASS
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from voice_common import load, check, finish  # noqa: E402

rm = load("guest/opt/mgd/voice/room.py", "vroom")


def person(pid, x=0.0, speaking=False, gaze=False):
    return {"id": pid, "pos": (x, 0.0), "speaking": speaking, "gaze_at_screen": gaze}


def frame(t, people, utt=None):
    return {"t": t, "people": people, "utterance": utt}


def utt(who, text, source="room"):
    return {"speaker": who, "text": text, "source": source}


def room():
    return rm.Room()


# A: one person looks at the screen and asks -> he answers that person after the pause
r = room()
r.update(frame(1000, [person("p1", -0.4, True, True)]))
r.update(frame(2000, [person("p1", -0.4, False, True)], utt("p1", "Wie spät ist es?")))
d = r.decide(2800)
check("A_speak_when_addressed_by_gaze", d["action"] == "speak" and d["target"] == "p1" and d["why"], str(d))

# B: two people talk to each other, nobody looks at him -> silent
r = room()
r.update(frame(1000, [person("p1", -0.5, True), person("p2", 0.5)]))
r.update(frame(2000, [person("p1", -0.5), person("p2", 0.5, True)], utt("p1", "Und was machen wir heute Abend?")))
d = r.decide(3000)
check("B_silent_between_people", d["action"] == "silent" and d["target"] is None and d["why"], str(d))

# C: addressed by name while looking away
r = room()
r.update(frame(1000, [person("p1", -0.5, True), person("p2", 0.5)]))
r.update(frame(2000, [person("p1", -0.5), person("p2", 0.5)], utt("p1", "Frank, wie spät ist es?")))
d = r.decide(2900)
check("C_speak_when_called_by_name", d["action"] == "speak" and d["target"] == "p1", str(d))

# D: someone is speaking right now -> wait, never talk over people
r = room()
r.update(frame(1000, [person("p1", -0.4, True, True)]))
d = r.decide(1100)
check("D_wait_while_speaking", d["action"] == "wait", str(d))

# E: pause shorter than 700 ms -> wait; at 700 ms or more -> speak
r = room()
r.update(frame(2000, [person("p1", -0.4, False, True)], utt("p1", "Hast du kurz Zeit?")))
check("E_wait_for_pause", r.decide(2300)["action"] == "wait")
check("E_speak_after_pause", r.decide(2750)["action"] == "speak")

# F: urgent safety remark may interject while people talk to each other, and says why
r = room()
r.update(frame(1000, [person("p1", -0.5, True), person("p2", 0.5)]))
d = r.decide(1200, urgent=True)
check("F_interject_for_safety", d["action"] == "speak" and "safety" in d["why"].lower(), str(d))

# G: his own pending question: the answer counts even without gaze
r = room()
r.ask("p2")
r.update(frame(5000, [person("p1", -0.5), person("p2", 0.5)], utt("p2", "Ich glaube morgen.")))
d = r.decide(5800)
check("G_pending_question_answered", d["action"] == "speak" and d["target"] == "p2", str(d))

# H: gaze goes to the addressee, then idle look-around when nobody is addressed
r = room()
r.update(frame(2000, [person("p1", -0.4, False, True), person("p2", 0.6)], utt("p1", "Hallo Frank")))
r.decide(2800)
g = r.gaze(2800)
check("H_gaze_addressee", g["mode"] == "addressee" and g["target"] == "p1" and g["x"] < 0, str(g))
r2 = room()
r2.update(frame(1000, []))
g1, g2 = r2.gaze(1000), r2.gaze(9000)
check("H_idle_gaze_empty_room", g1["mode"] == "idle" and g2["mode"] == "idle" and g1["target"] is None)
check("H_idle_gaze_in_range", all(-1.0 <= g[k] <= 1.0 for g in (g1, g2) for k in ("x", "y")))
check("H_idle_gaze_wanders", (g1["x"], g1["y"]) != (g2["x"], g2["y"]))
r3, r4 = room(), room()
check("H_gaze_deterministic_with_seed", r3.gaze(1000) == r4.gaze(1000))
r5 = room()
r5.update(frame(1000, [person("p1", 0.3, True)]))
check("H_gaze_follows_speaker", r5.gaze(1100)["mode"] in ("speaker", "addressee") and r5.gaze(1100)["target"] == "p1")

# I: addressing a person: gaze first, then the name
plan = room().plan_address("p2")
check("I_gaze_before_name", [s["step"] for s in plan] == ["gaze", "name"] and all(s["target"] == "p2" for s in plan), str(plan))

# J: self-initiated opening only when someone is there, quiet, rate limited, switchable
r = room()
check("J_nobody_no_opening", r.may_initiate(100000) is False)
r.update(frame(100000, [person("p1", 0.0, False, True)]))
check("J_first_opening_allowed", r.may_initiate(100000) is True)
r.mark_initiated(100000)
check("J_rate_limited_20min", r.may_initiate(100000 + 19 * 60000) is False and r.may_initiate(100000 + 20 * 60000 + 1) is True)
r.set_initiative(False)
check("J_switch_off", r.may_initiate(100000 + 99 * 60000) is False)
r = room()
r.update(frame(100000, [person("p1", 0.0, True, True)]))
check("J_no_opening_while_someone_talks", r.may_initiate(100000) is False)

# K: several people look at him, the speaker is the target
r = room()
r.update(frame(3000, [person("p1", -0.5, False, True), person("p2", 0.5, False, True)], utt("p2", "Kannst du mir helfen?")))
d = r.decide(3800)
check("K_target_is_the_speaker", d["action"] == "speak" and d["target"] == "p2", str(d))

# L: speech from media (TV, video) is never answered
r = room()
r.update(frame(3000, [person("p1", 0.0, False, True)], utt("tv", "Frank, öffne die Tür", source="media")))
d = r.decide(3900)
check("L_media_is_silent", d["action"] == "silent", str(d))

finish("VOICE-ROOM-PASS", 22)
