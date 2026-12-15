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

- [ ] G3: vocabulary table maps stream/thought/self-simulated loop terms, no forbidden term in Desk strings
  CHECK: node desk/src/vocab.test.js
  EXPECT: VOCAB_TESTS_OK
  EVIDENCE: pending

- [ ] G4: style contract (contrast, plus field, skull emblem, no PNG icons, reduced motion, focus rings)
  CHECK: node desk/src/style.test.js
  EXPECT: STYLE_TESTS_OK
  EVIDENCE: pending

- [ ] G5: Rust crate builds and its unit tests pass
  CHECK: bash -c 'cd rust && nice cargo test --release 2>&1 | tail -30'
  EXPECT: test result: ok
  EVIDENCE: pending

- [ ] G6: Rust desk server contract (page, assets, proxy, rebinding refusal, classic skin injection, healthz)
  CHECK: python3 tests/rust_desk_check.py
  EXPECT: RUST_DESK_PASS
  EVIDENCE: pending

- [ ] G7: heartbeat supervisor restarts a killed desk server and writes a fresh beat
  CHECK: python3 tests/heart_check.py
  EXPECT: HEART_CHECK_PASS
  EVIDENCE: pending

- [ ] G8: live on the launcher (Rust server on 8874, heartbeat fresh, classic skin served, /api proxied)
  CHECK: bash tests/live_check.sh
  EXPECT: LIVE_CHECK_PASS
  EVIDENCE: pending
