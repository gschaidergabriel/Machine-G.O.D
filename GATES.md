# Gates: Machine God Desk BREAKOUT finish (intro fix, Rust server + heartbeat, vocabulary, full restyle)

OWNS: desk/**, rust/**, bin/mgd, bin/mgd-desk, tests/**, design/**, GATES.md

Scope: intro never shows the finished UI first; the host side (desk server + supervisor heartbeat) is Rust; the UI says Loop / Reflection / Rehearsal instead of consciousness stream / thought / self-simulated behavioural loop, also inside the classic views; every Desk surface and the classic views wear the BREAKOUT look (plus-glyph field, skull emblem, neon rim); all of it live on the launcher.

- [x] G1: first paint is covered until an intro engine takes over
  CHECK: node desk/src/intro2.test.js
  EXPECT: INTRO2_TESTS_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=bf8c65d4ed444e8aef2c88fe9b3a5ee08fbbccbe77287355e984b1997b45103f; exit=0; EXPECT=matched; output-sha256=733c82b0ec805fbeedc869dfa07b2baaff5aaeb47bdb7a4b16bde95db9eb993d; output-bytes=16; shell=/bin/sh; cwd=/home/immortal369/mgd-ui-wt; path=a512a57eae6b/18 entries

- [x] G2: all JS tests still pass
  CHECK: bash -c 'cd desk/src && node md.test.js && node store.test.js && node palette.test.js && node intro.test.js && node intro2.test.js && echo ALL_JS_OK'
  EXPECT: ALL_JS_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=c04b46f7df2eb510d3a64ce1d752db120d0c8ee04d27ffbb1a7a92494812545e; exit=0; EXPECT=matched; output-sha256=5251ceb3e6bbc1677be90f714fda238f84bbf631c2c8737abf9498c2b93e3871; output-bytes=1202; shell=/bin/sh; cwd=/home/immortal369/mgd-ui-wt; path=a512a57eae6b/18 entries

- [x] G3: vocabulary table maps stream/thought/self-simulated loop terms, no forbidden term in Desk strings
  CHECK: node desk/src/vocab.test.js
  EXPECT: VOCAB_TESTS_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=564bb8977f6d0f6c94e1b332d365a7592210a6da82dbdfdec30396389d5bc698; exit=0; EXPECT=matched; output-sha256=4e17b80cb80fad4228d4562cfa5727bb74ddd400200a272aeeb21506a8fd5f21; output-bytes=15; shell=/bin/sh; cwd=/home/immortal369/mgd-ui-wt; path=a512a57eae6b/18 entries

- [x] G4: style contract (contrast, plus field, skull emblem, no PNG icons, reduced motion, focus rings)
  CHECK: node desk/src/style.test.js
  EXPECT: STYLE_TESTS_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=1e0f7e2728102b96089787c6c88af9c536d983859e3689d92db5d5f01284130b; exit=0; EXPECT=matched; output-sha256=d8e4d13e54ebeb5ad85a7b7177d57b243c04d3204e818c04f996d61c484e9929; output-bytes=15; shell=/bin/sh; cwd=/home/immortal369/mgd-ui-wt; path=a512a57eae6b/18 entries

- [x] G5: Rust crate builds and its unit tests pass
  CHECK: bash -c 'cd rust && nice cargo test --release 2>&1 | tail -30'
  EXPECT: test result: ok
  EVIDENCE: automatic-evidence=v1; definition-sha256=42f07691849ddb1a7a284f87cbed347fa44d15d8c48112679d62a796b67c1a4f; exit=0; EXPECT=matched; output-sha256=414e1383431164fe58074b2264d11e30dce50f0b74f6e0200b4b88bffbfe2dc0; output-bytes=1162; shell=/bin/sh; cwd=/home/immortal369/mgd-ui-wt; path=a512a57eae6b/18 entries

- [x] G6: Rust desk server contract (page, assets, proxy, rebinding refusal, classic skin injection, healthz)
  CHECK: python3 tests/rust_desk_check.py
  EXPECT: RUST_DESK_PASS
  EVIDENCE: automatic-evidence=v1; definition-sha256=8675f0533312898702004248e48cd33bf5a600cf32197d1cbfe994509a015410; exit=0; EXPECT=matched; output-sha256=e97b722b9e753e1ba5717e785b0a072642383365d68a3d1782c9ef4eda23fa12; output-bytes=1331; shell=/bin/sh; cwd=/home/immortal369/mgd-ui-wt; path=a512a57eae6b/18 entries

- [x] G7: heartbeat supervisor restarts a killed desk server and writes a fresh beat
  CHECK: python3 tests/heart_check.py
  EXPECT: HEART_CHECK_PASS
  EVIDENCE: automatic-evidence=v1; definition-sha256=6460e6454f3e06c2440785aa2424ba96a251b4d482848f89e0cd084132bf45ce; exit=0; EXPECT=matched; output-sha256=fe0d01419803bb64f2e0a3dd406c164c2bc57b206991be3eea4353a24e2ca77e; output-bytes=491; shell=/bin/sh; cwd=/home/immortal369/mgd-ui-wt; path=a512a57eae6b/18 entries

- [x] G8: live on the launcher (Rust server on 8874, heartbeat fresh, classic skin served, /api proxied)
  CHECK: bash tests/live_check.sh
  EXPECT: LIVE_CHECK_PASS
  EVIDENCE: automatic-evidence=v1; definition-sha256=bc08d092671a43d6fc2076ea1565a6e7105486bd7bc90994d27516a2e1fb2b97; exit=0; EXPECT=matched; output-sha256=2d0246129c0d41f81a04a3075caed38d53261027a557a40bf5dc329e1b68db7e; output-bytes=16; shell=/bin/sh; cwd=/home/immortal369/mgd-ui-wt; path=a512a57eae6b/18 entries

- [x] G9: intro sound cues follow the simulation schedule (one bite per eaten machine, slams, punch, no cue outside the intro) and the engine degrades silently without WebAudio
  CHECK: node desk/src/introsound.test.js
  EXPECT: INTROSOUND_TESTS_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=c2e78329dbb2fc3550caa5289021ba54b994369dd47f4bfc97c8b16e4a939a7b; exit=0; EXPECT=matched; output-sha256=f11b6d673503c9855a255f8f7cc49b22ac0940a6d0c12f8f1c6bd64d0288b9cc; output-bytes=40; shell=/bin/sh; cwd=/home/immortal369/mgd-ui-wt; path=a512a57eae6b/18 entries
