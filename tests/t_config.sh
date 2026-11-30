#!/usr/bin/env bash
# CHECK config: the guest loaded the ported configuration; exclusions are listed; no vault material; no local-model process
. "$(dirname "$0")/lib.sh"; need_up
c="$(curl -sf -m 60 "$GUI/api/config")" || fail "config http"
echo "$c" | python3 -c '
import sys,json;d=json.load(sys.stdin)
assert d["hooks_loaded"]>=10,d
assert d["skills_loaded"]>=12,d
assert d["claude_md"] is True,d
assert d["local_model_processes"]==0,d
assert isinstance(d["excluded"],list) and len(d["excluded"])>=1,d
' || fail "config content: $c"
grep -q -E "." "$MGD_HOME/stage/LOCAL_MODEL_EXCLUDED.md" || fail "exclusion report empty"
if grep -r -l -E "gho_[A-Za-z0-9]{20}|sk-[A-Za-z0-9]{30}|nvapi-[A-Za-z0-9_-]{20}" "$MGD_HOME/stage/home-mg" 2>/dev/null | head -1 | grep -q .; then fail "secret-like token in staged config"; fi
echo CONFIG_OK
