# Live voice: status (2026-12-05, written by the voice-build session)

Source of truth for the design: `docs/VOICE-DESIGN.md` (audited today, wrong claims fixed in place). This file says what exists,
what each build run returned, what was measured, what is still unverified, and what the GUI session has to wire.

## 1. What exists in the repo

Fixed acceptance checks were written first and committed; each failed with "missing unit file" before its build. Run all of them with the voice venv:
`for f in tests/voice_*_check.py; do ~/omega-voice/venv/bin/python $f; done` (it has numpy, pyworld, faster-whisper, piper).

| Unit | File | Check (cases) | State |
|---|---|---|---|
| U1 core: VAD, segmenter, barge-in, block flag | `guest/opt/mgd/voice/core.py` | core 24 | PASS |
| U2 speak: profiles, singing, shouting, visemes | none | speak | NOT BUILT (check fails: missing file) |
| U3 brain: fast/strong routing, action gate | `voice/brain.py` | brain 38 | PASS |
| U4 room: who is there, gaze | `voice/room.py` | room 22 | PASS |
| U5 face: canvas face | none | face | NOT BUILT |
| U6 reflect: always-on reflection | `voice/reflect.py` | reflect 16 | PASS |
| U7 people: guest records, tasks, approval | `host/people/people.py` | people 35 | PASS |
| U8 initiative: he starts contact within manners | `host/people/initiative.py` | initiative 33 | PASS (3 builder bugs fixed by hand) |
| U9 health: supervisor, restart/backoff | `voice/health.py` | health 25 | PASS |
| U10 improve: bounded self-improvement | `voice/improve.py` | improve 26 | PASS |
| U11 nonverbal: breath, hmm, cough, laugh | `voice/nonverbal.py` | nonverbal 51 | PASS |
| U12 server: stdlib HTTP, `/turn /text /state /block` | `voice/server.py` | server 19 | PASS |
| U13 page: one-button live page | `voice/page.html` | page 20 (static) | PASS, and run in a real browser (section 4) |
| U14 run_server: faster-whisper, Piper, free-model glue | `voice/run_server.py` | run 11 (pure parts only) | PASS; the models are exercised only by hand (section 4) |

No unit has an independent reviewer PASS FRESH verdict: every PASS above is the mechanical check only. Corrections of my own case floors (the number of
`check()` runs I had promised was higher than the true count): nonverbal 60 to 51, health 28 to 25, brain 40 to 38, improve 30 to 26, people 45 to 35, initiative 40 to 33.
Each was verified by counting the check() calls including loop expansions, and none changes what a case tests.

**Only these parts are on the live path today:** `server.py`, `page.html`, `run_server.py`, `brain.py`, `core.set_block`. `health`, `improve`, `nonverbal`, `room`,
`reflect`, `people`, `initiative` pass their checks but nothing calls them yet (wiring steps in section 6). So today he does NOT yet heal himself, improve himself or
make breath, cough or hmm sounds in live mode; the modules and their bounds exist, the connection does not.

## 2. Build runs and verdicts

| Run / route | Units | Result |
|---|---|---|
| `frank-team` t20261205-041020-5440 | U1 | code and mechanical pass, reviewers NO_VERDICT; repair round 2 broke the code (indent error); builder commit 7d2edc9 applied by logged fallback |
| `frank-team` t20261205-041613-3419 | U6 | applied from the integrate branch by logged fallback (no PASS FRESH) |
| `frank-team` -041020-333b (U3), -041021-792b (U4), -041021-d8fc (U7), -041614-eb96 (U8), -041616-1ce5 (U2), -041616-f51b (U5), -045521-9498 (U11) | | NVIDIA free pool 429s and timeouts; runs stalled, later acked as abandoned. None reached PASS. |
| `frank-agent` background builds | U3, U4, U7, U9, U10, U11, U12, U13 | files written; each then checked by the fixed check and repaired against explicit failure lists |
| by hand (pool failed twice) | U14 run_server.py, U8 repairs, health.py restart-counter fix, server Host guard, page fixes | logged as takeovers; every edit followed by the check |

