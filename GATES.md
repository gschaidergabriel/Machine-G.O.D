# Gates: GWT

OWNS: guest/opt/mgd/mgd_gwt*.py, guest/opt/mgd/test_mgd_gwt*.py, guest/opt/mgd/mgd-gui.py, guest/MANIFEST, tests/t_gwt.sh, tests/run_all.sh, docs/GWT_*.md, GATES.md

Scope: Machine God's GWT (OMEGA port, hook pair, calibrated signal router) works inside the VM and the whole acceptance suite stays green. EPQ/GUI work of other sessions is not part of this ledger.

- [ ] G1: the router acceptance tests all pass (who/what/how/when/why, calibration)
  CHECK: python3 guest/opt/mgd/test_mgd_gwt_router.py | python3 -c 'import sys,json;d=json.load(sys.stdin);bad=[k for k,v in d.items() if v[0]!="PASS"];print("ROUTER_OK" if not bad and len(d)>=14 else "BAD "+str(bad))'
  EXPECT: ROUTER_OK
  EVIDENCE: pending

- [ ] G2: the port and hook unit checks still pass
  CHECK: python3 guest/opt/mgd/test_mgd_gwt.py | python3 -c 'import sys,json;d=json.load(sys.stdin);print("PORT_OK" if len(d)>=50 and all(v[0]=="PASS" for v in d.values()) else "BAD")' && python3 guest/opt/mgd/test_mgd_gwt_hook.py | python3 -c 'import sys,json;d=json.load(sys.stdin);print("HOOK_OK" if len(d)>=10 and all(v[0]=="PASS" for v in d.values()) else "BAD")'
  EXPECT: HOOK_OK
  EVIDENCE: pending

- [ ] G3: every VM acceptance script ends with its OK marker (13 of 13), router endpoints included
  CHECK: bash tests/run_all.sh
  EXPECT: ALL_T_OK 13
  EVIDENCE: pending

- [ ] G4: no key-like strings in the GWT files
  CHECK: bash -c '! grep -rEn "sk-[A-Za-z0-9_-]{16,}|Bearer [A-Za-z0-9]{20,}" guest/opt/mgd/mgd_gwt*.py docs/GWT_*.md && echo NOSECRET_OK'
  EXPECT: NOSECRET_OK
  EVIDENCE: pending

- [ ] G5: docs describe the router and the port links to it
  CHECK: bash -c 'grep -q "GWT_ROUTER" docs/GWT_PORT.md && grep -q "calibration" docs/GWT_ROUTER.md && echo DOCS_OK'
  EXPECT: DOCS_OK
  EVIDENCE: pending

- [ ] G6: everything of this ledger is committed
  CHECK: bash -c 'test -z "$(git status --porcelain guest docs tests sync GATES.md)" && echo CLEAN_OK'
  EXPECT: CLEAN_OK
  EVIDENCE: pending
