# retina-self

Local, consent-gated audio identity + self-sensing for Retina (Gabriel's laptop only, RETINA-REGEL: own machine, no cloud).

## Use
- `retina-ich consent-grant` (Gabriel only) -> nothing runs without `~/.local/share/retina-self/CONSENT`
- `retina-ich enrol-voice [--clips 6 --seconds 8]` records from the mic into RAM, stores embeddings only
- `retina-ohr` runs the daemon (mic + system channels, activity). Optional unit: `systemd/retina-self.service` (not enabled)
- Switches: `retina-ich pause|resume`, `retina-frei on|off` / `sicht pause`, `retina-ich consent-revoke`, `retina-ich forget voice|face|prefs|utterances|all`
- Prefs: `retina-ich pref-say KEY VALUE` (confirmed), `pref-list`, `pref-del --id N|--key K`; observations are tentative with confidence + evidence.

## Pipeline (Gabriel's requirement: nothing goes straight into the world model)
1 raw capture (RAM, per channel) -> 2 features (embedding/face ref/activity, with confidence) -> 3 staging store (`staging` in self.db, separate from unified.db) -> 4 reflection (`reflect.py`: promote after n>=3 over >=10 min and conf>=0.55, or explicit confirmation; contradictions held+flagged; decisions logged in `reflection`) -> 5 world model (`f2_retina_obs`, written ONLY by reflect.py). `retina-ich staging|reflect|promote ID|rollback ID|staging-del --id N|--all`. Pause (`retina-ich pause`, `retina-frei on`, consent revoke) also stops reflection/promotion.

## Data
`~/.local/share/retina-self/self.db` (0600): voiceprint (vectors), faceprint (vectors), utterance (source, speaker, score, text), pref, drift.
`unified.db.f2_retina_obs` (quelle=retina_self): aeusserung, stimme_angelernt, aussehen_referenz/drift, praeferenz_*, aktivitaet_*, gabriel_arbeitet_in_mir.
No raw audio/video is written anywhere. ASR = resident omega-voice service (token minted locally; first session open loads the model once).

## Honest limits
- Speaker backend `mfcc-stats-v1` is a dependency-free baseline: separates distinct voices, FAILS on close voices (measured 1/3 false accept at 25 Hz apart, synthetic). A neural embedder (ECAPA/WeSpeaker-ONNX, Apache-2.0) needs install + Gabriel's OK; plug into `voiceid.BACKENDS`. Probabilistic; returns `unknown` when weak or <3 enrolment clips.
- Mic picking up speakers: flagged `echo_of_system` by envelope correlation (not removed; headphones solve it).
- Face: reuses sichtd `_eigner` (SFace, needs model download + `SICHT_EIGNER=1` + sichtd restart). Not enabled, not tested on a real face.
- Wayland: no window titles; focus app comes from sichtd's `fokus_app` obs only. Single user.
- Whisper latency under machine load 20-50: 9 s for a 5 s clip at load 19, >2 min at load 54 (service times out). Rows are stored first, text is filled in later; backlog is dropped beyond 6.
- Synthetic formant speech is discarded by the ASR quality gate (low_conf); real speech untested here.
- "Learning": habits (frequent app) become tentative prefs by counting; nothing is written into prompts.
