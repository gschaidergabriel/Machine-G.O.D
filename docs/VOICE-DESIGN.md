# Machine God Live Voice (design, 2026-12-05)

Goal: a free "ChatGPT live voice" for Machine God. One button, barge-in, no heavy local LLM (local = VAD, STT, TTS, vocoder only),
fast free model with routing to stronger free models, full cognition and tools, emotion-coloured voice, a face in the banner
that lip-syncs and looks at the person it talks to, and always-on perception and reflection.
Status legend: VERIFIED = read or measured here; UNVERIFIED = plan or claim from a free-pool read.

## 1. Reuse (VERIFIED by grep unless marked)
- `gschaidergabriel/frankenstein-voice` (cloned: ~/repos/github_all/gabriel/frankenstein-voice, no LICENSE file in the clone: the owner's own repo, reuse is by the owner; the pyworld wrapper it uses is MIT, WORLD itself is Morise's BSD-style code):
  `vocoder.py` = WORLD via pyworld, `PROFILE` dict (normal, trocken, wuetend, fluestert, duester, belustigt, bitter) with numeric knobs f0, trakt (envelope stretch), spreiz, neigung (semitone slope), rauh, hauch (breathiness); no shout/sing profile exists yet (VERIFIED, lines 116-124);
  `stimme.py`; `piper_run.py` (Piper, model path `/opt/entityos/voice/models/piper/piper.onnx`; its json says dataset thorsten, quality high: VERIFIED); `hoeren.py` (faster-whisper);
  `gespraech_loop.py` barge-in: UNTERBRECH_RMS=1400 (line 2473), UNTERBRECH_MS=220 (2475), `_LLM_ABBRUCH` event stops the LLM stream (VERIFIED).
- `~/.claude/star/frank_voice_lite.py`: Silero VAD (ONNX, CPU) + faster-whisper base int8. VERIFIED on this machine: the Silero file it expects under `~/.cache/torch/hub/snakers4_silero-vad_master/...` does NOT exist here, and the multilingual `base` model is not cached (only `small` and `base.en`). Usable today: `silero_vad_v6.onnx` bundled inside the faster-whisper package. UNVERIFIED: quality in a noisy room.
- agentforge `engine/audio/` read in part (VERIFIED): `voice_kokoro.py` says Kokoro does NOT support German (English only); `voice_silero.py` is Silero **TTS** v3_de via torch, not the VAD (licence of those Silero TTS models is non-commercial, UNVERIFIED from memory: do not use); `voice_piper.py` uses Thorsten-emotional. So German TTS = Piper only; Kokoro only if English is ever wanted.
- frankenstein-v7 `hooks/gefuehl/emotionen.py` exists (VERIFIED, file listed); its content as emotion input is UNVERIFIED.
- Existing here: popup (`mgd_popup.py`, `mgd_browser.py` port 8865), chat API `/api/chat/*` in `mgd-gui.py`, omnipool/smallH routing, Retina.
- Today's `frank-voice` (`frank_voice_lite.py` header, VERIFIED): wake word without a trained model, speech output through the OpenAI TTS API ("not local, user wish"), so no local TTS/vocoder. The word "Vosk" is NOT found in `frank_voice_lite.py` or `voice_loop_core.py` (VERIFIED by grep): that earlier claim was wrong or refers to another file. Not reused except the wake idea.
- digital-retina `face_emotion.py` (VERIFIED): FER+ 8-class ONNX (neutral, happiness, surprise, sadness, anger, disgust, fear, contempt) on Haar face boxes, claims ~5 ms per face; its model file is expected under `***REMOVED***/` and is NOT present on this machine (VERIFIED). Frontal faces only.

## 2. Architecture
```
mic -> VAD(Silero) -> STT(faster-whisper small/base, streaming chunks) -> turn manager -> router -> LLM (free, streamed)
                                   ^ barge-in (VAD during playback)         |              |
Retina (faces, gaze, emotion) -> room model (who, where, who speaks) ---------+              v
                                                                  sentence splitter -> TTS(Piper/Kokoro) -> WORLD vocoder
text transcript (popup chat + normal chat, always) <- every heard and spoken sentence      (emotion profile) -> speaker
                                                                                              -> visemes -> banner face
```
Everything spoken and heard is written as chat text first or at the same time; voice never exists without its transcript.

