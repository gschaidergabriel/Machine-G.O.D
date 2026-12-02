#!/usr/bin/env bash
# CHECK `mgd open-window` (the window part of `mgd open`): a normal Chrome window, exact launch line, no --app/kiosk flags, not opened twice. Fake chrome, no VM.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
T=$(mktemp -d)
fail() { echo "FAIL: $*" >&2; pkill -f -- "--user-data-dir=$T/mgd/chrome" 2>/dev/null; rm -rf "$T"; exit 1; }
mkdir -p "$T/bin" "$T/mgd"
# stand-in for google-chrome: appends its argv (one per line, then ---) and stays up for a while like a real window
printf '#!/bin/sh\nfor a in "$@"; do printf "%%s\\n" "$a"; done >>"%s/argv"\necho --- >>"%s/argv"\nsleep 8\n' "$T" "$T" >"$T/bin/google-chrome"; chmod 755 "$T/bin/google-chrome"
PORT=8999
PATH="$T/bin:$PATH" MGD_HOME="$T/mgd" MGD_GUI_PORT=$PORT "$ROOT/bin/mgd" open-window || fail "open-window rc!=0"
for _ in $(seq 1 20); do [ -f "$T/argv" ] && grep -q -- '^---$' "$T/argv" && break; sleep 0.25; done
python3 - "$T/argv" "$T/mgd/chrome" "$PORT" <<'EOF' || fail "launch line"
import sys
a = open(sys.argv[1]).read().split("---\n")[0].split("\n")[:-1]
want = ["--class=MGD", "--user-data-dir=" + sys.argv[2], "--no-first-run", "--no-default-browser-check", "--new-window", "http://127.0.0.1:" + sys.argv[3]]
assert a == want, a
assert not any(x.startswith(("--app", "--kiosk", "--start-fullscreen", "--force-dark-mode")) for x in a), a
EOF
# already open: a second call must not start a second window
PATH="$T/bin:$PATH" MGD_HOME="$T/mgd" MGD_GUI_PORT=$PORT "$ROOT/bin/mgd" open-window || fail "second open-window rc!=0"
sleep 1
[ "$(grep -c -- '^---$' "$T/argv")" = 1 ] || fail "window opened twice"
# no launch line with --app anywhere in the launcher
grep -n -- '"--app' "$ROOT/bin/mgd" && fail "--app still in bin/mgd"
pkill -f -- "--user-data-dir=$T/mgd/chrome" 2>/dev/null
rm -rf "$T"
echo OPEN_OK
