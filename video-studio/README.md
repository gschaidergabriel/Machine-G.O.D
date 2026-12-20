# Video studio engine

Narrated-video engine behind `mgd-video` / the MG video bridge. Pipeline: plan (free pool) -> review -> build (Kokoro TTS, headless Chrome capture, ffmpeg).

- `pipeline.py` planner, mixer (voice + music bed + ambience + stingers, ducked), encode. `PlanError` when the pool gives no storyboard (`STUDIO_ALLOW_FALLBACK=1` re-enables the junk fallback). `WPS` = measured pace (3.3 words/s).
- `soundscape.py` generated, licence-free film sound: 11 ambience beds, 10 cinematic stingers.
- `longform.py` chapter split + ffmpeg join; films over 240 s are planned chapter by chapter (`pipeline.make_long_plan`), seconds cap 3600.
- Checks: `tests/improve.py NAME`, `tests/sound.py NAME` (each prints NAME_OK-style marker), `tests/e2e_matrix.py` (real renders).
- Needs fonts (Anton, Bebas Neue, Inter Heavy) in `fonts/` and Kokoro (`KOKORO_DIR`); planner command via `STUDIO_ASK`.
