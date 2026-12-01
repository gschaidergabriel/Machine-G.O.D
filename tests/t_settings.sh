#!/usr/bin/env bash
# CHECK Settings tab: profile API, export API. GUI started locally with temp dirs for profile and unified.db
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
T=$(mktemp -d)
PORT=${MGD_TEST_PORT:-8898}
G=http://127.0.0.1:$PORT
PROF="$T/profile.json"
DB="$T/unified.db"
fail() { echo "FAIL: $*" >&2; kill "${PID:-0}" 2>/dev/null; rm -rf "$T"; exit 1; }
mkdir -p "$T/home" "$T/opt" "$T/tmp"
ln -s "$ROOT/app/vendor" "$T/opt/vendor"
curl -sf -m 1 "$G/health" >/dev/null && { echo "FAIL: port $PORT already in use (stale GUI?)" >&2; rm -rf "$T"; exit 1; }
# write a small sqlite db with a table and 3 rows
sqlite3 "$DB" "CREATE TABLE test (id INTEGER PRIMARY KEY, val TEXT); INSERT INTO test (val) VALUES ('a'), ('b'), ('c');"
TMPDIR="$T/tmp" MGD_GUI_PORT=$PORT MGD_HOME_DIR="$T/home" MGD_OPT_DIR="$T/opt" MGD_TERM_MG_CMD=bash MGD_PROFILE_FILE="$PROF" MGD_UNIFIED_DB="$DB" python3 "$ROOT/guest/opt/mgd/mgd-gui.py" >"$T/gui.log" 2>&1 & PID=$!
for _ in $(seq 1 20); do curl -sf -m 1 "$G/health" >/dev/null && break; sleep 0.5; done
P=$(curl -sf "$G/") || fail "no page"

# 1. page contains Settings tab after Free API
echo "$P" | grep -q 'data-t="settings">Settings' || fail "Settings tab missing"
# check order: Free API then Settings
echo "$P" | tr -d '\n' | grep -q 'data-t="roles">Free API.*data-t="settings">Settings' || fail "Settings tab not after Free API"

# 2. GET /api/profile on missing file -> name ""
curl -sf "$G/api/profile" | python3 -c 'import sys,json; d=json.load(sys.stdin); assert d["name"]=="" and d["lang"]=="" and d["path"]=="'"$PROF"'" and d["applied"]==True, d' || fail "profile GET missing file"

# 3. POST without X-MGD header is refused
[ "$(curl -s -o /dev/null -w %{http_code} -X POST "$G/api/profile" -H 'Content-Type: application/json' -d '{"name":"Ada","lang":"de"}')" = 404 ] || fail "POST without X-MGD accepted"
# POST with bad lang -> 400 and no file
[ "$(curl -s -o "$T/bad.json" -w %{http_code} -X POST -H 'X-MGD: 1' -H 'Content-Type: application/json' "$G/api/profile" -d '{"name":"Ada","lang":"EN!!"}')" = 400 ] || fail "bad lang not 400"
cat "$T/bad.json" | python3 -c 'import sys,json; d=json.load(sys.stdin); assert d["error"]=="lang must match ^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$", d' || fail "bad lang not rejected"
[ ! -f "$PROF" ] || fail "file created despite bad lang"

# 4. POST {"name":"Ada","lang":"de"} -> file has name, lang, user_id; pre-existing key "mode" survives second POST; file mode 600
curl -sf -X POST -H 'X-MGD: 1' -H 'Content-Type: application/json' "$G/api/profile" -d '{"name":"Ada","lang":"de"}' | python3 -c 'import sys,json; d=json.load(sys.stdin); assert d["name"]=="Ada" and d["lang"]=="de" and d["path"]=="'"$PROF"'" and d["applied"]==True, d' || fail "profile POST 1"
[ -f "$PROF" ] || fail "profile file not created"
python3 -c 'import json,os,stat; d=json.load(open("'"$PROF"'")); assert d["name"]=="Ada" and d["lang"]=="de" and "user_id" in d, d; m=stat.S_IMODE(os.stat("'"$PROF"'").st_mode); assert m==0o600, oct(m)' || fail "profile file content/mode"
# add a pre-existing key and POST again
python3 -c 'import json; d=json.load(open("'"$PROF"'")); d["mode"]="test"; json.dump(d, open("'"$PROF"'","w"))'
curl -sf -X POST -H 'X-MGD: 1' -H 'Content-Type: application/json' "$G/api/profile" -d '{"name":"Ada2","lang":"en-US"}' | python3 -c 'import sys,json; d=json.load(sys.stdin); assert d["name"]=="Ada2" and d["lang"]=="en-US", d' || fail "profile POST 2"
python3 -c 'import json; d=json.load(open("'"$PROF"'")); assert d["name"]=="Ada2" and d["lang"]=="en-US" and d["mode"]=="test" and "user_id" in d, d' || fail "pre-existing key not preserved"

# 5. export unified.db
# GET /api/export/info
curl -sf "$G/api/export/info" | python3 -c 'import sys,json; d=json.load(sys.stdin); assert d["path"]=="'"$DB"'" and d["exists"]==True and d["bytes"]>0, d' || fail "export info"
# GET /api/export/unified.db -> download has 3 rows, Content-Disposition header has pattern
curl -sfD "$T/headers" "$G/api/export/unified.db" -o "$T/export.db"
grep -qi 'content-disposition.*attachment.*filename="machine-god-unified-[0-9]\{8\}T[0-9]\{6\}Z\.db"' "$T/headers" || fail "Content-Disposition header missing or wrong pattern"
sqlite3 "$T/export.db" "SELECT COUNT(*) FROM test" | grep -q "^3$" || fail "export db missing rows"
# no temp export file left in temp dir
[ -z "$(ls -A "$T/tmp")" ] || fail "temp export file left behind"

# 6. without db file -> 404
rm -f "$DB"
curl -sf "$G/api/export/info" | python3 -c 'import sys,json; d=json.load(sys.stdin); assert d["exists"]==False, d' || fail "export info missing file"
[ "$(curl -s -o /dev/null -w %{http_code} "$G/api/export/unified.db")" = 404 ] || fail "export without db not 404"

kill $PID
rm -rf "$T"
echo PASS t_settings