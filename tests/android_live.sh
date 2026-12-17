#!/usr/bin/env bash
# Starts a REAL bridge process on two free loopback ports with a scratch home and checks the security split. Prints ANDROID_LIVE_OK on success.
set -u
cd "$(dirname "$0")/.."
T="$(mktemp -d)"; trap 'kill $PID 2>/dev/null; rm -rf "$T"' EXIT
read UP AP < <(python3 -c 'import socket;s=[socket.socket() for _ in (0,1)];[x.bind(("127.0.0.1",0)) for x in s];print(*[x.getsockname()[1] for x in s])')
HOME="$T" MGD_ANDROID_NO_WELT_DB=1 python3 -I sync/mgd_android.py serve "$UP" "$AP" >"$T/log" 2>&1 & PID=$!
for _ in $(seq 1 40); do curl -sf -m 1 "http://127.0.0.1:$UP/health" >/dev/null && break; sleep 0.25; done
curl -sf "http://127.0.0.1:$UP/health" | grep -q '"user"' || { echo "user port not up"; cat "$T/log"; exit 1; }
curl -sf "http://127.0.0.1:$AP/health" | grep -q '"agent"' || { echo "agent port not up"; exit 1; }
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'X-MGD: 1' -H 'Content-Type: application/json' -d '{}' "http://127.0.0.1:$AP/android/approve")
[ "$code" = 403 ] || { echo "agent port allowed approve ($code)"; exit 1; }
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' -d '{}' "http://127.0.0.1:$UP/android/phone/stop")
[ "$code" = 403 ] || { echo "POST without X-MGD accepted ($code)"; exit 1; }
code=$(curl -s -o /dev/null -w '%{http_code}' -H 'Host: evil.example' "http://127.0.0.1:$UP/health")
[ "$code" = 403 ] || { echo "bad Host accepted ($code)"; exit 1; }
curl -sf "http://127.0.0.1:$UP/android/status" | grep -q '"installed": false' || { echo "status wrong (installed must be false in an empty home)"; exit 1; }
echo ANDROID_LIVE_OK
