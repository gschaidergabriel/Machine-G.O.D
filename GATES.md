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

- [x] G4: daemon end to end on real channels: no consent -> nothing; PAUSE -> nothing; rows with source labels; obs rows
  CHECK: ~/omega-voice/venv/bin/python -W ignore tests/t_daemon.py
  EXPECT: TEST_DAEMON_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=fa03f3489336e9175f6dc86f62b3d0d25f4858bacdf5678ff58ecb88a331f4c2; exit=0; EXPECT=matched; output-sha256=7b1a1b45792a22b45673944da0632f0a8fe6d61dee2fc26bda3348a65badf8a9; output-bytes=303; shell=/bin/sh; cwd=/home/immortal369/retina-self; path=a512a57eae6b/18 entries

- [x] G5: retina-frei on / own PAUSE / consent revoke stop sensing; retina-frei off resumes
  CHECK: ~/omega-voice/venv/bin/python -W ignore tests/t_switches.py
  EXPECT: TEST_SWITCHES_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=13553b46838c2ecddd5f9078c5767e6c78be1ec88ba1179c07e2eb0821718378; exit=0; EXPECT=matched; output-sha256=f5c0f374813e876a29519415339eae8a5b390214e271cf3d3c90095434efaf92; output-bytes=129; shell=/bin/sh; cwd=/home/immortal369/retina-self; path=a512a57eae6b/18 entries

- [ ] G6: REAL owner voice: Gabriel enrols (retina-ich consent-grant; retina-ich enrol-voice) and a fresh real recording is recognised as gabriel while a different real voice is unknown; DB rows in f2_retina_obs
  EVIDENCE: pending (needs Gabriel's voice, consent, and his go for a neural speaker model)

- [ ] G7: REAL speech transcription on the system channel with the desktop video playing (resident omega-voice ASR; synthetic formant speech is discarded by its quality gate)
  EVIDENCE: pending (needs real speech playing; Gabriel starts the video)

- [ ] G8: REAL face reference + drift via sichtd (needs SFace model download + SICHT_EIGNER=1 in sichtd + restart, Gabriel's OK)
  EVIDENCE: pending