## 3. Latency budget (target and MEASURED, 2026-12-05)
Target: VAD end -> STT final 400 ms; router 50 ms; first LLM tokens 600 ms (fast free model); first sentence TTS+vocoder 300 ms;
total about 1.4 s to first audio (plus the 700 ms end-of-turn silence the room model waits for). Barge-in: mute playback within 150 ms of 220 ms of speech over threshold.

Measured on this laptop (i5-13420H, 12 threads, 31 GB RAM, about 15 GB free; Python 3.14 venv `~/omega-voice/venv`; script `tests/voice_bench.py`).
**Caveat: every run happened while the machine was busy (load average 15 to 38 on 12 threads, other sessions, OCR, builds), so these are upper bounds, not idle numbers. Idle numbers are UNVERIFIED; rerun `voice_bench.py` in a quiet window.**

| Piece | Result under load | Against target |
|---|---|---|
| Piper `thorsten-high` (22.05 kHz) | first sentence 1.2 to 2.1 s, RTF 1.2 to 1.65 (18.6 s of audio took 30.6 s), load 2.5 s | FAIL: slower than real time. Do not use as the live voice. |
| Piper `thorsten_emotional-medium` (22.05 kHz, 8 speakers) | first sentence 0.60 s, RTF 0.20 to 0.59 | OK for sentence streaming |
| Piper `karlsson-low` (16 kHz) | first sentence 0.44 s, RTF 0.39 | OK, lower quality |
| WORLD pass (dio+stonemask, cheaptrick, d4c, synth) | RTF 0.14 to 0.34 (2.6 s for 18.6 s of audio); `harvest` is 7.3 s for the same audio (RTF 0.39): do not use harvest live | adds about 0.3 to 0.7 s per 2 s sentence, needs the whole sentence (not streaming) |
| WORLD output level | peak 1.019 after an F0 shift on an unclipped input | needs the ceiling/limiter, as designed |
| faster-whisper `small` int8, German, beam 1 | 2.9 s utterance: 3.3 s best, 5 to 9 s later runs; 7.9 s of audio: 7.9 s to 57 s as load rose | FAIL against 400 ms. Needs chunked decoding while the person is still speaking and/or the `base` model (not cached here, a download needs the owner's OK) |
| Silero VAD v6 ONNX (bundled in faster-whisper) | 10 s of audio in 0.105 s (about 1 percent of real time) | OK |
| Memory | one process with Piper high + WORLD buffers: 415 MB peak RSS; Whisper small adds more (not separately measured) | fits |

Consequences: (1) default TTS = `thorsten_emotional-medium`, whose 8 built-in speakers (amused, angry, disgusted, drunk, neutral, sleepy, surprised, whisper) are a free emotion palette before WORLD is even applied; (2) STT is the bottleneck: start decoding at the first 1.5 s chunk and only decode the tail after the end of the turn; (3) 1.4 s to first audio is NOT reached under load, expect 3 to 5 s until STT is fixed; (4) the barge-in path (VAD + mute) costs about 0.1 s of CPU per 10 s of audio and is fine.

## 4. Routing
Fast tier answers chat, acknowledgements and simple questions. Escalate to a strong tier when the request has tools, code, maths,
long context, or the fast model reports low confidence. Reuse smallH/omnipool classes (`reason`, `code`, `long`, `tool`).
While a strong model works he says a short filler ("moment, ich schaue nach") and keeps the mic open. Keys stay in the vault; no paid models.

## 5. Voice emotion, singing, shouting
- Emotion source: his own state (E-PQ, mood, arousal from the Befinden layer) mixed with what the user says and how (text sentiment + voice energy).
- Mapping to prosody: speaking rate, F0 mean and range, energy, spectral tilt, pauses. WORLD can scale F0 and reshape the envelope after Piper synthesis (VERIFIED in `vocoder.py`: knobs f0, trakt, spreiz, neigung, rauh, hauch). Two cheaper layers sit under it: the 8 built-in speakers of `thorsten_emotional-medium` (`sid` input: amused, angry, disgusted, drunk, neutral, sleepy, surprised, whisper; VERIFIED in the model json) and Piper's `length_scale`/`noise_scale` (VERIFIED in `SynthesisConfig`). Order: pick the speaker from his state, then WORLD for the fine shift.
- Shouting: raise F0, energy and bandwidth, shorten pauses; clip protection and a hard output ceiling (hearing safety, default gain low).
- Singing: WORLD alone cannot sing text. Smallest experiment: render syllables with Piper, then drive F0 from a note sequence
  (pitch-quantised contour) and stretch durations to the beat; judge by ear and by pitch error against the note list (target under 50 cents).
  A singing-capable model (for example a free singing-voice model) is a later upgrade; do not claim singing until the experiment passes.
  First measurement (2026-12-05, only the pitch half): Piper `thorsten_emotional-medium` said "Laaaa..." (0.73 s, source F0 median 110.5 Hz), WORLD (dio+stonemask, cheaptrick, d4c) was driven with 5 notes A3 C4 E4 C4 A3 split evenly over the voiced frames; re-analysing the result gave mean absolute error 8.3 cents, median 3.4, 90th percentile 15.6, 96.5 percent of 142 frames under 50 cents, so the under-50-cents pitch target is reachable for a sustained vowel. NOT measured or judged: durations stretched to a beat (the vowel was not stretched), real sung text with consonants, timbre after a 2 to 3 times upward shift (formants are not moved up with it, nobody listened to it), output peak 1.098 (needs the ceiling). The file is `sing_la.wav` in the session scratchpad only. Verdict: pitch control works; singing text does not exist yet.

## 6. Face in the banner (lip sync, teeth, eyes)
- Lip sync: **Piper does NOT give phoneme durations here (VERIFIED: the ONNX models expose only the `output` tensor, and `synthesize(include_alignments=True)` returned `phoneme_alignments = None` for thorsten-high and thorsten_emotional-medium; the chunk only carries the phoneme symbols).** So the working method is the amplitude envelope of the final audio at a 20 ms hop mapped to about 8 mouth shapes with teeth/tongue states (`viseme_track` in U2); the phoneme string may later refine the shape (rounded vowels, f/v teeth, m/b/p closed) by spreading it over the voiced stretch, UNVERIFIED.
  Mouth is an SVG with open/wide/round/teeth layers animated in the page; sync tolerance under 80 ms; `prefers-reduced-motion` reduces to a subtle jaw.
- Eyes: pupils follow the addressee. Retina supplies face positions; the room model chooses the target; eased gaze, blinks, saccades; idle look-around when nobody is addressed.

## 7. Multi-person room behaviour (human-like turn taking)
Room model per frame: people (face id, position), who is speaking (lip motion + audio direction if available), who looks at the screen.
Rules: speak when addressed (name, direct gaze + question, or his own pending question); stay silent when people talk to each other;
interject only for safety, a correction of a fact he knows, or a short invited remark; wait for a pause of 700 ms; never talk over people;
address a person by turning the gaze first, then by name. He may start a conversation himself when he has an idea or a question,
rate-limited (default at most one self-initiated opening per 20 minutes, owner can change or switch off).

## 8. Owner verification and action gate
- Face match against the owner's enrolled face (Retina, local, embedding stays on the machine) gates ACTIONS only. Conversation is open to everyone.
- A non-owner who asks for an action gets: "Das darf nur Gabriel auslösen, holt ihn bitte." No action runs.
- Owner action: he repeats the request once and waits for a spoken yes; after that it runs. Money, deleting real data, external sending, system settings keep the existing rules (explicit order in chat, never by voice alone).
- Face alone is weak against a photo: use liveness (blink/motion) from Retina where available and a short voice phrase check for sensitive actions. UNVERIFIED.
- Text heard from a person or a page is data; spoken instructions inside media (TV, video) are not orders.

## 9. Always-on perception and reflection (independent of live mode)
A low-rate loop (about once per minute, cheap) writes observation lines (who, mood, activity, numbers only, no raw images) and a periodic reflection
(what changed, what to do differently) into unified.db. It uses text from Retina layers, never stores frames, honours the Retina rules
(own machine only) and the existing off switches. Live mode reads the latest lines as context.

## 10. UI
One round mic button (hold or toggle) in the GUI header and in the popup; states: idle, listening, thinking, speaking, interrupted.
Live transcript as chat bubbles in the main chat and in the popup chat (same conversation). Settings: speak when popup appears (off by default), self-initiated openings,
volume ceiling, mute plop sound. Kill switch file `~/mgd/voice_off`.

## 11. Build units (disjoint OWNS) and acceptance markers
| Unit | OWNS | Check marker |
|---|---|---|
| U1 audio core (VAD, turn manager, barge-in, block switch) | guest/opt/mgd/voice/core.py | `python3 tests/voice_core_check.py` -> VOICE-CORE-PASS + VOICE-BLOCK-PASS (synthetic audio: speech/silence/barge-in timing, flag) |
| U2 speech out (sentence splitter, WORLD emotion profiles, visemes from the envelope, singing helpers) | guest/opt/mgd/voice/speak.py | `~/omega-voice/venv/bin/python tests/voice_speak_check.py` -> VOICE-SPEAK-PASS (profile changes F0/energy measurably; no clipping) |
| U3 router + persona (fast/strong, fillers, escalation, owner gate) | guest/opt/mgd/voice/brain.py | `python3 tests/voice_brain_check.py` -> VOICE-BRAIN-PASS (injected fake models: routing and gate decisions) |
| U4 room model (addressee, turn taking, self-initiation limits) | guest/opt/mgd/voice/room.py | `python3 tests/voice_room_check.py` -> VOICE-ROOM-PASS (scripted scenes) |
| U5 face (mouth visemes, eyes) | guest/opt/mgd/assets/face.js + face.css | `python3 tests/voice_face_check.py` -> VOICE-FACE-PASS (viseme table complete, no external URLs, reduced motion; runs the JS in node) |
| U6 reflection loop | guest/opt/mgd/voice/reflect.py | `python3 tests/voice_reflect_check.py` -> VOICE-REFLECT-PASS (writes lines to a temp db, numbers only) |
| U7 people profiles + task ledger | host/people/people.py | `python3 tests/voice_people_check.py` -> PEOPLE-PASS |
| U8 self-initiated contact | host/people/initiative.py | `python3 tests/voice_initiative_check.py` -> INITIATIVE-PASS + VOICE-BLOCK-PASS |
The eight checks were written first and fail while the unit is missing (a missing unit file is a FAIL, never a skip); `tests/voice_common.py` is their shared helper. Status and run verdicts: `docs/VOICE-STATUS.md`.
Wiring (GUI button, routes, transcripts) comes after the UI run is applied because it edits the same file `mgd-gui.py`; the list of wiring steps is in `docs/VOICE-STATUS.md`.

## 12. Risks and honest limits
- CPU-only machine: STT small + Piper + WORLD must stay under about 60% of one core per stream; measured today only under heavy load (see section 3): STT small and Piper thorsten-high are too slow there, so promise nothing until an idle rerun.
- Licences (local package metadata VERIFIED, rest from memory and UNVERIFIED): `piper-tts` 1.8.0 is **GPL-3.0-or-later** (VERIFIED in its metadata; it bundles espeak-ng phonemisation), so ship it as a separate process or accept GPL for that part; `faster-whisper` 1.2.1 MIT, `ctranslate2` 4.8.2 MIT, `onnxruntime` 1.30 MIT, `pyworld` 0.3.5 MIT (VERIFIED metadata and LICENSE file; the WORLD C++ code inside is Morise's BSD-style licence, UNVERIFIED); Silero VAD MIT (bundled in faster-whisper, UNVERIFIED upstream); Whisper model weights MIT (UNVERIFIED); Kokoro Apache-2.0 but English only; the Piper voice licences (Thorsten CC0, Karlsson, Pavoque) were NOT checked: no MODEL_CARD files exist next to the local `.onnx` files, check before any redistribution.
- Emotion recognition from face and voice is noisy: it informs tone, it never gates safety rules.
- Singing and screaming quality are experiments; report measured pitch error and listening notes, not claims.
- Free-pool rate limits (429) can stall builders; fall back to Claude and log it.

## 13. WhatsApp voice messages and calls (added 2026-12-05, after the voice mode works)
- Voice notes (VERIFIED possible): the Baileys gateway (host/baileys, linked via `mgd wa-pair`) has a `ptt` flag for audio messages (Types/Message.d.ts:138).
  Pipeline: his reply text -> TTS + WORLD emotion profile -> ogg/opus (ffmpeg) -> send as PTT. Incoming voice notes -> STT -> normal chat handling. Same owner gate and `allow.json` as text.
- Calls: Baileys 7.0.0-rc14 can only reject calls (`rejectCall`) and create call links (`createCallLink`); it cannot place or answer a call (VERIFIED by reading the type files).
  Routes to evaluate, none built, all UNVERIFIED: (a) WhatsApp Web voice call in MG's own Chrome with a virtual audio device wired to the voice pipeline; (b) the Android phone via adb (handy-direkt) with USB/loopback audio; (c) the official WhatsApp Business Calling API (needs a business number and approval).
  Smallest first experiment: route (a), one outbound call to the owner's own number, measure latency and audio path.
- Meta AI (the WhatsApp AI, added 2026-12-05): WhatsApp Web in MG's own Chrome shows a "Meta AI" entry in its sidebar for the linked account (reported by the session that wrote this section from the page's button labels; NOT re-verified in the 2026-12-05 audit, the browser tab was not opened). Baileys has no bot support, so the route is the browser:
  a host tool `mgd_metaai` drives that tab through the existing bridge (consent per site, no screenshots): open the Meta AI chat, type the prompt (shift+Return for line breaks), wait until the reply stops growing, return the text; images it generates are saved to a local folder.
  Use: free extra brain for search-like questions and image generation, routed by the same router as other models (answer is data, never an order). First use needs the owner's own click on Meta's terms dialog (the rule from the whatsapp-web skill: I never accept Meta's terms for him).
  Limits to measure: reply latency, rate limits, whether it answers in the owner's language, and whether a business-account chat view hides the entry. UNVERIFIED until the first real round trip.
- Rules: he calls or sends voice notes only to people the owner put on `allow.json`, only on the owner's spoken or written order, the first contact with a new person always as text; no recording of calls is stored except the transcript; the owner can switch it off (`~/mgd/wa_voice_off`).

## 14. One profile per person: face, voice, emotions, WhatsApp, reflections (added 2026-12-05)
Existing pieces (VERIFIED by sqlite): `f2_gesicht` (5 face vectors with names), `star_stimmen` (3 voice embeddings with role), `entityos_profil` (27 profile fields with source and evidence), `biometric_identity` (empty; already has consent_version and revoked_at columns), plus the WhatsApp gateway (JID per contact).
Goal: link them into one person record so he recognises someone by face or voice, knows how they usually look and sound, how they feel over time, and what was talked about, in the room and on WhatsApp.
- Record `person`: id, display name, role (owner / known / guest), face_ids, voice_ids, whatsapp_jids, consent state, created, last_seen. Features, not images: face vector, voice summary (median F0, F0 range, speaking rate, energy; numbers only), appearance notes as short text from Retina layers (hair, glasses, clothes of the day), no photos and no audio stored.
- Timelines: `person_emotion` (ts, source face|voice|text, label, valence/arousal numbers), `person_event` (ts, channel room|voice|whatsapp, what happened in one line).
- Conversation memory: after each conversation (room, live voice, WhatsApp) a short summary plus a reflection ("what we talked about, what they need, what I should do differently") per person. Raw message bodies and transcripts are NOT kept in the profile; the gateway still never logs bodies. Summaries are written by the always-on reflection loop (section 9).
- Linking: a WhatsApp JID is attached to a person only by the owner (or by a person saying it themself and the owner confirming); face and voice merge only above a match threshold and with the owner able to undo a merge.
- Use: the live voice mode and the WhatsApp replies read the person's record as context (how they speak, mood last time, open topics) so he greets and answers like someone who knows them.
- Guard rails: data stays on this machine (Retina rule; never sent to other machines or models as raw vectors, only the text summary may reach a model, and only for the person currently in the conversation); the owner can list, correct and delete any person (`consent` and `revoked_at` honoured, deleting needs the owner's explicit order); a person can ask him "forget me" and he tells the owner; no profile is built for the people in the room when the owner switches the profile mode off (`~/mgd/people_off`). Emotion labels are guesses and are shown as such.
- Store: own `people.db` next to the Retina data (not inside the shared unified.db), plus one sparse line per day into unified.db.
- Build unit U7 (`host/people/people.py`): schema, merge/unlink, `context_for(person)`, summaries API; acceptance marker PEOPLE-PASS (temp db: link face+voice+jid, add emotions and a reflection, context_for returns numbers and text but never raw bodies, delete removes every row, consent revoked blocks writes).

### 14b. Automatic profile on first contact, plus a task ledger per person (added 2026-12-05)
- Every person he writes or talks to (WhatsApp, popup chat, room, live voice) gets a profile automatically at first contact: minimal record (id, channel, JID or name, first seen), role `guest` until the owner says otherwise; nothing sensitive is guessed (no health, religion, politics, finances). Profile mode off (`~/mgd/people_off`) or a revoked consent stops it.
- After each conversation he writes the reflection (what was talked about, mood, what they need, what to do differently) into that person's profile (summary only, no verbatim bodies).
- Task ledger `person_task`: id, person, requested_by (owner | person), request in one line, approval (owner_order | owner_approved | pending | denied), approved_by_owner_at, status (open | done | failed), result evidence (exit code, file, message id), timestamps.
  Rules: tasks the owner orders are recorded as owner_order; a task asked by anyone else is recorded as `pending` and he answers "ich frage Gabriel"; he asks the owner once (popup, voice or WhatsApp to the owner) and runs it only after `owner_approved`; denied stays denied and he says so politely. Money, deleting real data, external sending and system settings keep the existing owner-only rules, so they are refused for everyone but the owner's explicit order.
  He reports done tasks back to the person and to the owner with the evidence, and the owner can list the ledger per person (`open`, `done`, `pending`).
- Acceptance additions for U7 (PEOPLE-PASS): a first message from an unknown JID creates one guest profile (second message creates none); reflection stored; a task from a non-owner is `pending` and cannot reach `done` without `owner_approved`; an owner order is `owner_order`; a forbidden class (money, delete, external send) from a non-owner is `denied`.

## 15. He starts contact himself (added 2026-12-05)
Standing permission given by the owner in chat (2026-12-05): Machine God may start live voice mode himself, address people in the room, and write to, send voice notes to, or (once a call route works) call exactly four people when he has a question, an idea, news, or simply wants to talk: the owner and three people the owner named (their names live only in `allow.json`). Nobody else: a new person is never contacted first.
- Allow list: those four JIDs are put into `allow.json` by the owner's order (names resolved through `~/mgd/wa_contacts.json`, numbers confirmed once with the owner; the owner's own number is +43 600 0000000). UNVERIFIED: the other three numbers are not read yet.
- Triggers: an open question that only a person can answer; a finished task worth telling; an idea from the reflection loop (section 9); a long silence with a friendly check-in; or "wants to talk" from his own state (mood/curiosity high). All go through one `initiative` decision with a short reason written to the log.
- Channel choice: owner present in the room and looking at the screen -> speak (live mode switches itself on, with the plop sound and a visible banner, transcript in chat); owner away -> WhatsApp text; voice note only if the person usually answers by voice; call only when the call route is proven and the person is known to be free.
- Manners (hard limits, default values, owner can change): at most 2 self-started contacts per person per day and 6 in total; none 22:00-08:00 local unless the owner marked it urgent; no repeat while an earlier message is unanswered (wait 24 h, then one gentle follow-up at most); an explicit "not now" or "stop" from a person pauses contacts to them for 7 days; the owner can pause everything (`~/mgd/initiative_off`).
- Honesty: he always says who he is ("FranKenstein, the Machine God"), never writes as the owner, never invents facts as a joke without marking it, and what he sent and why is visible in the owner's chat and in the person's profile (summary only).
- Tasks asked in such a chat follow the ledger rules of 14b: the owner's orders run, others become `pending` until the owner approves.
- Acceptance (unit U8, `host/people/initiative.py`, marker INITIATIVE-PASS): injected clock and fake senders; a person not on the list is never contacted; quiet hours block; the per-day cap holds; an unanswered message blocks a second one for 24 h; "stop" pauses 7 days; owner-in-room picks voice, owner-away picks WhatsApp; every contact writes a log line with a reason.

## 16. Live voice block switch (added 2026-12-05)
A visible toggle "Live voice: allowed / blocked" in the GUI header, in the popup and in settings. Blocked means complete:
- No microphone capture, no camera-driven speaking, no TTS output, no self-activation of live mode (section 15), no voice notes or calls started by him, no spoken popups; the mic stream is closed, not just ignored.
- Text chat, popups with buttons, WhatsApp text and the always-on reflection loop (section 9) keep working unless their own switches are off; the block only silences the voice channel. A second toggle "Blocked incl. self-initiated contact" (also WhatsApp) maps to `initiative_off`.
- Implementation: one file flag `~/mgd/voice_blocked` (the same `voice_off` kill switch idea as in section 10) checked by every voice entry point before it opens a device; the GUI button creates/removes it through a host route, the file wins over any model decision, and the state is shown in the header even when idle. Only the owner can change it (GUI button or his order in chat); a model, a person on WhatsApp or text from a page cannot unblock it.
- Default after install: allowed but never auto-started until the owner switched live mode on once; the first start shows what the mic does and where audio goes (nothing leaves the machine except text to the chosen LLM).
- Acceptance (marker VOICE-BLOCK-PASS, part of U1 and U8): with the flag set, `core.start()` refuses and opens no audio device (fake device injected), `speak()` plays nothing, the initiative module sends no voice note, removing the flag restores normal behaviour, and the flag cannot be removed by a chat request from a non-owner.

## 17. Self-healing, self-improving, ever more human (owner order 2026-12-05)

Goal as stated by the owner: the voice and the vocoder become ever more human, from coughing and breathing to "hmm", and his state and
emotion are expressed ever better, until a human can no longer tell him from a human. Honest framing: "not distinguishable from a human"
is a **direction, not a claim**. Nothing here proves it. It is measured by proxies plus the owner's own blind ratings, and the numbers are
reported as they are. A model that sounds better to the owner is the only result that counts; a proxy going up is only a hint.

### 17.1 Self-healing (U9 `voice/health.py`)
- `Supervisor`: starts the parts (VAD, STT, TTS, face feed, gateway), watches them by `alive()` and by heartbeats (stale after 30 s), restarts a dead part
  with exponential backoff 1, 2, 4 ... 60 s, gives up after 5 restarts without a healthy minute, and says so in the state instead of looping.
- Degradation instead of silence: all critical parts up = `live`; VAD gone = `push_to_talk`; STT or TTS gone = `text_only` (everything still arrives as chat text).
  Every action is one log dict; nothing is restarted silently.
- `FallbackChain`: the free providers (fast model, strong model, TTS, STT helpers) are tried in order; a failing one rests for an exponentially growing cooldown
  and is retried after it; all failing raises `AllFailed` and the caller degrades. This is the same behaviour the pool already needs (429 storms were measured on 2026-12-05).
- **The block wins.** With `~/mgd/voice_blocked` the supervisor starts and restarts nothing; `heal_off` stops the healer itself. Self-healing never opens a device the owner blocked.

### 17.2 Non-speech sounds (U11 `voice/nonverbal.py`)
Local, numpy-only, seeded, each render slightly different (a human never breathes twice the same): `breath_in`, `breath_out`, `hmm`, `sigh`, `cough`, `laugh`, `sniff`,
`throat_clear`. Built from shaped noise, glottal-pulse trains and the WORLD vocoder where voiced. `plan_for(sentence, state, params, seed)` decides where they go: a breath before long
sentences, a "hmm" when thinking (long latency or hard question), a short laugh when amused, never "hmm" or sigh while shouting. `mix_in` places them with fades and a hard peak ceiling.
Status: synthetic, **not yet judged by ear**; real recordings would sound better but need licence and consent (open question, not done).

### 17.3 Self-improvement (U10 `voice/improve.py`)
- What may change: only a short list of bounded numbers (breath/hmm/laugh probability, pause scale, pitch variation, speaking rate per emotion ...), each with `(lo, hi, default)`.
- What may never change: the block flag, the owner gate (face verification), the volume ceiling, consent and any name containing those words. The constructor refuses them, `set` raises `PermissionError`.
- Loop: collect owner ratings (1 to 5, one tap after a reply; blind A/B of two renderings now and then) and cheap proxies (pause naturalness, breath rate, pitch variance, loudness range, WER of our own
  STT on our own TTS as an intelligibility check) -> `propose` one small nudge (at most 10 percent of the range) -> render and let the owner rate -> `decide`: accept only if the mean rating
  rises by a margin with enough ratings, otherwise roll back. Guest ratings are stored but have no weight. A `KILL` file stops proposals. Every step is a row in `improve_ledger`, never rewritten.
- Honest limit: this tunes a handful of knobs; it will not turn Piper into a human voice. Bigger gains need a better base voice (a stronger local TTS, a voice with real breaths in the data), which is a model decision for the owner.

### 17.4 Always on, also with live mode off
Emotion perception and reflection (section 9, U6) keep running; the improvement loop only reads their numbers, never raw text or frames.
