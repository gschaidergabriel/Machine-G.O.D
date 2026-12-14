# Gates: Frank second name

OWNS: guest/opt/mgd/mgd_name.py, guest/opt/mgd/test_mgd_name.py, guest/opt/mgd/assets/fname.js, docs/FRANK_NAME.md, GATES-NAME.md

Scope: self-chosen second name, identity field, bounded drift. Name only from the entity's own data and model; no secrets.

- [ ] N1: unit tests (maturity gate, staged choose, identity conflicts, bounded drift, rollback)
  CHECK: python3 guest/opt/mgd/test_mgd_name.py
  EXPECT: NAME_TESTS_OK 8

- [ ] N2: no coined name literal is typed anywhere in code or prompts (only model output can set it)
  CHECK: bash -c "! grep -qiE 'veyra|orlun' guest/opt/mgd/mgd_name.py guest/opt/mgd/mgd-gui.py guest/opt/mgd/assets/fname.js && echo NO_NAME_LITERAL"
  EXPECT: NO_NAME_LITERAL

- [ ] N3: UI check green, branch contains entitytube and image-studio
  CHECK: bash -c "python3 tests/ui_check.py | tail -1; git merge-base --is-ancestor feat/entitytube HEAD && git merge-base --is-ancestor feat/image-studio HEAD && echo BRANCHES_MERGED"
  EXPECT: BRANCHES_MERGED

- [ ] N4: live GUI: /api/name returns a name chosen by the system, with meaning
  CHECK: bash -c "curl -s -m 8 http://127.0.0.1:8861/api/name | python3 -c 'import sys,json;d=json.load(sys.stdin);print(\"NAME_LIVE_OK\" if d.get(\"name\") and d.get(\"meaning\") and d[\"name\"].lower()!=\"frank\" else \"NO\")'"
  EXPECT: NAME_LIVE_OK

- [ ] N5: live GUI: envelope carries the identity field, no salt
  CHECK: bash -c "curl -s -m 8 http://127.0.0.1:8861/api/name/envelope | python3 -c 'import sys,json;d=json.load(sys.stdin);print(\"ENV_OK\" if d.get(\"base\")==\"Frank\" and d.get(\"fid\") and d.get(\"name\") and \"salt\" not in json.dumps(d) else \"NO\")'"
  EXPECT: ENV_OK

- [ ] N6: manual, browser check: name in the header next to FRANKENSTEIN, click shows the meaning, reverts after 20 s (exact evidence in the report)
