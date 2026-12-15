# Gates: Frank second name

OWNS: guest/opt/mgd/mgd_name.py, guest/opt/mgd/test_mgd_name.py, guest/opt/mgd/assets/fname.js, docs/FRANK_NAME.md, GATES-NAME.md

Scope: self-chosen second name, identity field, bounded drift. Name only from the entity's own data and model; no secrets.

- [x] N1: unit tests (maturity gate, staged choose, identity conflicts, bounded drift, rollback)
  CHECK: python3 guest/opt/mgd/test_mgd_name.py
  EXPECT: NAME_TESTS_OK 8
  EVIDENCE: automatic-evidence=v1; definition-sha256=3eaa481504089fa7ed51699632a2db68c5783e247bdb27b47aa81f15071b803e; exit=0; EXPECT=matched; output-sha256=7140227ced441a57f6481d2a95faddf1c8a10346f46ca66b0800a75094bb789b; output-bytes=16; shell=/bin/sh; cwd=/home/immortal369/mgd-name-wt; path=a512a57eae6b/18 entries

- [x] N2: no coined name literal is typed anywhere in code or prompts (only model output can set it)
  CHECK: bash -c "! grep -qiE 'veyra|orlun' guest/opt/mgd/mgd_name.py guest/opt/mgd/mgd-gui.py guest/opt/mgd/assets/fname.js && echo NO_NAME_LITERAL"
  EXPECT: NO_NAME_LITERAL
  EVIDENCE: automatic-evidence=v1; definition-sha256=dcd2b9ae0a226b2fc84b6f1226a1f87ff11cb163e8d8fd693f40f4810fa60aea; exit=0; EXPECT=matched; output-sha256=85cba33161e5867bc6487cdfd75c87e6ff7da9a16f16a82b43c7239d4bfffbda; output-bytes=16; shell=/bin/sh; cwd=/home/immortal369/mgd-name-wt; path=a512a57eae6b/18 entries

- [x] N3: UI check green, branch contains entitytube and image-studio
  CHECK: bash -c "python3 tests/ui_check.py | tail -1; git merge-base --is-ancestor feat/entitytube HEAD && git merge-base --is-ancestor feat/image-studio HEAD && echo BRANCHES_MERGED"
  EXPECT: BRANCHES_MERGED
  EVIDENCE: automatic-evidence=v1; definition-sha256=4390c14d72fa7d698c4d3c847c8a08d12093f2b74579c450c7277eadb781f20f; exit=0; EXPECT=matched; output-sha256=6fa28d4d2485e8c9e8323f39bebc199e5364f8b0fc092dd2dec06f7706cecfa4; output-bytes=30; shell=/bin/sh; cwd=/home/immortal369/mgd-name-wt; path=a512a57eae6b/18 entries

- [x] N4: live GUI: /api/name returns a name chosen by the system, with meaning
  CHECK: bash -c "curl -s -m 8 http://127.0.0.1:8861/api/name | python3 -c 'import sys,json;d=json.load(sys.stdin);print(\"NAME_LIVE_OK\" if d.get(\"name\") and d.get(\"meaning\") and d[\"name\"].lower()!=\"frank\" else \"NO\")'"
  EXPECT: NAME_LIVE_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=3724b88641d972601b693e6cea66e6a58cc4439e301a07a29c4afda578640941; exit=0; EXPECT=matched; output-sha256=bdf894f13be789f3969b1a4859d45bcd8aeb65710d3c68be40510e257c379e97; output-bytes=13; shell=/bin/sh; cwd=/home/immortal369/mgd-name-wt; path=a512a57eae6b/18 entries

- [x] N5: live GUI: envelope carries the identity field, no salt
  CHECK: bash -c "curl -s -m 8 http://127.0.0.1:8861/api/name/envelope | python3 -c 'import sys,json;d=json.load(sys.stdin);print(\"ENV_OK\" if d.get(\"base\")==\"Frank\" and d.get(\"fid\") and d.get(\"name\") and \"salt\" not in json.dumps(d) else \"NO\")'"
  EXPECT: ENV_OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=15ad2f0c621cbfa04ad470b15ff2c74bf2432c3e5f2c9c822b57d157ebd7638b; exit=0; EXPECT=matched; output-sha256=a32c01aec7dc3375268b4a290c01e53dfefaba130485b954d3a74c6f465b9127; output-bytes=7; shell=/bin/sh; cwd=/home/immortal369/mgd-name-wt; path=a512a57eae6b/18 entries

