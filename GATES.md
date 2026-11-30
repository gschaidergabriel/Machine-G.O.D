# Gates: GWT

OWNS: guest/opt/mgd/mgd_gwt*.py, guest/opt/mgd/test_mgd_gwt*.py, guest/opt/mgd/mgd-gui.py, guest/MANIFEST, tests/t_gwt.sh, tests/run_all.sh, docs/GWT_*.md, GATES.md

Scope: Machine God's GWT (OMEGA port, hook pair, calibrated signal router, the GWT's own immune system) works inside the VM and the whole acceptance suite stays green. EPQ/GUI work of other sessions is not part of this ledger.

- [x] G1: the router acceptance tests all pass (who/what/how/when/why, calibration)
  CHECK: python3 guest/opt/mgd/test_mgd_gwt_router.py | python3 -c 'import sys,json;d=json.load(sys.stdin);bad=[k for k,v in d.items() if v[0]!="PASS"];print("ROUTER_OK" if not bad and len(d)>=14 else "BAD "+str(bad))'
  EXPECT: ROUTER_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=78d02caf2df984867a4dba5f708bdc76d40770351f427ea7e0ab72fe0de452d8; exit=0; EXPECT=matched; output-sha256=2bca45fb34a1a0ea866357dbab66ca2dc069c0d588c5f5e7aa207f67ccd0726a; output-bytes=10; shell=/bin/sh; cwd=/home/immortal369/repos/github_all/entityos-mgd; path=4f01e9ece6cf/16 entries

- [x] G2: the port and hook unit checks still pass
  CHECK: python3 guest/opt/mgd/test_mgd_gwt.py | python3 -c 'import sys,json;d=json.load(sys.stdin);print("PORT_OK" if len(d)>=50 and all(v[0]=="PASS" for v in d.values()) else "BAD")' && python3 guest/opt/mgd/test_mgd_gwt_hook.py | python3 -c 'import sys,json;d=json.load(sys.stdin);print("HOOK_OK" if len(d)>=10 and all(v[0]=="PASS" for v in d.values()) else "BAD")'
  EXPECT: HOOK_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=8fcc94e4b4c14ac6982beb05cf2ee0ca1e2e910387b286d250f23cab039a3ddf; exit=0; EXPECT=matched; output-sha256=e0cb60ae550fb9d99357a957b223bae8f6ec8fae497755449b87ceaaa5c9a382; output-bytes=16; shell=/bin/sh; cwd=/home/immortal369/repos/github_all/entityos-mgd; path=4f01e9ece6cf/16 entries

- [x] G3: every VM acceptance script ends with its OK marker (13 of 13), router endpoints included
  CHECK: env MGD_GUI_PORT=8861 bash tests/run_all.sh
  EXPECT: ALL_T_OK 13
  EVIDENCE: automatic-evidence=v1; definition-sha256=78d36d5150fee5f18670fdadcd00891e3878559386db8c7eff811d50f56ec937; exit=0; EXPECT=matched; output-sha256=7113af120bd23ae0e07d6577e202c99f6616ebb1eceb9fb67174704ed54fc880; output-bytes=12; shell=/bin/sh; cwd=/home/immortal369/repos/github_all/entityos-mgd; path=4f01e9ece6cf/16 entries

- [x] G4: no key-like strings in the GWT files
  CHECK: bash -c '! grep -rEn "sk-[A-Za-z0-9_-]{16,}|Bearer [A-Za-z0-9]{20,}" guest/opt/mgd/mgd_gwt*.py docs/GWT_*.md && echo NOSECRET_OK'
  EXPECT: NOSECRET_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=e8d991c2321b413bc63cdf3fe60502a44d16d4c7177cd6f71b2d56bd5ab2a6de; exit=0; EXPECT=matched; output-sha256=7100ddf645fa58012f96637a3a19293beba2c57859b9eb226e8b0062b1456b09; output-bytes=12; shell=/bin/sh; cwd=/home/immortal369/repos/github_all/entityos-mgd; path=4f01e9ece6cf/16 entries

- [x] G5: docs describe the router and the port links to it
  CHECK: bash -c 'grep -q "GWT_ROUTER" docs/GWT_PORT.md && grep -q "calibration" docs/GWT_ROUTER.md && echo DOCS_OK'
  EXPECT: DOCS_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=1e431fa07d5af139f2014d38d576649348327907267b77088a38d41b87c51129; exit=0; EXPECT=matched; output-sha256=6d36de704b81554dfb84505a4da24630d2ffb6dc40ba29dd836d0c858704f7bc; output-bytes=8; shell=/bin/sh; cwd=/home/immortal369/repos/github_all/entityos-mgd; path=4f01e9ece6cf/16 entries

- [x] G6: everything of this ledger is committed (GATES.md itself excluded: it carries the evidence lines, so it can never be clean)
  CHECK: bash -c 'test -z "$(git status --porcelain guest docs tests sync)" && echo CLEAN_OK'
  EXPECT: CLEAN_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=cac813f3a40a99b806191e23168d5c474aad2bd4b6141b9f250c0df63823ccdf; exit=0; EXPECT=matched; output-sha256=d58ce06c5a35e4660452a1658768a7aefd2a606cd860251fec1f3d126d3ce673; output-bytes=9; shell=/bin/sh; cwd=/home/immortal369/repos/github_all/entityos-mgd; path=4f01e9ece6cf/16 entries

- [x] G7: the GWT immune system's acceptance tests all pass (own db, frozen persona, equilibrium, settle/rollback, model pick, daily improver, replay, code edits on a copy)
  CHECK: python3 guest/opt/mgd/test_mgd_gwt_immune.py | python3 -c 'import sys,json;d=json.load(sys.stdin);bad=[k for k,v in d.items() if v[0]!="PASS"];print("IMMUNE_OK" if not bad and len(d)>=14 else "BAD "+str(bad))'
  EXPECT: IMMUNE_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=564dd87a75dba61df4bbefddc97a9fef0f11db72f73b3c64cad6f5a5b4c2429a; exit=0; EXPECT=matched; output-sha256=6bc418f3789de599855e6341849bd4121cb3176417fa69cc112821336f5499c5; output-bytes=10; shell=/bin/sh; cwd=/home/immortal369/repos/github_all/entityos-mgd; path=4f01e9ece6cf/16 entries

- [x] G8: the immune system is wired (manifest, GUI endpoints + tick thread, brain-disk link) and documented
  CHECK: bash -c 'grep -q mgd_gwt_immune guest/MANIFEST && grep -q "/api/gwt/immune" guest/opt/mgd/mgd-gui.py && grep -q gwt_immune_loop guest/opt/mgd/mgd-gui.py && grep -q "gwt-immune" sync/mgd_sync.py && grep -q "Daily improver" docs/GWT_IMMUNE.md && echo IMMUNE_WIRED_OK'
  EXPECT: IMMUNE_WIRED_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=5f9c5976501b48e7be3d140bde0048fb37184573086caec2ca36eb7d51450f23; exit=0; EXPECT=matched; output-sha256=7b95fc1b77355f9572b89c8508ba45be82f9fac2385ff76be68fb21d2ac71ba7; output-bytes=16; shell=/bin/sh; cwd=/home/immortal369/repos/github_all/entityos-mgd; path=4f01e9ece6cf/16 entries