Run IDs and the timeline are in `side-session-notes/.../voice-runs.txt`.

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
- **End to end, real models, load average 11 to 14 (other processes: tesseract, localsearch), spoken German question through `/turn`:** STT 7.5 to 11.5 s (faster-whisper small int8; cpu_threads 4, 8 or 12 made no difference: 5.8 to 6.3 s for a 3 s utterance), brain 1 to 4 s (free model through `ask.sh`), Piper TTS 0.6 to 1.8 s. Round trip 11 to 17 s. Of 5 spoken test questions 4 were transcribed exactly ("löschen" heard as "wischen"). Typed text (no STT): about 2 s. Far from the 400 ms design target; the dominant cost is STT on a busy CPU.
- **Real browser run (built-in browser pane, fake microphone fed with a Piper-spoken question):** page loads, mic click starts listening, VAD cuts the utterance, raw 16 kHz PCM is uploaded, reply text and audio come back and play, the state goes thinking, speaking, listening, the mic stays open between turns, barge-in during the reply logs and stops playback, the block switch blocks (server answers 403, state `blocked`) and unblocks from the page, the block survives a page reload.
- The real microphone (permission prompt, room noise, echo of the speakers into the mic) was NOT tested: the pane has no microphone.
- Idle-machine numbers: UNVERIFIED. Rerun `~/omega-voice/venv/bin/python tests/voice_bench.py` in a quiet window.

## 5. Still UNVERIFIED

