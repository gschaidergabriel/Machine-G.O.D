# Gates: eca

OWNS: fas/eca.py, experiments/**, tests/**, SPEC_ECA.md

Scope: SHADOW ECA layer over the unchanged FAS interpreter, with persistence, receipts and A/B/C/D experiment.

- [x] G1: all acceptance checks c1-c8 pass
  CHECK: bash tests/run_all.sh
  EXPECT: ECA_ALL_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=d98cdecca6a44609ca6f3f23d8e65df5759dad1eeb5171541d48de6ec56aa598; exit=0; EXPECT=matched; output-sha256=5c2bb87d8474230e9425d6e050e85133ec5316cdb19c65a8d7b987de6c0c3bc7; output-bytes=733; shell=/bin/sh; cwd=/home/immortal369/mgd-stage/from-vps/machine-god/0.1.3/organs/fas-gwt; path=4f01e9ece6cf/16 entries

- [x] G2: pinned interpreter files unchanged versus baseline commit
  CHECK: git diff --quiet 654f754 -- fas/language.py fas/runtime.py fas/context.py fas/codebook.json && echo PINNED_UNTOUCHED
  EXPECT: PINNED_UNTOUCHED
  EVIDENCE: automatic-evidence=v1; definition-sha256=8399eb50c95f3ff5f433da7f3a4f2c9fd71f799905d2897a5ca72879f056b3db; exit=0; EXPECT=matched; output-sha256=cc1e03c510d98dc351515985b685a254de4a85d900ccc1c2d9ffc1a494d27fa8; output-bytes=17; shell=/bin/sh; cwd=/home/immortal369/mgd-stage/from-vps/machine-god/0.1.3/organs/fas-gwt; path=4f01e9ece6cf/16 entries
