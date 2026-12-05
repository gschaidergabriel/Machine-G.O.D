#!/usr/bin/env python3
"""U16 acceptance: the server-side microphone (browser says "permission denied" -> the server listens with arecord itself).
Run with the voice venv: ~/omega-voice/venv/bin/python tests/voice_servermic_check.py
Units: guest/opt/mgd/voice/servermic.py (Segmenter, ServerMic) and server.py (routes POST /servermic, GET /events, mic_factory).
  Segmenter().feed(int16_bytes_chunk) -> None, or the finished utterance (int16 bytes) after speech then 700 ms of silence (600 ms noise calibration first)
  ServerMic(on_utterance, cmd=[...]).start()/.stop()/.mute(seconds)/.running: reads raw 16 kHz int16 from the command's stdout in 20 ms chunks; muted = nothing is heard
  server: POST /servermic {"on": bool} needs Host 127.0.0.1 + X-Actor owner_gui (else 403), 403 while blocked; GET /events -> {"events": [turn json], "servermic": bool} and drains;
          an utterance from the mic runs stt -> brain -> tts like /turn and lands in /events; blocking stops the mic and drops utterances
Marker: VOICE-SERVERMIC-PASS
"""
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from voice_common import load, check, finish, tmpdir  # noqa: E402

import numpy as np  # noqa: E402

sm = load("guest/opt/mgd/voice/servermic.py", "vsmic")
sv = load("guest/opt/mgd/voice/server.py", "vsrv2")


def chunks(level, seconds, tone=False):
    n = int(sm.RATE * seconds / 320) * 320
    t = np.arange(n) / sm.RATE
    x = (level * np.sin(2 * np.pi * 220 * t) if tone else level * np.random.default_rng(1).standard_normal(n)) * 32767
    b = x.astype("<i2").tobytes()
    return [b[i:i + sm.CHUNK] for i in range(0, len(b), sm.CHUNK)]


seg, out = sm.Segmenter(), []
for c in chunks(0.001, 1.0) + chunks(0.2, 1.0, True) + chunks(0.001, 1.0):
    r = seg.feed(c)
    if r:
        out.append(r)
check("segmenter_one_utterance", len(out) == 1, str(len(out)))
sec = len(out[0]) / 2 / sm.RATE if out else 0
check("segmenter_length_plausible", 1.0 <= sec <= 1.6, "%.2fs" % sec)
seg2, n = sm.Segmenter(), 0
for c in chunks(0.001, 5.0):
    n += seg2.feed(c) is not None
check("segmenter_noise_alone_is_nothing", n == 0)
seg3, got = sm.Segmenter(), 0
for c in chunks(0.001, 1.0) + chunks(0.2, 0.08, True) + chunks(0.001, 1.5):
    got += seg3.feed(c) is not None
check("segmenter_ignores_80ms_click", got == 0)

feed = "import sys,numpy as np;sys.stdout.buffer.write(np.zeros(16000,'<i2').tobytes());sys.stdout.buffer.write((0.3*32767*np.sin(np.arange(16000)*0.0863)).astype('<i2').tobytes());sys.stdout.buffer.write(np.zeros(32000,'<i2').tobytes());sys.stdout.flush();import time;time.sleep(30)"
heard = []
mic = sm.ServerMic(heard.append, cmd=[sys.executable, "-c", feed])
mic.start()
t0 = time.time()
while not heard and time.time() - t0 < 12:
    time.sleep(0.1)
mic.stop()
check("mic_hears_utterance_from_command", len(heard) == 1, str(len(heard)))
muted = []
m2 = sm.ServerMic(muted.append, cmd=[sys.executable, "-c", feed])
m2.mute(10)
m2.start()
time.sleep(5)
m2.stop()
check("mic_muted_hears_nothing", muted == [])
check("mic_stop_ends_loop", not mic.running)

d = tmpdir()
flag = os.path.join(d, "voice_blocked")
holder = {}


class FakeMic:
    running = False

    def __init__(self, cb):
        holder["cb"] = cb
        self.muted = 0

    def start(self):
        self.running = True

    def stop(self):
        self.running = False

    def mute(self, s):
        self.muted = s


srv = sv.make_server(0, lambda pcm, sr: "hallo" if len(pcm) > 100 else "", lambda t, s: {"reply": "Hi Immortal", "status": "answered"}, lambda t: (b"RIFF" + b"0" * 44100, []), flag, mic_factory=FakeMic)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = "http://127.0.0.1:%d" % srv.server_address[1]


def call(path, body=None, headers=None):
    req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(), headers=dict({"Content-Type": "application/json"}, **(headers or {})))
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {}


OWN = {"X-Actor": "owner_gui"}
check("servermic_needs_owner_header", call("/servermic", {"on": True})[0] == 403 and not srv._mic.running)
check("servermic_on", call("/servermic", {"on": True}, OWN) == (200, {"servermic": True}) and srv._mic.running)
check("events_empty_and_status", call("/events") == (200, {"events": [], "servermic": True}))
holder["cb"](b"\x01\x00" * 4000)
code, ev = call("/events")
check("utterance_becomes_event", code == 200 and len(ev["events"]) == 1 and ev["events"][0]["heard"] == "hallo" and ev["events"][0]["reply"] == "Hi Immortal" and ev["events"][0]["audio_b64"])
check("mic_muted_while_reply_plays", srv._mic.muted > 2.5)
check("events_drained", call("/events")[1]["events"] == [])
holder["cb"](b"")
check("silence_makes_no_event", call("/events")[1]["events"] == [])
open(flag, "w").close()
holder["cb"](b"\x01\x00" * 4000)
check("blocked_drops_utterance", call("/events")[1]["events"] == [])
check("blocked_refuses_servermic", call("/servermic", {"on": True}, OWN)[0] == 403)
os.remove(flag)
check("servermic_off", call("/servermic", {"on": False}, OWN) == (200, {"servermic": False}) and not srv._mic.running)
call("/servermic", {"on": True}, OWN)
call("/block", {"blocked": True}, OWN)
check("block_switch_stops_mic", not srv._mic.running)
srv2 = sv.make_server(0, lambda p, s: "", lambda t, s: {}, lambda t: (b"", []), flag + "2")
threading.Thread(target=srv2.serve_forever, daemon=True).start()
base = "http://127.0.0.1:%d" % srv2.server_address[1]
check("no_mic_factory_no_route", call("/servermic", {"on": True}, OWN)[0] == 404)
finish("VOICE-SERVERMIC-PASS", 17)
