# Live voice: status (2026-12-05, written by the voice-build session)

Source of truth for the design: `docs/VOICE-DESIGN.md` (audited today, wrong claims fixed in place). This file says what exists,
what each build run returned, what was measured, what is still unverified, and what the GUI session has to wire.

## 1. What exists in the repo

| Path | What | State |
|---|---|---|
| `docs/VOICE-DESIGN.md` | design, sections 1 to 16, audited: sections 1, 3, 5, 6, 11, 12, 13 corrected | committed |
| `tests/voice_common.py` | shared helper of the eight checks | committed |
| `tests/voice_{core,speak,brain,room,face,reflect,people,initiative}_check.py` | fixed acceptance checks U1 to U8, written first, all failed with "missing unit file" before the builds | committed (58ced35) |
| `tests/voice_bench.py` | latency bench to rerun on an idle machine | committed |
| `guest/opt/mgd/voice/*.py`, `host/people/*.py`, `assets/face.js`, `face.css` | the units themselves | see section 2 (built by `frank-team`, applied only after a PASS FRESH verdict) |

Run the checks: `python3 tests/voice_core_check.py` (and brain, room, face, reflect, people, initiative);
`~/omega-voice/venv/bin/python tests/voice_speak_check.py` (needs numpy and pyworld, only that venv has them).

## 2. Build runs and verdicts

RUNS_TABLE

## 3. Audit of the design (each VERIFIED claim read against the real file)

| Claim in the design | Result |
|---|---|
| `vocoder.py` is WORLD via pyworld, profiles shift F0 and envelope | TRUE (knobs f0, trakt, spreiz, neigung, rauh, hauch; profiles normal, trocken, wuetend, fluestert, duester, belustigt, bitter). No shout or sing profile exists. The repo clone has no LICENSE file; "MIT" applies to the pyworld wrapper only. |
| `piper_run.py` uses Piper de_DE-thorsten-high | TRUE via the model json (dataset thorsten, quality high); the path is `/opt/entityos/voice/models/piper/piper.onnx` |
| `gespraech_loop.py` UNTERBRECH_RMS=1400 line 2473, UNTERBRECH_MS=220 line 2475, `_LLM_ABBRUCH` | TRUE (grep) |
| `frank_voice_lite.py` = Silero VAD ONNX + faster-whisper base int8 | HALF TRUE: the code says so, but on this machine the Silero file path (`~/.cache/torch/hub/snakers4_silero-vad_master/...`) and the multilingual `base` model do not exist; only `small` and `base.en` are cached. The Silero v6 ONNX bundled inside the faster-whisper package works. |
| today's `frank-voice` = Vosk wake word + cloud voice | PARTLY WRONG: cloud TTS (OpenAI API) confirmed by the file header; the word "Vosk" is not in `frank_voice_lite.py` or `voice_loop_core.py` |
| agentforge `engine/audio` = kokoro, piper, silero, whisper | TRUE as file names, but: Kokoro is English only (no German), "silero" is the Silero **TTS** v3_de, not the VAD |
| Piper "gives phonemes with durations" (section 6) | **WRONG**: ONNX outputs only `output`; `include_alignments=True` returns None. Lip sync must use the amplitude envelope. Design fixed. |
| sqlite facts of section 14 (f2_gesicht 5, star_stimmen 3, entityos_profil 27, biometric_identity 0 rows with consent_version, revoked_at) | TRUE |
| Baileys `ptt` flag (Types/Message.d.ts:138), only `rejectCall` and `createCallLink`, no way to place or answer a call | TRUE (7.0.0-rc14; call events offer/accept exist as updates, no method) |
| "Meta AI" entry in WhatsApp Web sidebar | NOT re-verified (browser not opened) |
| digital-retina `face_emotion.py` | exists (FER+ 8 classes, Haar boxes, ~5 ms/face claimed); its ONNX model is missing on this machine |

Licences (local metadata read): `piper-tts` 1.8.0 **GPL-3.0-or-later** (ship as its own process or accept GPL for that part); `faster-whisper` 1.2.1,
`ctranslate2` 4.8.2, `onnxruntime` 1.30, `pyworld` 0.3.5: MIT. From memory, UNVERIFIED: Silero VAD MIT, Whisper weights MIT, Kokoro Apache-2.0,
WORLD BSD-style, Silero TTS non-commercial. Piper voice licences (Thorsten, Karlsson, Pavoque): not checked, no model cards on disk.

## 4. Measurements (all under heavy machine load, load average 15 to 52 on 12 threads: upper bounds)

