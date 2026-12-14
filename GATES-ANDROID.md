# Gates: ANDROID-WORKSTATION

OWNS: sync/mgd_android.py, sync/mgd_android_core.py, sync/test_mgd_android.py, host/android/*, tools/update_android_links.py, guest/opt/mgd/bin/mgd-android, guest/opt/mgd/assets/android.js, guest/opt/mgd/assets/android.css, docs/ANDROID.md, GATES-ANDROID.md; small hooks only in bin/mgd, guest/MANIFEST, guest/opt/mgd/mgd-gui.py

Scope: an "Android Workstation" subpage in Machine God (button -> virtual phone + chat bubble + sessions), nothing downloaded until the user approves, one-click approve starts the install inside the chat, phone data persists like a real phone, a plugged-in phone triggers a Developer-mode popup only when it is not already enabled, the Frankenstein app can be put on a phone, and devices, actions and geo data go into the world model. Frankenstein itself stays small: everything heavy lives in ~/Android, outside the repo and the VM image.

- [ ] A1: host core + bridge unit tests pass (lazy install idempotent, approve needs the user port, dev-mode logic, sessions persist, world sink)
  CHECK: bash -c 'python3 -m unittest sync/test_mgd_android.py 2>&1 | tail -3 | grep -q "^OK" && echo ANDROID_TESTS_OK'
  EXPECT: ANDROID_TESTS_OK

- [ ] A2: the links updater resolves every component from fixtures and writes a valid manifest
  CHECK: python3 tools/update_android_links.py --selftest
  EXPECT: LINKS_SELFTEST_OK

- [ ] A3: the GUI script parses and the page references it
  CHECK: bash -c 'node --check guest/opt/mgd/assets/android.js && grep -q "assets/android.js" guest/opt/mgd/mgd-gui.py && grep -q "assets/android.css" guest/opt/mgd/mgd-gui.py && echo GUI_ASSETS_OK'
  EXPECT: GUI_ASSETS_OK

- [ ] A4: no key-like strings in the new files
  CHECK: bash -c '! grep -rEn "sk-[A-Za-z0-9_-]{16,}|Bearer [A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}" sync/mgd_android*.py sync/test_mgd_android.py host/android tools/update_android_links.py guest/opt/mgd/bin/mgd-android guest/opt/mgd/assets/android.js docs/ANDROID.md && echo NOSECRET_OK'
  EXPECT: NOSECRET_OK

- [ ] A5: Frankenstein stays small, the new files together stay under 200 KB and no APK/SDK file is in the repo
  CHECK: bash -c 'n=$(cat sync/mgd_android*.py sync/test_mgd_android.py host/android/* tools/update_android_links.py guest/opt/mgd/bin/mgd-android guest/opt/mgd/assets/android.* | wc -c); [ "$n" -lt 204800 ] && ! git ls-files | grep -Ei "\.(apk|aab|jar|img)$" && echo SMALL_OK'
  EXPECT: SMALL_OK

- [ ] A6: the bridge is wired (bin/mgd starts and stops it, the guest client is in the MANIFEST)
  CHECK: bash -c 'grep -q android_up bin/mgd && grep -q android_down bin/mgd && grep -q "mgd-android" guest/MANIFEST && bash -n bin/mgd && echo WIRED_OK'
  EXPECT: WIRED_OK

- [ ] A7: a real bridge process answers /health and refuses /android/approve on the agent port
  CHECK: bash tests/android_live.sh
  EXPECT: ANDROID_LIVE_OK

- [ ] A8: the world model receives device, action and geo events (ledger line per event type)
  CHECK: bash -c 'python3 -m unittest sync.test_mgd_android.TestWelt 2>&1 | tail -1 | grep -q "^OK" && echo WELT_OK'
  EXPECT: WELT_OK

- [ ] A9 (manual, evidence required): the hello-world APK installs and starts on the persistent emulator, and still shows after a stop/start of the phone
  EVIDENCE: pending (emulator was stopped mid first boot on 2026-12-15 because of load 65)
