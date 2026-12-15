# Gates: retina-self (audio identity + self-sensing layer)

OWNS: rself/**, tests/**, systemd/**, README.md, GATES.md

Scope: local, consent-gated, deletable audio-identity (mic vs system), speaker ID, appearance drift, preference model and activity awareness feeding f2_retina_obs.

- [x] G1: speaker embeddings: enrol/verify/unknown, vectors only, no audio on disk (synthetic voices; machinery proof, NOT a real-voice proof)
  CHECK: ~/omega-voice/venv/bin/python -W ignore tests/t_voiceid.py
  EXPECT: TEST_VOICEID_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=45997c3d512be5db2ee259ce3747018e807008b22ca349fba26a74736511587c; exit=0; EXPECT=matched; output-sha256=4ce43bf225763f471da2e2dd07d8795fdf2f3ea9b0e3c1310427ba75f20fe811; output-bytes=531; shell=/bin/sh; cwd=/home/immortal369/retina-self; path=a512a57eae6b/18 entries

- [x] G2: mic vs system separation with the default sink playing: system utterance recorded as source=system, mic leakage flagged echo_of_system
  CHECK: ~/omega-voice/venv/bin/python -W ignore tests/t_separation.py
  EXPECT: TEST_SEPARATION_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=f5f58ddd2b868cba12da4f48a58dac5b328e2de3ae557e2b41d779b3d3e17e74; exit=0; EXPECT=matched; output-sha256=faee763d175f60a142a13088e3a7433ef8b693312f1533281a0eb76b86884f01; output-bytes=214; shell=/bin/sh; cwd=/home/immortal369/retina-self; path=a512a57eae6b/18 entries

- [x] G3: preferences (confirmed vs tentative, evidence, delete), activity (inotify save, working signal start/stop, obs rows, no content), face drift (dated refs)
  CHECK: ~/omega-voice/venv/bin/python -W ignore tests/t_prefs_activity_face.py
  EXPECT: TEST_PAD_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=f2b2c9b807b582ffd66071f77fd26e0cdf1d668ecb156b7e1bc75d4dbe408ea4; exit=0; EXPECT=matched; output-sha256=597d34bf8fd1153cbffc26df05671e66f3c1d3065a3b2b04271ed4a7883a546f; output-bytes=66; shell=/bin/sh; cwd=/home/immortal369/retina-self; path=a512a57eae6b/18 entries

- [x] G4: daemon end to end on real channels: no consent -> nothing; PAUSE -> nothing; rows with source labels; features only in staging, world model untouched
  CHECK: ~/omega-voice/venv/bin/python -W ignore tests/t_daemon.py
  EXPECT: TEST_DAEMON_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=fa03f3489336e9175f6dc86f62b3d0d25f4858bacdf5678ff58ecb88a331f4c2; exit=0; EXPECT=matched; output-sha256=7b1a1b45792a22b45673944da0632f0a8fe6d61dee2fc26bda3348a65badf8a9; output-bytes=303; shell=/bin/sh; cwd=/home/immortal369/retina-self; path=a512a57eae6b/18 entries

- [x] G5: retina-frei on / own PAUSE / consent revoke stop sensing; retina-frei off resumes
  CHECK: ~/omega-voice/venv/bin/python -W ignore tests/t_switches.py
  EXPECT: TEST_SWITCHES_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=13553b46838c2ecddd5f9078c5767e6c78be1ec88ba1179c07e2eb0821718378; exit=0; EXPECT=matched; output-sha256=f5c0f374813e876a29519415339eae8a5b390214e271cf3d3c90095434efaf92; output-bytes=129; shell=/bin/sh; cwd=/home/immortal369/retina-self; path=a512a57eae6b/18 entries

- [x] S1: stage 1 raw capture is RAM only: no audio file in the state dir, only vectors stored (<1 KB each); channels separate (G2)
  CHECK: ~/omega-voice/venv/bin/python -W ignore tests/t_pipeline.py
  EXPECT: S1 ok
  EVIDENCE: automatic-evidence=v1; definition-sha256=00661bfc8caecda1928983d7723918e4dde71e58f98e6063eca2191048693e45; exit=0; EXPECT=matched; output-sha256=68de2e9d4d993ea78673d3900d3d6fa58ad403be7f08f003c579e48654983a1f; output-bytes=236; shell=/bin/sh; cwd=/home/immortal369/retina-self; path=a512a57eae6b/18 entries

- [x] S2: stage 2/3 features land in the staging store (self.db) with confidence, evidence, timestamp; unified.db untouched before reflection
  CHECK: ~/omega-voice/venv/bin/python -W ignore tests/t_pipeline.py
  EXPECT: S2/S3 ok
  EVIDENCE: automatic-evidence=v1; definition-sha256=bb9eacb17712c0873cd6503f36a1ad3116871d1f1dff29d044dd809da62e07e0; exit=0; EXPECT=matched; output-sha256=68de2e9d4d993ea78673d3900d3d6fa58ad403be7f08f003c579e48654983a1f; output-bytes=236; shell=/bin/sh; cwd=/home/immortal369/retina-self; path=a512a57eae6b/18 entries

- [x] S4: stage 4 reflection: single observation not promoted; repeated+span+confidence promotes; contradiction held and flagged; explicit confirmation promotes; every decision logged
  CHECK: ~/omega-voice/venv/bin/python -W ignore tests/t_pipeline.py
  EXPECT: S4 ok
  EVIDENCE: automatic-evidence=v1; definition-sha256=959f71d3084438fbe621f0ffb455984ab36364d9967c6eebb923499ea91232de; exit=0; EXPECT=matched; output-sha256=68de2e9d4d993ea78673d3900d3d6fa58ad403be7f08f003c579e48654983a1f; output-bytes=236; shell=/bin/sh; cwd=/home/immortal369/retina-self; path=a512a57eae6b/18 entries

- [x] S5: stage 5 world model == promoted items only; rollback returns an item to staging; staged items deletable; pause switch stops promotion
  CHECK: ~/omega-voice/venv/bin/python -W ignore tests/t_pipeline.py
  EXPECT: S5 ok
  EVIDENCE: automatic-evidence=v1; definition-sha256=b7261530e792ad13aa4fc775d2bcc170511cad10e0ee3b00cdef94f99e692df8; exit=0; EXPECT=matched; output-sha256=68de2e9d4d993ea78673d3900d3d6fa58ad403be7f08f003c579e48654983a1f; output-bytes=236; shell=/bin/sh; cwd=/home/immortal369/retina-self; path=a512a57eae6b/18 entries

- [x] P1: multi-person profiles: unknown voices become auto persons, repeat speakers match the same profile, rename/delete work, only staging is written (synthetic voices; logic proof, not accuracy proof)
  CHECK: ~/omega-voice/venv/bin/python -W ignore tests/t_persons.py
  EXPECT: TEST_PERSONS_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=3b38694c2beb9e09c472024eb21a7a7ee6f7ab29b59179b8661358e3a04e8540; exit=0; EXPECT=matched; output-sha256=a8c0174d9d15a10c1aa2f608da677e4d329b62cc0dee0fd8990b29fab5936b6d; output-bytes=592; shell=/bin/sh; cwd=/home/immortal369/retina-self; path=a512a57eae6b/18 entries

- [ ] G6: REAL owner voice: Gabriel enrols (retina-ich consent-grant; retina-ich enrol-voice) and a fresh real recording is recognised as gabriel while a different real voice is unknown; DB rows in f2_retina_obs
  EVIDENCE: pending (needs Gabriel's voice, consent, and his go for a neural speaker model)

- [ ] G7: REAL speech transcription on the system channel with the desktop video playing (resident omega-voice ASR; synthetic formant speech is discarded by its quality gate)
  EVIDENCE: pending (needs real speech playing; Gabriel starts the video)

- [ ] G8: REAL face reference + drift via sichtd (needs SFace model download + SICHT_EIGNER=1 in sichtd + restart, Gabriel's OK)
  EVIDENCE: pending

## N1 stranger voice from the net (public-domain sample, Wikimedia Commons)
CHECK: ~/omega-voice/venv/bin/python -W ignore tests/t_net_samples.py voice
EXPECT: NET_VOICE_OK

## N2 stranger face from the net (Einstein photo, public domain)
CHECK: ~/.local/share/retina-venv/bin/python3 -W ignore tests/t_net_samples.py face
EXPECT: NET_FACE_OK

## P2 passive owner-voice learning (face-gated, near-verified, claim-owner)
CHECK: ~/omega-voice/venv/bin/python -W ignore tests/t_passive.py
EXPECT: PASSIVE_OK

## A1 local ASR fallback protocol (faster-whisper subprocess)
CHECK: ~/.local/share/retina-venv/bin/python3 -W ignore tests/t_asr_local.py
EXPECT: ASRLOCAL_OK

## F1 lens fusion rules
CHECK: ~/.local/share/retina-venv/bin/python3 -W ignore tests/t_fusion.py
EXPECT: FUSION_OK

## O1 configurable owner name (second machine)
CHECK: ~/omega-voice/venv/bin/python -W ignore tests/t_owner.py
EXPECT: OWNER_OK

## C1 camera face source (opt-in cameras.json, webcam auto, multi-face)
CHECK: ~/.local/share/retina-venv/bin/python3 -W ignore tests/t_camface.py
EXPECT: CAMFACE_OK

## B1 bridge to Machine God GUI Retina (blocked until approved; name-only lines; honours pause/consent)
CHECK: ~/.local/share/retina-venv/bin/python3 -W ignore tests/t_bridge.py
EXPECT: BRIDGE_OK
