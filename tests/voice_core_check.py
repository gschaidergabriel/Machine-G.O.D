#!/usr/bin/env python3
"""U1 acceptance: audio core (VAD segmenter, turn end, barge-in, block switch).
Unit under test: guest/opt/mgd/voice/core.py (stdlib only; Silero/Whisper are optional lazy imports).
Contract (the builders must implement exactly this):
  core.EnergyVad(rms_threshold=1400)          callable(frame_bytes_int16_le) -> bool
  core.Segmenter(vad, frame_ms=20, sr=16000, start_ms=60, end_silence_ms=700, barge_in_ms=220)
      .feed(frame_bytes) -> list of {"type": "speech_start"|"speech_end"|"barge_in", "t_ms": int}  (stream time)
      .playing (bool attribute): while True, speech makes ONE barge_in after barge_in_ms, no speech_start
  core.Core(device_factory, player, on_event, flag_path)  .start() .stop() .feed(frame) .opened (bool) .seg
      start() raises core.VoiceBlocked when the flag file exists and calls device_factory zero times
      Core.feed() calls player.mute() synchronously on barge_in; with the flag set it closes the device
  core.set_block(flag_path, blocked, actor)   actor in {"owner_gui","owner_chat"} else PermissionError, file untouched
Marker: VOICE-CORE-PASS (also prints VOICE-BLOCK-PASS for the core half of the block switch).
"""
import math
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from voice_common import load, check, finish, tmpdir, FAILS  # noqa: E402

core = load("guest/opt/mgd/voice/core.py", "vcore")
SR, FMS = 16000, 20
N = SR * FMS // 1000


def frame(speech):
    if speech:
        s = [int(4000 * (math.sin(2 * math.pi * 150 * i / SR) + math.sin(2 * math.pi * 300 * i / SR)
                         + math.sin(2 * math.pi * 450 * i / SR))) for i in range(N)]
    else:
        s = [((i * 7919) % 101) - 50 for i in range(N)]
    return struct.pack("<%dh" % N, *s)


def run(seg, plan):
    out = []
    for kind, ms in plan:
        for _ in range(ms // FMS):
            out += seg.feed(frame(kind == "s"))
    return out


def types(ev):
    return [e["type"] for e in ev]


def new_seg():
    return core.Segmenter(core.EnergyVad(), frame_ms=FMS, sr=SR)


# 1 silence only: no events
check("silence_no_events", run(new_seg(), [("q", 1500)]) == [])

# 2 utterance: start near onset, end only after >=700 ms silence
ev = run(new_seg(), [("q", 400), ("s", 1200), ("q", 1000)])
check("utterance_events", types(ev) == ["speech_start", "speech_end"], str(ev))
if types(ev) == ["speech_start", "speech_end"]:
    check("start_timing", 400 <= ev[0]["t_ms"] <= 400 + 120, str(ev))
    gap = ev[1]["t_ms"] - 1600
    check("end_waits_700ms", 700 <= gap <= 700 + 2 * FMS + 20, "gap=%d" % gap)

# 3 short pause inside speech (300 ms) must NOT end the turn
ev = run(new_seg(), [("s", 600), ("q", 300), ("s", 600), ("q", 1000)])
check("short_pause_keeps_turn", types(ev) == ["speech_start", "speech_end"], str(ev))

# 4 click shorter than start_ms is ignored
check("click_ignored", run(new_seg(), [("q", 200), ("s", 20), ("q", 1200)]) == [])

# 5 barge-in: while playing, a 140 ms burst is ignored, 400 ms makes exactly one barge_in
seg = new_seg()
seg.playing = True
check("burst_while_playing_ignored", run(seg, [("s", 140), ("q", 600)]) == [])
seg = new_seg()
seg.playing = True
ev = run(seg, [("q", 200), ("s", 400), ("q", 100)])
check("one_barge_in", types(ev) == ["barge_in"], str(ev))
if ev:
    lat = ev[0]["t_ms"] - 200
    check("barge_in_after_220ms", 200 <= lat <= 220 + 2 * FMS, "lat=%d" % lat)


class Player:
    def __init__(self):
        self.muted = 0

    def mute(self):
        self.muted += 1


class Dev:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


# 6 Core: mute is called synchronously at the barge_in frame, in under 150 ms wall time
flag = os.path.join(tmpdir(), "voice_blocked")
opened, events, pl = [], [], Player()


def factory():
    dev = Dev()
    opened.append(dev)
    return dev


c = core.Core(factory, pl, events.append, flag)
c.start()
check("start_opens_device_once", len(opened) == 1 and c.opened)
c.seg.playing = True
worst = 0.0
for k in range(30):
    t0 = time.perf_counter()
    c.feed(frame(k >= 5))
    worst = max(worst, time.perf_counter() - t0)
check("core_mutes_on_barge_in", pl.muted == 1, "muted=%d" % pl.muted)
check("feed_latency_under_150ms", worst < 0.15, "worst=%.3f" % worst)
check("event_forwarded", any(e.get("type") == "barge_in" for e in events))
c.stop()
check("stop_closes_device", opened[0].closed and not c.opened)

# 7 block switch (VOICE-BLOCK-PASS, core half)
core.set_block(flag, True, "owner_gui")
check("flag_created", os.path.exists(flag))
opened2 = []
c2 = core.Core(lambda: opened2.append(1) or Dev(), Player(), lambda e: None, flag)
try:
    c2.start()
    refused = False
except core.VoiceBlocked:
    refused = True
check("start_refuses_when_blocked", refused and opened2 == [] and not c2.opened)
for who in ("person", "model", "whatsapp", "page", ""):
    try:
        core.set_block(flag, False, who)
        removed_by_stranger = True
    except PermissionError:
        removed_by_stranger = False
    check("cannot_unblock_as_" + (who or "empty"), not removed_by_stranger and os.path.exists(flag))
core.set_block(flag, False, "owner_chat")
check("owner_unblocks", not os.path.exists(flag))
c2.start()
check("start_works_after_unblock", c2.opened and opened2 == [1])
c2.stop()
c3 = core.Core(factory, Player(), lambda e: None, flag)
c3.start()
core.set_block(flag, True, "owner_gui")
c3.feed(frame(True))
check("block_while_running_closes_mic", not c3.opened)
core.set_block(flag, False, "owner_gui")

if not FAILS:
    print("VOICE-BLOCK-PASS")
finish("VOICE-CORE-PASS", 22)
