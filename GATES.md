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

- [x] G3: every VM acceptance script ends with its OK marker (all of them, at least 17), router endpoints, roles, collectors and the armed immune check included
  CHECK: bash -c 'n=$(ls tests/t_*.sh | wc -l); out=$(env MGD_GUI_PORT=8861 bash tests/run_all.sh 2>&1 | tail -1); [ "$n" -ge 17 ] && [ "$out" = "ALL_T_OK $n" ] && echo SUITE_ALL_OK'
  EXPECT: SUITE_ALL_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=ebc7e26fc4248e134cba73f7e7109256009c1beceec1fd4047d23a1507dd9d1a; exit=0; EXPECT=matched; output-sha256=c6f5d1e254e4d5963e8a7ce958285aa1127448d58bdf33bc526a0a79d5abf8b3; output-bytes=13; shell=/bin/sh; cwd=/home/immortal369/repos/github_all/entityos-mgd; path=4f01e9ece6cf/16 entries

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

- [x] G9: the Vorstufe and Okulus acceptance tests all pass (envelope cleaning, load relief measured, secrets, one reflection round, rotation, NEEDLE, lessons; thalamus, pacing, Brier learning, hand-over gate, own-Retina only); exits non-zero if either suite fails or has fewer cases than expected
  CHECK: bash -c 'ok=1; for pair in vorstufe:11 okulus:16; do t=${pair%%:*}; n=${pair##*:}; python3 guest/opt/mgd/test_mgd_$t.py | python3 -c "import sys,json;d=json.load(sys.stdin);bad=[k for k,v in d.items() if v[0]!=\"PASS\"];sys.exit(0 if not bad and len(d)>=$n else 1)" || ok=0; done; [ $ok = 1 ] && echo PRESTAGE_TESTS_OK'
  EXPECT: PRESTAGE_TESTS_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=2b63fd13c35bfe5b19d15e2d291e24784361ed38f0b65271cb960bcb367bb507; exit=0; EXPECT=matched; output-sha256=3224a8fbca2fce038c668f5318ceeb195f9a6fffefc951f3319ef9254410ee4d; output-bytes=18; shell=/bin/sh; cwd=/home/immortal369/repos/github_all/entityos-mgd; path=4f01e9ece6cf/16 entries

- [x] G10: the pre-stages are wired (manifest, GUI endpoints, thread, hook flag, router kinds) and documented
  CHECK: bash -c 'grep -q mgd_okulus guest/MANIFEST && grep -q mgd_vorstufe guest/MANIFEST && grep -q "/api/gwt/auswertung" guest/opt/mgd/mgd-gui.py && grep -q gwt_okulus_loop guest/opt/mgd/mgd-gui.py && grep -q okulus.urteil guest/opt/mgd/mgd_gwt_router.py && grep -q "gwt-vorstufe" guest/opt/mgd/mgd_gwt_hook.py && grep -q "cognitive offloading" docs/VORSTUFE_OKULUS.md && echo PRESTAGE_WIRED_OK'
  EXPECT: PRESTAGE_WIRED_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=de8cce7d12bdc27e3f208c8305142a13c50ebded750726edc1f39fc82c3209a7; exit=0; EXPECT=matched; output-sha256=567a94e28d6f2b52ad2c3421217e8b6372e7221290ee64b7193f78f7870f76de; output-bytes=18; shell=/bin/sh; cwd=/home/immortal369/repos/github_all/entityos-mgd; path=4f01e9ece6cf/16 entries

- [x] G11: the pre-stages are live inside the guest (the VM check of the whole GWT incl. the Vorstufe, Okulus, roles and collectors self-tests; the full suite is G3)
  CHECK: env MGD_GUI_PORT=8861 bash tests/t_gwt.sh
  EXPECT: GWT_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=55510a705a10e21fc25920b907df2128732a1ca0d9b8167f3e9be0846a5167d1; exit=0; EXPECT=matched; output-sha256=3c54f190689150a8572812a672e95b4da43ef8e206516e3b9b20c70df854bff1; output-bytes=7; shell=/bin/sh; cwd=/home/immortal369/repos/github_all/entityos-mgd; path=4f01e9ece6cf/16 entries

