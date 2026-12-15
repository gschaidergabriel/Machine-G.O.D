#!/usr/bin/env bash
# CHECK app: desktop entry exists and `mgd open` brings up VM + an app window of class MGD (classic GUI port, or the Desk port when ~/mgd/desk.on exists)
# 72h rules: never stops the VM and never kills a window it did not start (the owner's own MGD window may be open): the test only calls the idempotent `mgd open`
# (a second call starts nothing when a window exists) and looks for the window. MGD_TEST_KEEP_VM=1 is implied.
. "$(dirname "$0")/lib.sh"
export MGD_TEST_KEEP_VM=1
had=$(pgrep -af -- "--class=MGD" | grep -c -- "--app=http" || true)
[ "$had" = 0 ] && trap 'pkill -f -- "--class=MGD" 2>/dev/null' EXIT      # only a window THIS test started is closed again
for f in "$HOME/.local/share/applications/mgd.desktop" "$HOME/Desktop/mgd.desktop"; do
  grep -q "^Exec=.*bin/mgd open" "$f" 2>/dev/null || fail "desktop entry: $f"
done
"$MGD" open >/tmp/mgd-test-open.log 2>&1 || { tail -5 /tmp/mgd-test-open.log >&2; fail "mgd open rc!=0"; }
UIPORT="$MGD_GUI_PORT"; [ "${MGD_UI:-}" = desk ] || { [ "${MGD_UI:-}" != classic ] && [ -f "$MGD_HOME/desk.on" ]; } && UIPORT="${MGD_DESK_PORT:-8867}"
for _ in $(seq 1 60); do pgrep -af -- "--class=MGD" | grep -q -- "--app=http://127.0.0.1:$UIPORT" && { echo APP_OK; exit 0; }; sleep 1; done
fail "no MGD app window process (expected --app=http://127.0.0.1:$UIPORT)"