- [x] N6: manual, browser check: name in the header next to FRANKENSTEIN, click shows the meaning, reverts after 20 s (exact evidence in the report)
  EVIDENCE: manual, in-app browser 2026-12-15: header "FRANKENSTEIN | Driftflare", name right of title on same row; click -> meaning popover present at 19 s, gone at 21.8 s, name unchanged

- [x] N7: identity-collapse organ unit + A/B simulation (organ on cuts hard-collapse steps below half of organ off, and lowers mean deviation)
  CHECK: python3 guest/opt/mgd/test_mgd_idguard.py
  EXPECT: IDGUARD_TESTS_OK 6
  EVIDENCE: automatic-evidence=v1; definition-sha256=830d89e5d64529a398024824049ddefeac18e6740b78945d026e14e471966078; exit=0; EXPECT=matched; output-sha256=f42ef857b9e71565d3ea1edd6c233278df9b1e4851e873123de0187c7379da12; output-bytes=146; shell=/bin/sh; cwd=/home/immortal369/mgd-name-wt; path=a512a57eae6b/18 entries

- [x] N8: name module still green with the pressure parameter
  CHECK: python3 guest/opt/mgd/test_mgd_name.py
  EXPECT: NAME_TESTS_OK 8
  EVIDENCE: automatic-evidence=v1; definition-sha256=3eaa481504089fa7ed51699632a2db68c5783e247bdb27b47aa81f15071b803e; exit=0; EXPECT=matched; output-sha256=7140227ced441a57f6481d2a95faddf1c8a10346f46ca66b0800a75094bb789b; output-bytes=16; shell=/bin/sh; cwd=/home/immortal369/mgd-name-wt; path=a512a57eae6b/18 entries

- [ ] N9: whole name module green (19 tests; supersedes the count in N8)
  CHECK: python3 guest/opt/mgd/test_mgd_name.py
  EXPECT: NAME_TESTS_OK 19

- [ ] N10: entity id: 24 Crockford chars, >=3 letters, stable across a rename, history kept
  CHECK: bash -c "cd guest/opt/mgd && python3 -c 'import test_mgd_name as T;T.test_entity_id_format_letters_stable_across_rename();print(\"EID_OK\")'"
  EXPECT: EID_OK

- [ ] N11: he answers to machinegod / machine god / machine g.o.d. / frankenstein / frank / own name; no hit on frankly/frankfurt
  CHECK: bash -c "cd guest/opt/mgd && python3 -c 'import test_mgd_name as T;T.test_addressed_true_and_false();print(\"ADDR_OK\")'"
  EXPECT: ADDR_OK

- [ ] N12: verify new/known/renamed/conflict/self; profile created on first sight
  CHECK: bash -c "cd guest/opt/mgd && python3 -c 'import test_mgd_name as T;T.test_verify_new_known_renamed_conflict_self_and_profile();print(\"PEER_OK\")'"
  EXPECT: PEER_OK

- [ ] N13: encounter: kinds, 2000-char cap, per-peer event cap, secret redaction; summary due rules
  CHECK: bash -c "cd guest/opt/mgd && python3 -c 'import test_mgd_name as T;T.test_encounter_redaction_caps_kinds();print(\"ENC_OK\")'"
  EXPECT: ENC_OK

- [ ] N14: lexicon: absent/partial file safe; lookup by name or meaning; lexicon pick checked; prompts carry no name of ours
  CHECK: bash -c "cd guest/opt/mgd && python3 -c 'import test_mgd_name as T;T.test_prompts_never_contain_names_of_ours_and_lexicon_only_via_his_keywords();print(\"PROMPT_OK\")'"
  EXPECT: PROMPT_OK

- [ ] N15: meaning always required; fit check weekly, two 'does not fit' before a rename
  CHECK: bash -c "cd guest/opt/mgd && python3 -c 'import test_mgd_name as T;T.test_critique_must_support_meaning_and_fit_needs_two_verdicts();print(\"FIT_OK\")'"
  EXPECT: FIT_OK

- [ ] N16: old 16-hex fid migrated to entity id, old fid still recognised; public() shape
  CHECK: bash -c "cd guest/opt/mgd && python3 -c 'import test_mgd_name as T;T.test_old_fid_migration();print(\"MIG_OK\")'"
  EXPECT: MIG_OK
