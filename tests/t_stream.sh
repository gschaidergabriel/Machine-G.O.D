#!/usr/bin/env bash
# CHECK Consciousness Stream tab: tab order, /api/cdaemon/stream API, seeded thoughts, gwt mode toggle requires X-MGD
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
T=$(mktemp -d)
PORT=${MGD_TEST_PORT:-8900}
G=http://127.0.0.1:$PORT
fail() { echo "FAIL: $*" >&2; kill "${PID:-0}" 2>/dev/null; rm -rf "$T"; exit 1; }
mkdir -p "$T/home/.local/share/agentzero" "$T/opt"   # the GWT store lives in the guest unified.db there
ln -s "$ROOT/app/vendor" "$T/opt/vendor"
curl -sf -m 1 "$G/health" >/dev/null && { echo "FAIL: port $PORT already in use (stale GUI?)" >&2; rm -rf "$T"; exit 1; }
# seed a minimal cdaemon.db with events table and some rows
DBDIR="$T/home/.local/share/gwt-immune"
mkdir -p "$DBDIR"
sqlite3 "$DBDIR/cdaemon.db" "
CREATE TABLE frames(frame_id INTEGER PRIMARY KEY AUTOINCREMENT, parent_id INTEGER, state_version INTEGER, state_hash TEXT, budget TEXT, policy_version TEXT, payload TEXT, ts REAL);
CREATE TABLE events(event_id INTEGER PRIMARY KEY AUTOINCREMENT, frame_id INTEGER, kind TEXT, payload TEXT, ts REAL);
INSERT INTO events(frame_id, kind, payload, ts) VALUES (1, 'reflection', '{\"text\":\"first thought\"}', 1000.0);
INSERT INTO events(frame_id, kind, payload, ts) VALUES (1, 'loop', '{\"name\":\"sensor\"}', 1001.0);
INSERT INTO events(frame_id, kind, payload, ts) VALUES (2, 'reflection', '{\"text\":\"second <b>bold</b> thought\"}', 1002.0);
INSERT INTO events(frame_id, kind, payload, ts) VALUES (2, 'focus', '{\"channel\":\"body\"}', 1003.0);
"
MGD_GUI_PORT=$PORT MGD_HOME_DIR="$T/home" MGD_OPT_DIR="$T/opt" MGD_TERM_MG_CMD=bash python3 "$ROOT/guest/opt/mgd/mgd-gui.py" >"$T/gui.log" 2>&1 & PID=$!
for _ in $(seq 1 20); do curl -sf -m 1 "$G/health" >/dev/null && break; sleep 0.5; done
P=$(curl -sf "$G/") || fail "no page"

# 1. page has Consciousness Stream tab after Free API and before Settings
echo "$P" | grep -q 'data-t="stream">Consciousness Stream' || fail "Stream tab missing"
# check order: Free API then Stream then Settings
echo "$P" | grep -Eq 'data-t="roles">Free API</div><div class="tab[^"]*" data-t="stream">Consciousness Stream</div>' || fail "Stream tab not directly after Free API"

# 2. /api/cdaemon/stream answers 200 with keys items and last on a fresh home
curl -sf "$G/api/cdaemon/stream" | python3 -c 'import sys,json; d=json.load(sys.stdin); assert "items" in d and "last" in d, d' || fail "stream endpoint missing keys"

# 3. seed thoughts and verify stream returns them
# 3a. ascending order, all items
curl -sf "$G/api/cdaemon/stream" | python3 -c '
import sys,json
d=json.load(sys.stdin)
ids=[i["id"] for i in d["items"]]
assert ids==sorted(ids), "not ascending: "+str(ids)
kinds=[i["kind"] for i in d["items"]]
assert "reflection" in kinds and "loop" in kinds and "focus" in kinds, "missing kinds: "+str(kinds)
texts=[i["text"] for i in d["items"]]
assert any("<b>" in t for t in texts), "html not preserved: "+str(texts)
print("OK ascending")
' || fail "stream not ascending or missing kinds"

# 3b. after=<id> returns only newer ones
curl -sf "$G/api/cdaemon/stream?after=2" | python3 -c '
import sys,json
d=json.load(sys.stdin)
ids=[i["id"] for i in d["items"]]
assert ids==[3,4], "after not respected: "+str(ids)
print("OK after filter")
' || fail "after filter failed"

# 3c. limit is honoured
curl -sf "$G/api/cdaemon/stream?limit=2" | python3 -c '
import sys,json
d=json.load(sys.stdin)
assert len(d["items"])==2, "limit not honoured: "+str(len(d["items"]))
print("OK limit")
' || fail "limit not honoured"

# 3d. text with <b> comes back unchanged as plain JSON text
curl -sf "$G/api/cdaemon/stream" | python3 -c '
import sys,json
d=json.load(sys.stdin)
found=False
for i in d["items"]:
    if "<b>" in i["text"]:
        found=True
        assert i["text"]=="second <b>bold</b> thought", "text changed: "+i["text"]
        break
assert found, "bold text not found"
print("OK html preserved")
' || fail "html text not preserved"

# 4. POST /api/gwt/mode?set=active without X-MGD header is refused
[ "$(curl -s -o /dev/null -w %{http_code} -X POST "$G/api/gwt/mode?set=active")" = 404 ] || fail "mode POST without X-MGD accepted"
# with X-MGD it should work (200)
curl -sf -X POST -H "X-MGD: 1" "$G/api/gwt/mode?set=active" | python3 -c 'import sys,json; d=json.load(sys.stdin); assert d["mode"]=="active", d' || fail "mode POST with X-MGD failed"

kill $PID
rm -rf "$T"
echo STREAM_OK