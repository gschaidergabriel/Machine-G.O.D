#!/usr/bin/env bash
# CHECK omni: the harness inside the VM gets a real model answer through the omnipool (no local model)
# a free-pool model sometimes answers with an empty text (rc 0, measured 11.12. 17:30, next call fine): up to 3 tries, each must be a real round trip
. "$(dirname "$0")/lib.sh"; need_up
for try in 1 2 3; do
  r="$(curl -sf -m 150 "$GUI/api/selftest")" || fail "selftest http"
  echo "$r" | python3 -c 'import sys,json;d=json.load(sys.stdin);assert "pong" in d["text"].lower(),d' 2>/dev/null && { echo OMNI_OK; exit 0; }
done
fail "selftest: $r"
