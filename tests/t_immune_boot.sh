#!/usr/bin/env bash
# CHECK immune_boot: the immune daemon does not restart the GUI (or the relay) while it is still booting (acceptance units pass, then a real boot shows no restart incident)
# 72h rules: with MGD_TEST_KEEP_VM=1 (run against the live VM, no mgd down/up) this check is skipped: needs a real VM boot. It then reports SKIP_LIVE and the run is PENDING_VM, not PASS.
[ "${MGD_TEST_KEEP_VM:-}" = 1 ] && { echo "SKIP_LIVE: needs a real VM boot"; exit 0; }
. "$(dirname "$0")/lib.sh"
python3 "$ROOT/guest/opt/mgd/test_mgd_immune.py" 2>/dev/null | tail -1 | python3 -c 'import sys,json;d=json.load(sys.stdin);bad=[k for k,v in d.items() if v[0]!="PASS"];sys.exit(0 if not bad and len(d)>=5 else 1)' || fail "mgd-immune unit tests"
t0=$(date +%s); need_up
sleep 60                                              # several immune ticks (10 s each) after the GUI answers
curl -sf -m 10 "$GUI/api/immune" | python3 -c '
import sys, json
t0 = int(sys.argv[1])
d = json.load(sys.stdin)
bad = [i for i in d["incidents"] if i["ts"] >= t0 and i["event"] in ("restart", "circuit_open")]
assert not bad, bad
assert len(d["dienste"]) == 4 and all(v == "gruen" for v in d["dienste"].values()), d["dienste"]' "$t0" || fail "boot restart or unit not green: $(curl -s -m 10 "$GUI/api/immune" | head -c 500)"
echo IMMUNE_BOOT_OK
