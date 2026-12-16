# Gates: DREAMS

OWNS: guest/opt/mgd/mgd_dream.py, guest/opt/mgd/test_mgd_dream.py, guest/opt/mgd/mgd-gui.py, guest/opt/mgd/mgd_cdaemon.py, desk/**, tests/dream_api_check.py, docs/dreams/**

Scope: Machine God sleeps in the owner's sleep window (asked at first start, changeable in Settings), day-dreams while awake, night-dreams in up to 4 cycles while asleep (adapted from Project-Frankenstein's dream_daemon), and Loop > Dreams shows day/night in separate colours with respond and open-as-session.

- [ ] D1: dream engine contract (sleep window, tz, day-dreams, night cycles, resume, interrupt, consolidation)
  CHECK: bash -c 'cd ../../guest/opt/mgd && python3 test_mgd_dream.py | tail -1'
  EXPECT: DREAM_TESTS_OK 19
  EVIDENCE: pending

- [ ] D2: cdaemon contract unchanged (24 checks)
  CHECK: bash -c 'cd ../../guest/opt/mgd && python3 test_mgd_cdaemon.py | python3 -c "import sys,json;d=json.load(sys.stdin);assert all(v[0]==\"PASS\" for v in d.values()),d;print(\"CD_OK\",len(d))"'
  EXPECT: CD_OK 24
  EVIDENCE: pending

- [ ] D3: real gui handler serves /api/dream*, guards POST, saves settings, asleep cdaemon has no idle thought
  CHECK: bash -c 'cd ../.. && python3 tests/dream_api_check.py | tail -1'
  EXPECT: DREAM_API_PASS
  EVIDENCE: pending

- [ ] D4: all desk JS suites pass, dreams helpers included
  CHECK: bash -c 'cd ../../desk/src && for f in *.test.js; do node $f >/dev/null || exit 1; done && node dreams.test.js'
  EXPECT: DREAMS_JS_OK 8
  EVIDENCE: pending

- [ ] D5: built desk page carries the Dreams view, sleep settings and first-start card
  CHECK: bash -c 'cd ../../desk && python3 build.py >/dev/null && for k in sleepOv renderDreams askSleepOnce MGDreams .dream.night /api/dream/settings; do grep -qF -- "$k" index.html || exit 1; done && echo DESK_DREAMS_BUILT'
  EXPECT: DESK_DREAMS_BUILT
  EVIDENCE: pending

- [ ] D6: live look in the desk (preview against the seeded stub): Loop > Träume shows amber day and indigo night cards, Eingehen and Als Sitzung öffnen create a new session, Settings shows Schlaf, first-start card appears once
  EVIDENCE: pending
