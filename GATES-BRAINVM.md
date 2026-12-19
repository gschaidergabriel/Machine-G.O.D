# Gates: Omni brain inside the Machine God VM

OWNS: sync/mgd_egress.py, sync/test_mgd_egress.py, host/egress-allow.txt, guest/mgd-omni*.service, guest/opt/mgd/*omni*, tools/brainvm-*, tools/update-poolbrain.sh, poolbrain/, docs/BRAIN-IN-VM.md, GATES-BRAINVM.md

Scope: the brain (API-OMNI-BRAIN) runs on guest 127.0.0.1:8799, keys live only in the guest (mode 600, root), HTTPS egress only through the allowlist proxy, the host's own api-omni-brain stays untouched. Gates 1-8 are met on the code and on a TEST VM built from copies of the images; gates L1-L3 need the live VM restarted (Gabriel's go).

- [x] G1: the poolbrain repo builds the exact pyz that Machine God ships
  CHECK: bash -c 'cd ~/repos/github_all/poolbrain && ./build.sh >/dev/null && a=$(sha256sum dist/API-OMNI-BRAIN.pyz | cut -c1-64) && cd - >/dev/null && b=$(sha256sum poolbrain/API-OMNI-BRAIN.pyz | cut -c1-64) && [ "$a" = "$b" ] && echo PYZ_MATCH'
  EXPECT: PYZ_MATCH
  EVIDENCE: pyz sha 65a873af64e3e262 equal (poolbrain 83f56f2)

- [x] G2: egress proxy contract tests (allowlist, port, method, non-public address, split head, 64 cap, log hygiene)
  CHECK: bash -c 'python3 -m pytest -q -p no:cacheprovider sync/test_mgd_egress.py 2>&1 | tail -1 | grep -E "^[0-9]+ passed" && echo EGRESS_OK'
  EXPECT: EGRESS_OK
  EVIDENCE: 18 passed (sync/test_mgd_egress.py)

- [x] G3: guest init + selftest + installer tests
  CHECK: bash -c 'python3 -m pytest -q -p no:cacheprovider guest/opt/mgd/test_mgd_omni_init.py guest/opt/mgd/test_mgd_omni_selftest.py tools/test_brainvm_install.py 2>&1 | tail -1 | grep -E "^[0-9]+ passed" && echo GUEST_UNITS_OK'
  EXPECT: GUEST_UNITS_OK
  EVIDENCE: 17 passed (init, selftest, installer)

- [x] G4: no provider key value in any repo file, backup dir or host log
  CHECK: python3 tools/brainvm-leakcheck.py
  EXPECT: LEAK_FREE
  EVIDENCE: LEAK_FREE files=618 values=33

- [x] G5: the host's own api-omni-brain is untouched (same start time, still answers)
  CHECK: bash -c 'systemctl --user show api-omni-brain.service -p ActiveEnterTimestamp --value | grep -q "11:39:44" && curl -s -m 5 -o /dev/null -w "%{http_code}" http://127.0.0.1:8799/health | grep -q 200 && echo HOST_BRAIN_UNTOUCHED'
  EXPECT: HOST_BRAIN_UNTOUCHED
  EVIDENCE: ActiveEnterTimestamp 11:39:44, /health 200 (pid 2254 untouched)

- [x] G6: test VM from the patched image copy: brain answers in the guest, no host brain, proxy denies/allows right, a real model call works
  CHECK: bash tools/brainvm-testvm.sh log
  EXPECT: MGD-OMNI-SELFTEST DONE pass=6 fail=0
  EVIDENCE: console: MGD-OMNI-SELFTEST DONE pass=6 fail=0 (tls verified TLSv1.3, model-call groq/allam-2-7b), 2026-12-15 17:2x

- [x] G7: the proxy log of that run shows hosts only and at least one deny
  CHECK: python3 tools/brainvm-leakcheck.py --egress-log ~/mgd-test-brainvm/eos/run/egress.log
  EXPECT: EGRESS_LOG_OK
  EVIDENCE: EGRESS_LOG_OK allow=138 deny=2

- [x] G8: the installer's ROLLBACK.sh restores the test image (new files gone, relay link back)
  CHECK: bash tools/brainvm-rollback-check.sh ~/mgd/backups/rootfs-mgd.pre-brainvm-20261215.img
  EXPECT: ROLLBACK_OK
  EVIDENCE: ROLLBACK_OK against rootfs-mgd.pre-brainvm-20261215.img

- [ ] L1: LIVE after restart: GUI reaches the in-VM brain and the boot self-test passed
  CHECK: bash -c 'bin/mgd selftest | grep "DONE pass=6 fail=0" && echo LIVE_SELFTEST_OK'
  EXPECT: LIVE_SELFTEST_OK

- [ ] L2: LIVE: the host brain forward is gone (no guestfwd 8799 in the running qemu)
  CHECK: bash -c '! tr "\0" " " </proc/$(cat ~/mgd/eos/run/qemu.pid)/cmdline | grep -q "tcp:10.0.2.100:8799" && echo NO_HOST_FORWARD'
  EXPECT: NO_HOST_FORWARD

- [ ] L3: LIVE: the outer smallH (host immune) still answers through the host brain
  CHECK: bash -c 'curl -s -m 20 http://127.0.0.1:8799/v1/models -H "x-api-key: $(cat ~/mgd/secret/omni.key)" | grep -q omnipool-smallh && echo OUTER_SMALLH_OK'
  EXPECT: OUTER_SMALLH_OK
