# Gates: eca

OWNS: fas/eca.py, experiments/**, tests/**, SPEC_ECA.md

Scope: SHADOW ECA layer over the unchanged FAS interpreter, with persistence, receipts and A/B/C/D experiment.

- [x] G1: all acceptance checks c1-c8 pass
  CHECK: bash tests/run_all.sh
  EXPECT: ECA_ALL_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=d98cdecca6a44609ca6f3f23d8e65df5759dad1eeb5171541d48de6ec56aa598; exit=0; EXPECT=matched; output-sha256=f225228a1fa1093cfd09e44502f01051290215b09539469d5b975589f38eb5c1; output-bytes=392; shell=/bin/sh; cwd=/home/immortal369/mgd-stage/from-vps/machine-god/0.1.3/organs/fas-gwt; path=4f01e9ece6cf/16 entries

- [x] G2: pinned interpreter files unchanged versus baseline commit
  CHECK: git diff --quiet 654f754 -- fas/language.py fas/runtime.py fas/context.py fas/codebook.json && echo PINNED_UNTOUCHED
  EXPECT: PINNED_UNTOUCHED
  EVIDENCE: automatic-evidence=v1; definition-sha256=8399eb50c95f3ff5f433da7f3a4f2c9fd71f799905d2897a5ca72879f056b3db; exit=0; EXPECT=matched; output-sha256=cc1e03c510d98dc351515985b685a254de4a85d900ccc1c2d9ffc1a494d27fa8; output-bytes=17; shell=/bin/sh; cwd=/home/immortal369/mgd-stage/from-vps/machine-god/0.1.3/organs/fas-gwt; path=4f01e9ece6cf/16 entries
