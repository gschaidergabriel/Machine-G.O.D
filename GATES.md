# Gates: eca

OWNS: fas/eca.py, experiments/**, tests/**, SPEC_ECA.md

Scope: SHADOW ECA layer over the unchanged FAS interpreter, with persistence, receipts and A/B/C/D experiment.

- [x] G1: all acceptance checks c1-c8 pass
  CHECK: bash tests/run_all.sh
  EXPECT: ECA_ALL_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=d98cdecca6a44609ca6f3f23d8e65df5759dad1eeb5171541d48de6ec56aa598; exit=0; EXPECT=matched; output-sha256=49253a155318c79dc9f2c01ee59e63a93f6bc2768b7e15ab11baf5869ce6b93b; output-bytes=969; shell=/bin/sh; cwd=/home/immortal369/mgd-stage/from-vps/machine-god/0.1.3/organs/fas-gwt; path=4f01e9ece6cf/16 entries

- [x] G2: pinned interpreter files unchanged versus baseline commit
  CHECK: git diff --quiet 654f754 -- fas/language.py fas/runtime.py fas/context.py fas/codebook.json && echo PINNED_UNTOUCHED
  EXPECT: PINNED_UNTOUCHED
  EVIDENCE: automatic-evidence=v1; definition-sha256=8399eb50c95f3ff5f433da7f3a4f2c9fd71f799905d2897a5ca72879f056b3db; exit=0; EXPECT=matched; output-sha256=cc1e03c510d98dc351515985b685a254de4a85d900ccc1c2d9ffc1a494d27fa8; output-bytes=17; shell=/bin/sh; cwd=/home/immortal369/mgd-stage/from-vps/machine-god/0.1.3/organs/fas-gwt; path=4f01e9ece6cf/16 entries

- [x] G3: live organ runs on the measured world (not demo_state) and every OBSERVED claim re-verifies
  CHECK: curl -s 127.0.0.1:8482/self | python3 -c "import json,sys;c={x['id']:x for x in json.load(sys.stdin)['claims']};assert c['real_grid_state_mapped']['value'] is True and c['synthetic_state']['value'] is False and c['grid_source']['value']=='f3_grid_v2_log' and c['world_status']['value'] in ('pass','fail','unknown');print('WORLD_LIVE_OK')"
  EXPECT: WORLD_LIVE_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=f6735b57f12ef489de8d8e59f0a91a85662d62e89f05e7b1497a928f40a171aa; exit=0; EXPECT=matched; output-sha256=8a1c97cfcece45096294a0bdfc72d24af6c2503642ac5e5db3d610995754ce8a; output-bytes=14; shell=/bin/sh; cwd=/home/immortal369/mgd-stage/from-vps/machine-god/0.1.3/organs/fas-gwt; path=4f01e9ece6cf/16 entries

- [ ] G4: initiative logic passes its acceptance spec (decide/caps/redaction/read-only/kill switch)
  CHECK: python3 tests/c17_initiative.py
  EXPECT: C17 initiative

- [ ] G5: initiative service runs live under systemd
  CHECK: systemctl --user is-active mg-initiative.service && echo INITIATIVE_ACTIVE
  EXPECT: INITIATIVE_ACTIVE

- [ ] G6: a real organ state change produced an endogenous diagnosis and a Machine God reflection (non-error rows)
  CHECK: python3 -c "import sqlite3,os;c=sqlite3.connect(os.path.expanduser('~/.local/share/agentzero/unified.db'));k={r[0] for r in c.execute(\"SELECT kind FROM mg_initiative WHERE text NOT LIKE 'ERROR%' AND length(text)>20\")};assert {'diagnose','reflect'}<=k,k;print('ENDOGENOUS_ROWS_OK')"
  EXPECT: ENDOGENOUS_ROWS_OK
