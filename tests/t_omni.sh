#!/usr/bin/env bash
# CHECK omni: the harness inside the VM gets a real model answer through the omnipool (no local model)
. "$(dirname "$0")/lib.sh"; need_up
r="$(curl -sf -m 150 "$GUI/api/selftest")" || fail "selftest http"
echo "$r" | python3 -c 'import sys,json;d=json.load(sys.stdin);assert "pong" in d["text"].lower(),d' || fail "selftest: $r"
echo OMNI_OK
