# Video guide: what FranKenstein learned making "Interdimensional Cable" v1-v4

Source: the MGD promo builds of 2026-12 (`~/mgd-video/sp2/vid`, `~/mgd-video/scenes`).
Everything here was measured or broke at least once. The studio (`studio.py`) encodes these rules.

## 1. Pipeline that worked
1. **Script as data**: `vo_script.json` = list of lines `{id, voice, text}`. Scenes refer to line ids, never to seconds.
2. **Voice first, picture second**: synthesize all voice, measure each line's length and phrase times
   (silence detection), then build scenes to those lengths. Picture follows sound, not the other way round.
3. **Scenes as deterministic HTML**: every scene exposes `window.seek(t)`; a CDP capture (headless Chrome,
   one port per parallel render) screenshots each frame. Same t -> same frame, so re-renders are exact.
4. **Captions** as ASS with karaoke timing from the phrase times; burned in the body encode.
5. **Mix**: voice bus (pedalboard FX per character) + music with ducking + SFX bed, two-pass loudnorm to I=-15 LUFS.
6. **Encode in two stages**: body at CRF 16 (mkv), then concat cold open + body and do the final size-limited encode
   (`CRF`, `MAXR` env). Size budget checked with ffprobe before delivery.

## 2. Voiceover
- **Sentence-level TTS** (one call per sentence, then concat with short gaps). Whole-paragraph TTS drifts in pitch
  and seams are audible; word-level sounds robotic.
- **Kokoro (sherpa-onnx)** voices used: narrator `am_puck` speed 1.08 (young, nervous), evil `am_onyx` 0.82,
  robot `bf_emma` + FX, announcer `bm_george` + radio FX.
- **Out-of-vocabulary words** (brand names, jargon: Hostinger, Skynet, Ollama, dev, config) get spelled out
  wrong. Fix with a custom lexicon line `word p h o n e m e s`. Acronyms: write "A G I", "V P S" in the
  script (the caption layer should then re-join them; open bug: captions show "A G I").
- **Trap**: `lexfix.py` rewrites the lexicon and drops manual lines. Keep manual lines in `lex_extra.txt` and
  re-append after every lexfix run.
- Made-up words (screams) are OOV; use real lexicon words ("Ahhh!", "Aargh!") and pitch them down instead.
- Phrase timing from silences is good enough for karaoke captions; verify that the phrase count matches.

## 3. Cut and pacing
- **Cold open hook in the first 3 s** ("I see you." + pentagram flash), before any logo.
- **Smash cuts / glitch hard cuts** between channels; 0.3 s clone-pad at scene ends avoids black flashes.
- **J/L cuts**: let the next line start 0.2-0.4 s before the picture changes, or let a sound run over.
- **Rule of three, callbacks**: set a joke up early, pay it off later ("AGI two years away. It still is.").
- Channel cards (short absurd fake channels, 3-5 s) reset attention every 60-90 s.
- **Sync trap**: a scene whose real video is shorter than its planned length shifts everything after it.
  Measured once: intro 17.5 s vs plan 19.0 -> audio lagged 1.5 s for the rest of v2. Pad with
  `tpad=stop_mode=clone` to the planned length and assert video == audio duration (+-0.05 s) at the end.

## 4. Aesthetics
- Dark base, one loud accent colour per scene, big condensed type (Anton), mono for data.
- **Never crop text**: zoom/Ken-Burns max ~1-4 %; check every card in a contact sheet before delivery.
- Text panels behind captions; captions never over the busy part of the frame.
- Glitch kit: RGB shift, slice displacement, noise, invert/hue flash, short static bursts. Use as punctuation, not wallpaper.
- Parody that touches real horrors (nukes) carries an on-screen line like "parody - nothing real was launched".

## 5. Sound
- Loudness: speech around -15 LUFS integrated; the jumpscare must be the loudest moment (measured mean -8.6 dB vs speech -15).
- Peaks: keep the true peak under -1 dB (cold open once hit 0 dB; fixed by mix gain 0.6).
- Licence-clean SFX only: Kenney CC0 packs. Do not use ripped game packs.
- Music: generated pads/loops; duck under voice; silence the music completely for a hard tonal switch
  (e.g. nukes -> silence -> glockenspiel "sorry" loop).

## 6. Honesty
- Every claim in the narration is checked against code or measurements (self-model facts, run hosts, numbers).
- Free-pool text is a draft: it invented equations and called features "fixed" that were new. Check numbers,
  paths and names before use.

## 7. Delivery checklist (all mechanical)
- `ffprobe` video vs audio duration equal (+-0.05 s)
- size under budget (25 MB for chat apps)
- contact sheet of all scenes viewed
- `ebur128` / volumedetect: no clipping, scare loudest
- sha256 noted, file copied to `~/Desktop`

## 8. Tools that exist outside (researched 2026-12-15)
- Chatterbox (Resemble AI, MIT): zero-shot voice cloning from a few seconds, outputs carry a Perth watermark. Used for opt-in cloning, installed lazily.
- Revideo / Motion Canvas (MIT): code-driven animation; candidates for a future scene engine. Remotion is source-available and paid for companies over 3 people: not used.
- OpenMontage (AGPLv3): stage model research -> proposal -> script -> scene plan -> assets -> edit -> compose. Idea adopted, code not copied.
- VibeFrame / CutAgent: storyboard-first, plan/build/render with a reviewable plan file. Idea adopted: the studio shows the plan and waits for approval before building.
