#!/usr/bin/env bash
# Switch check for bin/mgd (Rust UI vs Python desk) WITHOUT touching the production desk port 8867:
# loads the real desk_up/desk_down/rust_enabled functions from bin/mgd and runs them on a test port in a temp MGD_HOME.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d /var/tmp/mgd-switch-XXXX)"; TP=${1:-8869}; fail=0
ok() { echo "ok   $1"; }; bad() { echo "FAIL $1"; fail=1; }
# extract the functions (no main dispatch) into a sourceable file
awk '/^rust_enabled\(\)/,/^desk_enabled\(\)/{print} /^desk_dir\(\)/{print} /^desk_up\(\)/,/^}/{print} /^desk_down\(\)/,/^}/{print}' "$ROOT/bin/mgd" > "$T/fn.sh"
run() { # $1 = MGD_UI value or "-" ; prints the server kind
  ( export ROOT MGD_HOME="$T/home" DESKPORT="$TP" PORT=8861 RUN="$T/run"; mkdir -p "$MGD_HOME" "$RUN"
    [ "$1" = "-" ] && unset MGD_UI || export MGD_UI="$1"
    [ -n "${2:-}" ] && touch "$MGD_HOME/ui_rust"
    source "$T/fn.sh"
    if desk_enabled; then desk_up && { curl -sf -m3 "http://127.0.0.1:$TP/rustui/status" >/dev/null && echo rust || echo python; } || echo failed; else echo off; fi
    desk_down; for _ in $(seq 1 20); do curl -sf -m1 "http://127.0.0.1:$TP/healthz" >/dev/null 2>&1 || break; sleep 0.25; done )
}
[ "$(run -)" = off ] && ok "default: nothing changes (no flag = desk off exactly as before)" || bad "default"
[ "$(run desk)" = python ] && ok "MGD_UI=desk starts the Python desk" || bad "MGD_UI=desk"
r="$(run rust)"; echo "run rust -> $r"; [ "$r" = rust ] && ok "MGD_UI=rust starts the Rust server on the same port" || bad "MGD_UI=rust"
rm -f "$T/home/ui_rust"; [ "$(run - flag)" = rust ] && ok "flag file ui_rust starts the Rust server" || bad "flag file"
rm -rf "$T/home"; [ "$(run classic flag)" = off ] && ok "MGD_UI=classic beats the flag file" || bad "classic override"
rm -rf "$T"
if curl -sf -m2 "http://127.0.0.1:$TP/healthz" >/dev/null 2>&1; then bad "test server still running"; fi
[ $fail = 0 ] && echo "SWITCH-CHECK-PASS" || echo "SWITCH-CHECK-FAIL"; exit $fail
