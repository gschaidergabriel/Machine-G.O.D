#!/usr/bin/env bash
# CHECK epq: the EPQ (gefuehl) layer runs in the guest: hook produces the Befinden line, state lives on the persistent brain disk, all selftests pass (>=128; live 129 on 11.12.), hooks wired
. "$(dirname "$0")/lib.sh"; need_up
curl -sf -m 60 "$GUI/api/epq?probe=1" | python3 -c '
import sys, json
d = json.load(sys.stdin)
assert d["ok"] and "Befinden" in d["hook_output"] and d["on_brain_disk"], d
assert {"SessionStart", "UserPromptSubmit", "PostToolUse", "PostToolUseFailure"} <= set(d["hook_events"]), d["hook_events"]
assert "precision" in d["charakter"] and "Anker" in d["charakter"], d["charakter"]' || fail "epq status/hook"
curl -sf -m 200 "$GUI/api/epq/selftest" | python3 -c '
import sys, json, re
d = json.load(sys.stdin)
m = re.search(r"SELFTEST OK \((\d+) Tests\)", d.get("result", ""))
assert d["ok"] and m and int(m.group(1)) >= 128, d' || fail "epq selftest"
echo EPQ_OK