Machine: i5-13420H, 12 threads, 31 GB RAM (about 11 to 15 GB free), Python 3.14. Details and the table are in `VOICE-DESIGN.md` section 3.
- Piper `thorsten-high`: RTF 1.2 to 1.65, slower than real time. `thorsten_emotional-medium`: first sentence 0.6 s, RTF 0.2 to 0.59. `karlsson-low`: 0.44 s, RTF 0.39.
- WORLD: RTF 0.14 to 0.34 per sentence (not streaming); `harvest` too slow (7.3 s for 18.6 s of audio).
- faster-whisper small int8 German: 3.3 s for a 2.9 s utterance at best, up to RTF 7 under load: misses the 400 ms target by an order of magnitude; Silero VAD: 1 percent of real time.
- Singing pitch experiment (sustained vowel, 5 notes): mean error 8.3 cents, 96.5 percent of frames under 50 cents. Singing text: not done. Nobody listened to the result.
- Idle-machine numbers: UNVERIFIED. Rerun `~/omega-voice/venv/bin/python tests/voice_bench.py` in a quiet window.

## 5. Still UNVERIFIED

- Idle latency of every piece; STT quality in a noisy room; `base` multilingual model (needs a download, owner's OK).
- Lip sync quality (the 80 ms tolerance) and eye tracking in a real browser; the face units are only tested with node.
- Any real Retina input (face positions, gaze, liveness, emotion): the units take injected frames; the Retina adapter does not exist.
- Owner face verification strength against a photo (liveness) and the voice-phrase check for sensitive actions.
- WhatsApp: ogg/opus voice-note route (needs a new `/send_audio` in the gateway), any call route, the Meta AI tab route.
- The four phone numbers for `allow.json` (only the owner's is known); Piper voice licences; real free-model routing quality (the router is tested with fakes).
- Singing text and shouting by ear: the profiles are only measured as F0/energy numbers.

## 6. Wiring steps for the GUI session (mgd-gui.py, mgd_popup.py, mgd_browser.py, host/baileys: not touched here)

1. `guest/MANIFEST`: add lines for `opt/mgd/voice/{core,speak,brain,room,reflect}.py`, `opt/mgd/assets/face.js`, `opt/mgd/assets/face.css` (format: `src<TAB>dest<TAB>mode`). The asset route serves only flat names under `assets/`, so face.js/face.css fit as they are.
2. Header button: in the HTML of `mgd-gui.py` (the `<div id="hd">` block, line ~1446) add the round mic button with states idle, listening, thinking, speaking, interrupted, plus the "Live voice: allowed / blocked" toggle that must show its state even when idle; load `/assets/face.css` and `/assets/face.js`; mount the face in the banner (`MGDFace.createFace(host, opts)`, `setViseme`, `lookAt`).
3. Routes (add to `JSON_POSTS` and `do_GET`): `POST /api/voice/start|stop|ptt` (start refuses with the block flag), `POST /api/voice/block` (body `{blocked: bool}`, only from the GUI click or the owner's chat order; calls `core.set_block(~/mgd/voice_blocked, blocked, "owner_gui")`), `GET /api/voice/state` (state, blocked flag, initiative flag), `GET /api/voice/visemes?job=` or a push channel for `viseme_track` output, `GET /api/voice/gaze` (from `Room.gaze`).
4. Audio path: the guest has no sound hardware of its own; decide where capture/playback run (browser `getUserMedia` + WebAudio in the GUI page, or the host). `core.Core(device_factory, player, ...)` takes both as injected objects, so either works. Everything goes through the block-flag check before a device opens.
5. Transcript: every heard and spoken sentence is posted into the same chat as normal messages (`mgd_chat.send` / `history` for conv `main`, and the popup chat conv) with a `voice` marker; `Speaker.speak(..., on_text)` calls `on_text` before audio.
6. Brain wiring: `Brain(fast, strong, runner)`: fast and strong are calls into the omnipool classes (`reason`, `code`, `long`, `tool`); `runner` is the existing tool/harness path; the speaker dict comes from the Retina face match (`face_verified`) and the role in `people.db`.
7. Popup: `mgd_popup.render(ask)` gets the setting "speak when a popup appears" (off by default): speak `ask["question"]` via `Speaker.speak` unless the block flag is set; add the same block toggle and mic button to the popup page.
8. Settings page: toggles for speak-on-popup, self-initiated openings (`initiative_off`), volume ceiling, mute plop; owner-only.
9. Host side (`mgd_browser.py` bridge, port 8865): routes for `host/people/people.py` (ensure_guest, context_for, add_task, approve, list_tasks) and `initiative.py` (decide/contact, note_reply), `people.db` next to the Retina data, and one sparse line per day into unified.db; flags `~/mgd/people_off`, `initiative_off`, `voice_blocked`, `wa_voice_off`.
10. Gateway (`host/baileys/wa_baileys.mjs`): only `/send` with text exists; add `/send_audio` (ptt, ogg/opus via ffmpeg), keep the allow-list check, wire incoming voice notes to STT, and call `people.note_reply` for incoming messages.
11. Reflection loop: a systemd timer or the existing collector tick calls `reflect.run_once` (every 60 s) and `reflect.reflect_once` (every 15 min) with a Retina text source; independent of live mode.
12. Acceptance of the wiring: extend `tests/ui_check.py` with the button, the toggle and the routes; extend `tests/run_all.sh` with the eight `tests/voice_*_check.py`.
