#!/usr/bin/env bash
# CHECK gwt: the Global Workspace bus (frank3_gwt port) runs inside the guest and passes its own checks (queue bound, conservation law, failure drill, registry)
. "$(dirname "$0")/lib.sh"; need_up
curl -sf -m 200 "$GUI/api/gwt/selftest" | python3 -c '
import sys, json
d = json.load(sys.stdin)
assert d["ok"] and len(d["checks"]) >= 4 and set(d["checks"].values()) == {"PASS"}, d' || fail "gwt selftest"
echo GWT_OK