- Idle latency of every piece; STT quality in a noisy room; `base` multilingual model (needs a download, owner's OK).
- Lip sync quality (the 80 ms tolerance) and eye tracking in a real browser; the face units are only tested with node.
- Any real Retina input (face positions, gaze, liveness, emotion): the units take injected frames; the Retina adapter does not exist.
- Owner face verification strength against a photo (liveness) and the voice-phrase check for sensitive actions.
- WhatsApp: ogg/opus voice-note route (needs a new `/send_audio` in the gateway), any call route, the Meta AI tab route.
- The four phone numbers for `allow.json` (only the owner's is known); Piper voice licences; real free-model routing quality (the router is tested with fakes).
- Singing text and shouting by ear: the profiles are only measured as F0/energy numbers.

- Real microphone use: the permission prompt, VAD threshold in a noisy room, speaker echo feeding back into the mic (the page asks for echoCancellation but nobody checked it).
- Anything about how the voice sounds: nobody has listened to the Piper output, the non-verbal sounds or singing.
- U2, U5: no code. Voice profiles, shouting, singing, face and lip sync do not exist yet; the page shows a simple orb.
- Speaker identity: there is no Retina adapter, so every speaker is a guest and actions are refused ("Aktionen brauchen die Gesichtsverifikation ...").
- Self-healing and self-improvement in live mode: modules pass their checks, not connected (section 1).

## 6b. Voice path as the owner specified it (2026-12-05, verified by measurement)

Mic or typed text, then `ask.sh` with the **smallH gate on** (the small free model gets the full integrated prompt: identity, organ state, memory from unified.db; measured by running
`python3 -m smallh.gate pre` on a sample), then the answer is spoken by Piper `thorsten_emotional-medium` **through the WORLD vocoder** (`~/entityos-stage/voice/vocoder.py`,
monster voice F0 x0.72, per-sentence profiles trocken, wuetend, fluestert, duester, belustigt, bitter chosen by `[marker]` at the start of a sentence; the marker is always removed,
never spoken). Measured: median F0 178 Hz (plain Piper) to 122 Hz (vocoder). Fail-silent: a vocoder error falls back to plain Piper; `MGD_VOICE_VOCODER=0` turns it off.
The vocoder needed `soundfile` (installed into `~/omega-voice/venv`). Bug found by the owner's own question: bare "do" counted as an action verb, so "how do you feel?" was refused
as an action; removed, regression case added (brain check 38 to 39, run check 11 to 13). Not yet used: the `_erregung` state input of the vocoder, laughing/whistling/singing special cases of the old `stimme.py`.
Restart loop verified: killing the server process brought it back within seconds under `run_voice.sh`.

## 6c. Actions by voice, confirmed by a popup (owner's order 2026-12-05)

A spoken action (intent `action`: start, open, create, install, copy, move, close ...) is never run on its own and needs no face check: the server proposes it
(`ActionGate`, one-time id, 180 s), the page shows a popup with the exact words and the buttons "Ausführen" / "Abbrechen" (Esc = cancel; a desktop notification is sent too),
and only the click calls `POST /confirm` (header `X-Actor: owner_gui`, local Host, never while blocked). The confirmed text is run by `frank-agent -C ~ "<text>"`
(override with `MGD_VOICE_EXEC`), the last output line is spoken as the result. Money, deleting data, external sending and system settings stay refused in voice even with a click
(the `forbidden` intent is answered "Das darf ich nicht."). Every proposal, click, cancel and result is written to `~/mgd/voice/transcript.jsonl` (role `action`).
Verified in the browser pane: popup shows the exact text, Cancel answers "Abgebrochen." and runs nothing, Execute created `/tmp/mgd_voice_probe2.txt` with the content (rc 0, 44 s through the free pool).
Limits: the popup shows what was HEARD (a misheard word is visible there, that is the point); only the page that is open shows the popup (plus the notification); the executor is a free-pool agent
without a sandbox of its own, so the popup text is the whole safety net; intent detection is a verb list (a missed verb is simply a chat answer, a false hit is a popup you can cancel).
Checks added: run 13 to 17 (ActionGate), server 19 to 25 (/confirm), page 20 to 22 (popup), brain 39 to 40 (more verbs).

## 6d. Why it felt worse than the old mode, and what was changed (2026-12-05)

Measured under load average 17 to 19 on 12 threads (indexers and other sessions keep the CPU busy). Old mode: about 3 s per short turn, local LLM about 0.8 s. This one:
STT 5.5 to 11 s (faster-whisper small encodes a fixed 30 s window, so a 0.9 s utterance takes 6.9 s, 3.3 s takes 5.5 s: more threads and shorter audio do not help), brain 3.5 to 4.5 s, TTS plus vocoder 1.5 s.
Changes: (1) the smallH context is fetched in the background every 90 s and put in front of each prompt (`GateCache`; the gate alone costs 3.2 s per call): brain now about 1 s, still with
identity, organ state and memory; `MGD_VOICE_GATE=turn` restores the per-turn gate. (2) Spoken filler ("Hm.", "Mhm.", "Moment.", "Lass mich kurz überlegen.", pre-rendered through the vocoder, `GET /filler?n=`)
starts 600 ms after he stops hearing you, so the wait is not silent; the real answer waits until the filler has ended. (3) Persona is the project tone (sarcastic, dystopian, honest, witty, warm to Immortal)
instead of my flat one. Measured on the page with a fake mic: end of speech to the answer being spoken about 10.6 s (STT about 8 s of that). **The remaining fix is a smaller multilingual STT model
(`base` about 145 MB or `tiny` about 75 MB, Systran/faster-whisper on Hugging Face): needs the owner's OK to download.** Also seen: the small free model sometimes answers facts wrongly ("Fünf" Planeten once);
factual questions could go to the strong tier.

## 6e. Own formant voice, no neural speech model (owner's order 2026-12-05) and the "he does not talk" fix

- `guest/opt/mgd/voice/ownvoice.py`: a Klatt-style formant synthesizer (numpy + scipy). German text, espeak-ng rule phonemes (bundled with piper), vowel/nasal/fricative/plosive segments, 5 ms frames, formant interpolation, glottal pulse train, pitch contour (stress, question rise, statement fall). No download. Gate `tests/voice_own_check.py`: 17 of 17 pass (mechanical: shape, F0 follows the request, question rises, vowels differ, /s/ is noise, deterministic, never raises).
- Intelligibility is the open problem, measured with faster-whisper small as the listener (`MGD_OWN_WER=1 python tests/voice_own_check.py`): before calibration 46 of 46 words wrong on the check sentences. `calibrate_own.py` (coordinate descent, 100 evaluations, knobs fs/bw/afg/ahg/tilt/dv/dc/f0) lowered the tuned-set error from 0.386 to 0.190, but the untouched hold-out set got no better (1.05 to 1.20, Whisper hallucinated one repeated phrase). So the tuning overfit; its result was not shipped (it also broke the /s/ gate). Honest state: the voice is a working formant synthesizer, NOT yet understandable on new text. Nobody listened to it.
- Wired as an option only: `MGD_VOICE_ENGINE=own` makes `Engines.tts` use it instead of Piper (the WORLD vocoder profile still applies). Default stays Piper.
- Not done: a better source model (LF pulse with open quotient, nasal anti-resonances, consonant locus formants, diphone-like transitions), per-phoneme calibration on a larger sentence set, a listening test by the owner. STT is still faster-whisper small (a model); nothing was downloaded.
- "He does not talk": the server was fine (the owner's real-mic turn "wie viele Planeten ..." was transcribed and answered, and the reply WAV is 4.7 s with normal level). Found client-side: the reply waited on the spoken filler (`await fillerDone`); a filler that never ended, or an audio context the browser kept suspended, swallowed the answer silently. Fixed in `page.html`: the wait is capped (2.5 s), the playback context is created and resumed inside the mic click, a still-suspended context shows a message and plays the answer on the next click. Needs a page reload (Ctrl+Shift+R); the real microphone path is still unverified by me.

## 6f. "Mikrofon permission denied": server-side microphone (2026-12-05)

- The browser (or the app's web view) refused getUserMedia. Nothing in the page can override that. So the server can listen itself: `guest/opt/mgd/voice/servermic.py` reads the laptop's default ALSA/PipeWire source with `arecord`, cuts utterances with an energy VAD (start 2.2 x noise floor, stay 1.5 x; this laptop's mic floor is about 0.03, ambient alone triggered nothing), and the normal pipeline runs (Whisper, brain, TTS). The page only plays what comes back: new routes `POST /servermic {"on": bool}` (Host localhost + `X-Actor: owner_gui`, 403 while blocked) and `GET /events`; the block switch stops the mic. New button "Mikro am Rechner (ohne Browser)"; after a denied browser mic the page says so in the log and highlights the button.
- Measured: gate `tests/voice_servermic_check.py` 19 of 19; real path speaker -> laptop mic -> arecord -> VAD -> Whisper -> brain -> reply and audio in /events worked once (the synthetic reply was heard as "Ich frage mich nach Fax. ...", so the room noise costs accuracy).
- Limits: no barge-in and no echo cancellation (the mic is muted while a reply plays, reply length + 2.5 s); the page must stay open because it plays the audio; only the owner's click starts it; nobody has spoken into it yet (a person's voice is untested).
- To fix the browser route instead: click the lock/camera icon in the address bar, set Microphone to Allow, reload (Chrome: chrome://settings/content/microphone). If the page is inside an app web view, the app has to grant the microphone permission.

## 6a. How to use it now (standalone, no GUI change needed)

```bash
~/omega-voice/venv/bin/python guest/opt/mgd/voice/run_server.py     # port 8872, or MGD_VOICE_PORT=...
```
Open `http://127.0.0.1:8872`, click the big button once, talk. The block switch on the page and the file `~/mgd/voice_blocked` are the owner's switch
(the block flag was removed on the owner's chat order 2026-12-05). The server binds 127.0.0.1 only, has no CORS headers and rejects any Host header other than
127.0.0.1/localhost (DNS-rebinding guard). Transcript lines go to `~/mgd/voice/transcript.jsonl`; set `MGD_VOICE_CHAT_URL` to also POST them to the GUI chat.
The whisper model is `small` int8 from the local cache; `base` multilingual would be faster but needs a download (owner's OK).
If the process dies it stays dead: wrap it in a systemd unit with `Restart=always` (system setting: owner's call).

## 6. Wiring steps for the GUI session (mgd-gui.py, mgd_popup.py, mgd_browser.py, host/baileys: not touched here)

1. `guest/MANIFEST`: add lines for `opt/mgd/voice/{core,brain,room,reflect,health,improve,nonverbal,server,run_server}.py` and `opt/mgd/voice/page.html` (and `speak.py`, `assets/face.js`, `face.css` once they exist; I did not touch the MANIFEST, it is shared) (format: `src<TAB>dest<TAB>mode`). The asset route serves only flat names under `assets/`, so face.js/face.css fit as they are.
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
12. Acceptance of the wiring: extend `tests/ui_check.py` with the button, the toggle and the routes; extend `tests/run_all.sh` with the `tests/voice_*_check.py` (12 pass today).
