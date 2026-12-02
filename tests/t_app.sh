#!/usr/bin/env bash
# CHECK app: desktop entry exists and `mgd open` brings up VM + a normal Chrome window of class MGD
. "$(dirname "$0")/lib.sh"; cleanup; trap 'pkill -f -- "--class=MGD" 2>/dev/null; cleanup' EXIT
for f in "$HOME/.local/share/applications/mgd.desktop" "$HOME/Desktop/mgd.desktop"; do
  grep -q "^Exec=.*bin/mgd open" "$f" 2>/dev/null || fail "desktop entry: $f"
done
"$MGD" open >/tmp/mgd-test-open.log 2>&1 || { tail -5 /tmp/mgd-test-open.log >&2; fail "mgd open rc!=0"; }
for _ in $(seq 1 60); do pgrep -af -- "--class=MGD" | grep -F -- "--user-data-dir=$MGD_HOME/chrome" | grep -qF -- "http://127.0.0.1:$MGD_GUI_PORT" && { echo APP_OK; exit 0; }; sleep 1; done
fail "no MGD app window process"
