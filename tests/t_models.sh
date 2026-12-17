#!/usr/bin/env bash
# CHECK models: default model is omnipool-smallh, the catalog is grouped (anthropic, omnibrain, providers), a click-equivalent switch persists and reverts, connector switches exist
# 72h rules: with MGD_TEST_KEEP_VM=1 (run against the live VM, no mgd down/up) this check is skipped: switches the live default model for a moment. It then reports SKIP_LIVE and the run is PENDING_VM, not PASS.
[ "${MGD_TEST_KEEP_VM:-}" = 1 ] && { echo "SKIP_LIVE: switches the live default model for a moment"; exit 0; }
. "$(dirname "$0")/lib.sh"; need_up
J() { curl -sf -m 60 "$@"; }
J "$GUI/api/models" | python3 -c '
import sys, json
d = json.load(sys.stdin); g = [x["group"] for x in d["groups"]]
assert d["current"] == d["default"] == "omnipool-smallh", d["current"]
assert g[:2] == ["anthropic", "omnibrain"] and d["ok"] and len(g) >= 4, g
assert [m["id"] for m in d["groups"][0]["models"]][:1] == ["claude-sonnet-5-5"]' || fail "models catalog"
J -X POST -H "X-MGD: 1" "$GUI/api/model?set=claude-opus-5-5" >/dev/null || fail "switch model"
J "$GUI/api/models" | grep -q '"current": "claude-opus-5-5"' || fail "switch not persisted"
J -X POST -H "X-MGD: 1" "$GUI/api/model?set=claude-sonnet-5-5" >/dev/null || fail "switch back"
J -X POST "$GUI/api/model?set=claude-opus-5-5" >/dev/null && fail "switch without X-MGD header was accepted"
J "$GUI/api/connectors" | python3 -c 'import sys,json;d=json.load(sys.stdin);assert set(d)>={"chatgpt","grok"},d' || fail "connectors"
echo MODELS_OK
