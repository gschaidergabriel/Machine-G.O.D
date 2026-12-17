#!/usr/bin/env python3
"""U14 acceptance: the real-model glue of the live voice server, pure parts only (models are loaded lazily; this check loads none).
Run with the voice venv: ~/omega-voice/venv/bin/python tests/voice_run_check.py
Unit under test: guest/opt/mgd/voice/run_server.py. Contract (importing it must NOT load any model or start any server):
  pcm16_to_float(pcm_bytes) -> numpy float32 in [-1,1]
  wav_bytes(x, sr) -> bytes of a valid mono 16-bit WAV (stdlib `wave` can read it back with the same sr and length)
  viseme_track(x, sr, fps=25) -> list of {"t": seconds, "v": one of rest/closed/open/wide/round}; silence -> all "rest"; loud frames -> "open"/"wide"/"round"; t increasing
  clean_reply(raw, max_sentences=2) -> str: strips markdown (*, #, backticks), quotes and a leading speaker label like "Antwort:", keeps at most max_sentences sentences, never empty for non-empty input
  build_prompt(user_text, speaker, history) -> str containing the German persona line (the words "Machine God" and "kurz"), the last <= 6 history turns and the user text
  default_speaker() -> {"id","role":"guest","face_verified":False,"source":"room"}   (no face verification is available here, so actions stay refused)
  split_marked(text) -> [(profile, sentence)]: a leading [marker] of each sentence is always removed (never spoken), no marker = "normal"
  ActionGate(clock, ttl, makeid): propose(text) -> id, take(id) -> the text once, None when unknown, used or older than ttl (a spoken action runs only after the owner's click)
  GateCache(fetch, ttl, clock): .wrap(prompt) puts the cached smallH context block in front (bare prompt until the first fetch), refresh keeps the old block when fetch fails
  RUN_FLAG default path ends with "mgd/voice_blocked"
Marker: VOICE-RUN-PASS
"""
import io
import os
import sys
import wave

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from voice_common import load, check, finish  # noqa: E402

try:
    import numpy as np
except ImportError as e:
    print("FAIL numpy missing:", e)
    sys.exit(1)
rs = load("guest/opt/mgd/voice/run_server.py", "vrun")
x = rs.pcm16_to_float(np.array([0, 16384, -16384, 32767], dtype="<i2").tobytes())
check("pcm_to_float", x.dtype == np.float32 and abs(x[1] - 0.5) < 1e-3 and abs(x[2] + 0.5) < 1e-3 and x.max() <= 1.0)
sr = 22050
sig = (0.5 * np.sin(2 * np.pi * 220 * np.arange(sr) / sr)).astype(np.float32)
w = rs.wav_bytes(sig, sr)
with wave.open(io.BytesIO(w)) as f:
    check("wav_valid", f.getframerate() == sr and f.getnchannels() == 1 and f.getsampwidth() == 2 and f.getnframes() == len(sig))
tr = rs.viseme_track(np.zeros(sr, dtype=np.float32), sr)
check("silence_is_rest", tr and all(v["v"] == "rest" for v in tr) and all(a["t"] < b["t"] for a, b in zip(tr, tr[1:])))
tl = rs.viseme_track(sig, sr)
check("loud_opens_mouth", sum(v["v"] != "rest" for v in tl) > 0.7 * len(tl) and {v["v"] for v in tl} <= {"rest", "closed", "open", "wide", "round"})
check("viseme_rate", 20 <= len(tl) <= 30)
c = rs.clean_reply('**Antwort:** "Mir geht es gut, danke. Und dir? Ich hoffe auch gut." `x`')
check("clean_strips_markup", "*" not in c and "`" not in c and not c.startswith("Antwort") and not c.startswith('"'), c)
check("clean_two_sentences", c.count("?") + c.count(".") <= 2, c)
check("clean_never_empty", rs.clean_reply("ok") == "ok" and rs.clean_reply("**Hallo**") == "Hallo")
p = rs.build_prompt("wie spät ist es", rs.default_speaker(), [("user", "hi"), ("assistant", "hallo")] * 6)
check("prompt_parts", "Machine God" in p and "kurz" in p and "wie spät ist es" in p and p.count("hallo") <= 6, p[:200])
sp = rs.default_speaker()
check("default_speaker_is_guest", sp["role"] == "guest" and sp["face_verified"] is False and sp["source"] == "room")
check("flag_path", rs.RUN_FLAG.replace("\\", "/").endswith("mgd/voice_blocked"))
sm = rs.split_marked("[wuetend] Das reicht jetzt. Ganz normal danach. [unbekannt] Noch ein Satz.")
check("marker_never_spoken", [t for _, t in sm] == ["Das reicht jetzt.", "Ganz normal danach.", "Noch ein Satz."] and not any("[" in t for _, t in sm), str(sm))
check("marker_profiles", [p for p, _ in sm] == ["wuetend", "normal", "unbekannt"], str(sm))
clk = [100.0]
g = rs.ActionGate(clock=lambda: clk[0], ttl=60.0, makeid=iter(["a1", "a2", "a3"]).__next__)
i1 = g.propose("Öffne den Browser")
check("gate_take_once", g.take(i1) == "Öffne den Browser" and g.take(i1) is None)
check("gate_unknown_id", g.take("nope") is None)
i2 = g.propose("Starte das Skript")
clk[0] += 61
check("gate_expires", g.take(i2) is None)
i3 = g.propose("x")
clk[0] += 30
check("gate_valid_inside_ttl", g.take(i3) == "x")
gclk = [0.0]
calls = []
gc = rs.GateCache(lambda: calls.append(1) or "<FRANK-CONTEXT>ctx</FRANK-CONTEXT>", ttl=90.0, clock=lambda: gclk[0])
check("gate_cache_bare_before_first_fetch", rs.GateCache(lambda: "").wrap("Hallo") == "Hallo" and gc.block == "")
gc.refresh()
check("gate_cache_wraps_prompt", gc.wrap("Hallo").startswith("<FRANK-CONTEXT>ctx</FRANK-CONTEXT>") and gc.wrap("Hallo").endswith("TASK:\nHallo"))
n0 = len(calls); gc.context(); gclk[0] = 10.0; gc.context()
check("gate_cache_no_refetch_inside_ttl", len(calls) == n0)
gc2 = rs.GateCache(lambda: (_ for _ in ()).throw(RuntimeError("down")), ttl=1.0, clock=lambda: 0.0)
gc2.block, gc2.stamp = "OLD", -5.0
gc2.refresh()
check("gate_cache_keeps_old_block_on_error", gc2.block == "OLD")
finish("VOICE-RUN-PASS", 21)
