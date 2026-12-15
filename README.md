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
- Speaker backend: default `wespeaker-resnet34` (ONNX, ~26 MB, model card Apache-2.0, sha256 9fea6516d7ad6bf0..., approved by Gabriel 2026-12-15; trained on VoxCeleb whose data licence is research-oriented) with `mfcc-stats-v1` as fallback. On synthetic voices neural separated all (0/3 close-voice false accepts vs 1/3 for the baseline); real-voice accuracy is UNMEASURED until Gabriel enrols. Probabilistic; `unknown` when weak or <3 clips. Vectors from different backends are never mixed (backend column).
- Mic picking up speakers: flagged `echo_of_system` by envelope correlation (not removed; headphones solve it).
- Face: Retina already recognised Gabriel earlier (sichtd `_eigner`); his owner embedding (enrolled 2026-10-09) is `~/vision/owner/emb.npy` and is snapshotted as the first dated reference. NEW embeddings for drift need sichtd with `SICHT_EIGNER=1` and the SFace model (currently absent from ~/.local/share/retina/models/face); not switched on by me.
- Wayland: no window titles; focus app comes from sichtd's `fokus_app` obs only. Single user.
- Whisper latency under machine load 20-50: 9 s for a 5 s clip at load 19, >2 min at load 54 (service times out). Rows are stored first, text is filled in later; backlog is dropped beyond 6.
- Synthetic formant speech is discarded by the ASR quality gate (low_conf); real speech untested here.
- "Learning": habits (frequent app) become tentative prefs by counting; nothing is written into prompts.

## Persons (Gabriel 2026-12-15: a profile for every person it sees or hears, ever-growing)
Mic utterances (not echo, >=2 s) are matched to `person` profiles (`persons.py`): owner via voiceid, others by cosine to the centroid of up to 30 stored vectors (JOIN 0.60, NEW 0.40 defaults, UNTUNED on real people; band between = ambiguous, nothing stored). System-channel voices are NOT profiled (they are video/audio output, not people present). Profiles hold vectors + counts only; `retina-ich person-list|person-rename ID NAME|person-del ID`. Sightings go through staging/reflection like everything else. Faces of other people are NOT profiled yet: that needs new face embeddings from sichtd (`SICHT_EIGNER`/SFace), see Honest limits. Note: this builds profiles of third parties; local only, deletable, pause switches apply.

## Passive owner-voice learning, local ASR, deployment on a second machine
- Passive learning (`rself/passive.py`): a mic utterance counts only when the owner's face was matched within +-3 s. Not yet enrolled: candidates are collected and promoted after 5 mutually consistent clips. Enrolled: only near-verified clips (score >= thr-0.05, floor 0.5) are added, max 1 per 60 s, max 40. Foreign voices next to the owner are rejected. Machines without a face signal use `retina-ich claim-owner PERSON_ID` (explicit).
- ASR: if omega-voice is missing, `rself/asr_local.py` runs faster-whisper in a separate venv (`~/.local/share/rself-asr-venv`) as a warm subprocess. Verified: protocol tests and model load; real-speech transcription there is not yet measured.
- Limits: a synthetic-voice test cannot prove real separation; thresholds are untuned on real people.

## Cameras, webcam, owner name, Machine God bridge
- `retina-ich owner-name NAME` sets who the owner is on this machine (default `gabriel`; Andreas' machine: `andreas`).
- `retina-ich camera-add NAME URL [--fps 1]` opts a camera in (`rtsp://...` or `auto` = local webcam; URL is stored mode 600 and never logged). Faces go through the same staging path as sichtd faces; frames stay in RAM. `claim-owner-face PERSON_ID` moves an auto-created face profile onto the owner.
- `retina-ich bridge-setup [URL]` (default `http://127.0.0.1:8861`) registers a camera and a microphone device in the Machine God GUI Retina. They stay **blocked until approved in the Devices page**; only then name-only lines (`person seen: X`, `voice heard: Y`) are pushed, rate-limited, never audio or transcripts, and dropped on pause/no consent.
- Limits: no real-camera or real-speech run yet for these paths (G7/G8 open); thresholds for real people are untuned.
