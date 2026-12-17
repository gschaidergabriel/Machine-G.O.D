#!/usr/bin/env python3
"""U13 acceptance (static): the one-button live voice page guest/opt/mgd/voice/page.html. A real browser run is a separate manual step (UNVERIFIED here).
Contract: one file, inline CSS+JS, no external URLs; one big button id="mic" that starts/stops live listening (one click only; the click is the user gesture for the microphone);
getUserMedia + AudioContext, energy VAD in JS (speech start/end with ~500 ms end silence), utterance resampled to 16 kHz mono int16 and POSTed raw to /turn with X-Sample-Rate: 16000;
the reply is decoded from audio_b64 and played; barge-in: while the reply plays and the mic hears speech for ~220 ms the playback stops immediately and listening continues;
a state label (idle, listening, thinking, speaking, blocked); a transcript list showing every heard and spoken sentence; a visible block switch id="block" that POSTs /block with header X-Actor: owner_gui;
polls /state so it shows blocked even when idle; shows a text input id="typed" as fallback posting to /text; when /turn answers 403 it shows 'blocked' and stops the mic.
Marker: VOICE-PAGE-PASS
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from voice_common import ROOT, check, finish  # noqa: E402

p = os.path.join(ROOT, "guest/opt/mgd/voice/page.html")
if not os.path.exists(p):
    print("FAIL missing unit file: guest/opt/mgd/voice/page.html")
    sys.exit(1)
h = open(p, encoding="utf-8").read()
for name, cond in [
    ("button_mic", 'id="mic"' in h), ("block_switch", 'id="block"' in h), ("typed_fallback", 'id="typed"' in h), ("title", "Machine God" in h),
    ("no_external_urls", not re.search(r"https?://(?!127\.0\.0\.1|localhost)", h)), ("no_cdn_scripts", not re.search(r"<script[^>]+src=", h)),
    ("getusermedia", "getUserMedia" in h), ("audiocontext", "AudioContext" in h), ("posts_turn", "/turn" in h and "X-Sample-Rate" in h and "16000" in h),
    ("decodes_reply", "audio_b64" in h and "decodeAudioData" in h), ("typed_posts_text", "/text" in h), ("polls_state", "/state" in h and "setInterval" in h),
    ("block_posts_owner_gui", "/block" in h and "X-Actor" in h and "owner_gui" in h), ("handles_403", "403" in h and "blocked" in h),
    ("barge_in", "barge" in h.lower() and ("220" in h)), ("end_silence_500", "END_SILENCE_MS = 500" in h), ("states_shown", all(s in h for s in ("listening", "thinking", "speaking"))),
    ("confirm_popup", 'id="confirm"' in h and 'id="yes"' in h and 'id="no"' in h and "/confirm" in h and "showAction" in h and "Escape" in h),
    ("confirm_only_by_click", "owner_gui" in h and "answerAction(true)" in h and h.count("answerAction(true)") == 1),
    ("filler_while_thinking", "/filler" in h and "playFiller" in h and "fillerDone" in h),
    ("transcript_list", 'id="log"' in h), ("reduced_motion", "prefers-reduced-motion" in h), ("labelled_button", "aria-label" in h),
]:
    check(name, cond)
finish("VOICE-PAGE-PASS", 23)