- [x] G12: the free-API roles view works: acceptance tests pass (view, respawn with live proof, ban expiry, failure paths, no provider URL) and it is wired and documented
  CHECK: bash -c 'python3 guest/opt/mgd/test_mgd_roles.py | python3 -c "import sys,json;d=json.load(sys.stdin);bad=[k for k,v in d.items() if v[0]!=\"PASS\"];sys.exit(0 if not bad and len(d)>=12 else 1)" && grep -q mgd_roles guest/MANIFEST && grep -q "/api/omni/respawn" guest/opt/mgd/mgd-gui.py && grep -q "p-roles" guest/opt/mgd/mgd-gui.py && grep -q "Respawn" docs/ROLES.md && echo ROLES_OK'
  EXPECT: ROLES_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=6e3cad4c419918c386e1e3a0f2f1823a469b6e9ebdc396ac1961846123916f6a; exit=0; EXPECT=matched; output-sha256=28a116725c7318b76c3138ebea54a794cc0cb0113fb67c4bdc3a50e8d31a882d; output-bytes=9; shell=/bin/sh; cwd=/home/immortal369/repos/github_all/entityos-mgd; path=4f01e9ece6cf/16 entries

- [x] G13: roles are live in the VM: GET /api/omni/roles lists the three roles with a current model, and a respawn of a role proves a new model with a real call
  CHECK: env MGD_GUI_PORT=8861 bash tests/t_roles_live.sh
  EXPECT: ROLES_LIVE_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=0a47eddb7f433e94733a06badb5bec533ca70071efd21b5d28e8b2686cfdd86a; exit=0; EXPECT=matched; output-sha256=a1c01373d95449d3a905ac40e66e55af22150f5bf336591619648c1187c30227; output-bytes=14; shell=/bin/sh; cwd=/home/immortal369/repos/github_all/entityos-mgd; path=4f01e9ece6cf/16 entries

- [x] G14: open point a: the cause of the GUI restart by mgd-immune at boot is found with a failing test first, fixed, and the test passes
  CHECK: env MGD_GUI_PORT=8861 bash tests/t_immune_boot.sh
  EXPECT: IMMUNE_BOOT_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=5ff10105417b6db5536115ebae5a7e492bbebab0de9799002d2fa7d941bf260e; exit=0; EXPECT=matched; output-sha256=948c49e0de0dbe83c0853bee5ac1d3f42bc758c821e1c69b683d30beb66c30cf; output-bytes=15; shell=/bin/sh; cwd=/home/immortal369/repos/github_all/entityos-mgd; path=4f01e9ece6cf/16 entries

- [x] G15: open point b: the immune system armed in the VM acts end to end (observes, settles or rolls back) and leaves its history in its own db
  CHECK: env MGD_GUI_PORT=8861 bash tests/t_immune_armed.sh
  EXPECT: IMMUNE_ARMED_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=f557c4a6e5bf468f9e40c2aec8dbbbbebc1239c126599e4cba1a746ffdf7bf9a; exit=0; EXPECT=matched; output-sha256=d50f7d851e347ec940dda177eb2d8efcc1d8715fac06fea6e98af2b0205afdf3; output-bytes=16; shell=/bin/sh; cwd=/home/immortal369/repos/github_all/entityos-mgd; path=4f01e9ece6cf/16 entries

