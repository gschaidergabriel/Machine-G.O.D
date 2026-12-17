#!/usr/bin/env bash
# Endabnahme der Host-Ebene: gebaute Seite + Skin + Rust-Server + Herzschlag. Ausgabe LIVE_CHECK_PASS nur wenn alles stimmt.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT" || exit 1
fail() { echo "LIVE_CHECK_FAIL: $*"; exit 1; }
python3 desk/build.py >/dev/null || fail "build.py"
(cd desk/src && for t in md store palette intro intro2 introsound vocab style omni; do node $t.test.js >/dev/null 2>&1 || exit 1; done) || fail "JS-Tests"
BIN="$ROOT/rust/target/release/mgd-desk"; [ -x "$BIN" ] || (cd rust && nice cargo build --release >/dev/null 2>&1) || fail "cargo build"
PORT=$((20000 + RANDOM % 20000)); "$BIN" "$PORT" 1 "$ROOT/desk" >/dev/null 2>&1 & PID=$!
trap 'kill $PID 2>/dev/null' EXIT; sleep 0.6
code() { curl -s -o /dev/null -w '%{http_code}' -m 5 "$@"; }
[ "$(code http://127.0.0.1:$PORT/healthz)" = 200 ] || fail "healthz"
[ "$(code http://127.0.0.1:$PORT/)" = 200 ] || fail "Seite"
curl -s -m 5 http://127.0.0.1:$PORT/ | grep -q 'id="p-loop"' || fail "Loop-Pane fehlt in der ausgelieferten Seite"
curl -s -m 5 http://127.0.0.1:$PORT/ | grep -q 'class="sk-eye"' || fail "Skelett-Emblem fehlt"
[ "$(code http://127.0.0.1:$PORT/skin/classic.css)" = 200 ] || fail "skin css"
curl -s -m 5 http://127.0.0.1:$PORT/ | grep -q 'id="wkBody"' || fail "Modul-Buehne (wk) fehlt"
for a in android.js android.css; do [ "$(code http://127.0.0.1:$PORT/skin/$a)" = 200 ] || fail "skin $a"; done
curl -s -m 5 http://127.0.0.1:$PORT/ | grep -q 'MGOmni' || fail "Omnisearchy-Modul fehlt"
[ "$(code http://127.0.0.1:$PORT/skin/classic.js)" = 200 ] || fail "skin js"
curl -s -m 5 http://127.0.0.1:$PORT/skin/classic.js | grep -q MGVocab || fail "Wortliste im Skin"
[ "$(code -H 'Host: evil.test' http://127.0.0.1:$PORT/)" != 200 ] || fail "Host-Waechter"
[ "$(code http://127.0.0.1:$PORT/skin/..%2Findex.html)" != 200 ] || fail "Pfad-Ausbruch"
c=$(code http://127.0.0.1:$PORT/classic/); case "$c" in 502|503|504) ;; *) fail "/classic/ ohne GUI sollte 5xx sein, war $c";; esac
python3 tests/rust_desk_check.py 2>&1 | grep -q RUST_DESK_PASS || fail "rust_desk_check"
python3 tests/heart_check.py 2>&1 | grep -q HEART_CHECK_PASS || fail "heart_check"
echo LIVE_CHECK_PASS
