#!/usr/bin/env bash
# CHECK omni tab: no VM needed. GUI started locally against the host omnipool: tabs are Machine God + Omni Brain (no Claude tab), /omni/ serves the omnibrain UI with rewritten URLs, POST without X-Omnipool is refused, term=claude is refused
set -u; ROOT="$(cd "$(dirname "$0")/.." && pwd)"; T=$(mktemp -d); PORT=${MGD_TEST_PORT:-8899}; G=http://127.0.0.1:$PORT
fail() { echo "FAIL: $*" >&2; kill "${PID:-0}" 2>/dev/null; exit 1; }
mkdir -p "$T/home" "$T/opt"; ln -s "$ROOT/app/vendor" "$T/opt/vendor"
MGD_GUI_PORT=$PORT MGD_HOME_DIR="$T/home" MGD_OPT_DIR="$T/opt" MGD_TERM_MG_CMD=bash ANTHROPIC_BASE_URL="${MGD_OMNI_URL:-http://127.0.0.1:8799}" python3 "$ROOT/guest/opt/mgd/mgd-gui.py" >"$T/gui.log" 2>&1 & PID=$!
for _ in $(seq 1 20); do curl -sf -m 1 "$G/health" >/dev/null && break; sleep 0.5; done
P=$(curl -sf "$G/") || fail "no page"
echo "$P" | grep -q 'data-t="omni">Omni Brain' || fail "omni tab missing"
echo "$P" | grep -q 'data-t="claude"' && fail "claude tab still present"
curl -sf "$G/omni/" | grep -q 'src="/omni/ui.js"' || fail "omni index not rewritten"
curl -sf "$G/omni/ui.js" | grep -q "fetch(\"/omni/api/\"" || fail "ui.js api path not rewritten"
[ "$(curl -s -o /dev/null -w %{http_code} -X POST "$G/omni/api/settings" -d '{}')" = 403 ] || fail "POST without header accepted"
[ "$(curl -s -o /dev/null -w %{http_code} -H 'Connection: Upgrade' -H 'Upgrade: websocket' -H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' "$G/ws?term=claude")" = 400 ] || fail "term=claude accepted"
kill $PID; rm -rf "$T"; echo OMNITAB_OK
