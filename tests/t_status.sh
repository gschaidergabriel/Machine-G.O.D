#!/usr/bin/env bash
# CHECK status: the guest answers status.claude.com itself (no 'could not connect to the internet' warning), reports the omnipool state, and the terminal bar has clickable chips
. "$(dirname "$0")/lib.sh"; need_up
curl -sf -m 20 "$GUI/api/status-check" | python3 -c '
import sys, json
d = json.load(sys.stdin)
assert d["ok"] and d["indicator"] == "none" and set(d["components"].values()) == {"operational"}, d' || fail "status-check"
curl -sf -m 10 "$GUI/" | grep -q "function barLinks" || fail "bar link provider missing"
curl -sf -m 10 "$GUI/" | grep -q 'BAR=\[\["/mode "' || fail "bar menus missing"
echo STATUS_OK
