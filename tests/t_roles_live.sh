#!/usr/bin/env bash
# CHECK roles_live: in the VM the free-API roles view lists head/vorstufe/okulus with a current model, a probe makes a real call, a respawn changes the head's model after a real proof call
# 72h rules: with MGD_TEST_KEEP_VM=1 (run against the live VM, no mgd down/up) this check is skipped: respawns the live head role (changes the owner's running model). It then reports SKIP_LIVE and the run is PENDING_VM, not PASS.
[ "${MGD_TEST_KEEP_VM:-}" = 1 ] && { echo "SKIP_LIVE: respawns the live head role (changes the owner's running model)"; exit 0; }
. "$(dirname "$0")/lib.sh"; need_up
R() { curl -sf -m 60 -H 'X-MGD: 1' "$@"; }
R "$GUI/api/omni/roles" | python3 -c '
import sys, json
d = json.load(sys.stdin)
r = {x["id"]: x for x in d["roles"]}
assert d["pool"]["ok"] and set(r) >= {"head", "vorstufe", "okulus"}, d
assert all(x["current"] and x["current"]["model"] for x in r.values()), d' || fail "roles view: $(R "$GUI/api/omni/roles" | head -c 400)"
R -X POST "$GUI/api/omni/probe?role=okulus" | python3 -c 'import sys,json;d=json.load(sys.stdin);assert d["ok"] and d["ms"]>0,d' || fail "probe okulus"
out=$(R -X POST "$GUI/api/omni/respawn?role=head") || fail "respawn head request"
old=$(echo "$out" | python3 -c '
import sys, json
d = json.load(sys.stdin)
assert d["ok"] and d["to"] != d["from"] and d["probe"]["ok"], d
print(d["from"])') || fail "respawn head: $out"
R "$GUI/api/omni/roles" | python3 -c '
import sys, json
h = [x for x in json.load(sys.stdin)["roles"] if x["id"] == "head"][0]
assert h["current"]["model"] != sys.argv[1] and any(b["model"] == sys.argv[1] for b in h["banned"]), h' "$old" || fail "head did not change"
echo ROLES_LIVE_OK