- [x] G16: open point c: EPQ and Retina collectors post into the router (own kinds, no duplicate of session 1e62c224's EPQ work)
  CHECK: env MGD_GUI_PORT=8861 bash tests/t_collectors.sh
  EXPECT: COLLECTORS_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=347b2cd19341c671d39d06ea2678c9da4acd8db4752dd65bb982f0d7a884e6c4; exit=0; EXPECT=matched; output-sha256=c02a27868801288a2bf05064e7e5d8741f276b64b04b041351850cd22bbd44e0; output-bytes=14; shell=/bin/sh; cwd=/home/immortal369/repos/github_all/entityos-mgd; path=4f01e9ece6cf/16 entries

- [x] G17: the stop problem is explained from measurement and fixed without touching global hooks: a session-bound ledger holds only the bound session, and the doc says why
  CHECK: bash -c 'D=/home/immortal369/repos/github_all/agentzero-2026-08-22-prototype; test -f $D/.unlazy/mgd-keepgoing/session && test -f $D/.unlazy/idle/GATES.md && grep -q MAX_BLOCKS docs/KEEP_GOING.md && r1=$(echo "{\"cwd\":\"$D\",\"session_id\":\"nobody\"}" | node $HOME/.claude/skills/unlazy/scripts/stop-hook.mjs) && echo "$r1" | grep -q "not blocking" && echo KEEPGOING_OK'
  EXPECT: KEEPGOING_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=c05793fad6feb326b5ff8853d46f36035e95a2a4c57840f57fd18bc9dacef2c8; exit=0; EXPECT=matched; output-sha256=3610ef6240ac8847723dc9268dad3eef8e9ff8b91a77e66ee80b31534a02cbeb; output-bytes=13; shell=/bin/sh; cwd=/home/immortal369/repos/github_all/entityos-mgd; path=4f01e9ece6cf/16 entries


- [x] G18: EEA layer (event-driven, next to the ticks): all host acceptance tests pass, including the measurement channels (TE, PID, EI/CE), hyperposition, offline SPSA and the GRID pipeline
  CHECK: bash -c 'cd guest/opt/mgd && python3 -m pytest -q test_mgd_eea.py test_mgd_eea_math.py test_mgd_eea_gate.py test_mgd_eea_store.py test_mgd_eea_bench.py test_mgd_eea_info.py test_mgd_eea_hyper.py test_mgd_eea_spsa.py test_mgd_eea_grid.py test_mgd_cdaemon.py 2>&1 | tail -1 | grep -q "82 passed" && for m in info hyper spsa grid; do grep -q "mgd_eea_$m.py" ../../MANIFEST || exit 1; done && grep -q "SPSA" ../../../docs/EEA.md && echo EEA_HOST_OK'
  EXPECT: EEA_HOST_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=a7b1662cea560d65869372bab8da6c160c975b613ddbae17a04d27afd3f2cefe; exit=0; EXPECT=matched; output-sha256=f3b128e029dceeaeb5fd6d90a1634d8a8d3a9c50fa0a8980a6a818cb3c5ef468; output-bytes=12; shell=/bin/sh; cwd=/home/immortal369/repos/github_all/entityos-mgd; path=4f01e9ece6cf/16 entries

- [x] G19: the EEA layer runs in the VM in shadow mode: replay ok, no watchdog thoughts, no extra reflections, ticks alive
  CHECK: env MGD_GUI_PORT=8861 bash tests/t_eea.sh
  EXPECT: EEA_VM_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=7ca6ebd6ad4f019e32a85d6ba09ad99b982464e1c143a7a0fab5388ed5d819f8; exit=0; EXPECT=matched; output-sha256=d429cae657c671a754893f8c442388a7fbadbddb5eb213e071aba855654fa5d5; output-bytes=33; shell=/bin/sh; cwd=/home/immortal369/repos/github_all/entityos-mgd; path=4f01e9ece6cf/16 entries

- [x] G20: the EEA limits are stated honestly in the docs (diagnostics only, SPSA never run on the real daemon, negative bench result kept)
  CHECK: bash -c 'grep -q "diagnostics on coarse" docs/EEA.md && grep -q "never been run against the real daemon" docs/EEA.md && grep -q "D>C refuted" docs/EEA.md && echo EEA_DOC_OK'
  EXPECT: EEA_DOC_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=a90d23967e9975a7cf3f9413ce50e596d495f3ff84f9901fe2264dc62237d92f; exit=0; EXPECT=matched; output-sha256=387984b8e7da6c0dae025699269560c755c5be04691ca1072b6815eee9a6abcc; output-bytes=11; shell=/bin/sh; cwd=/home/immortal369/repos/github_all/entityos-mgd; path=4f01e9ece6cf/16 entries
