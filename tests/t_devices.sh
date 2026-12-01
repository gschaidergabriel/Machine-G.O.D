#!/usr/bin/env bash
# CHECK Settings > Devices: Retina device approvals (video/audio, token shown once, blocked until approved) and the Okulus reflection log. GUI started locally, no VM.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
T=$(mktemp -d)
PORT=${MGD_TEST_PORT:-8901}
G=http://127.0.0.1:$PORT
PID=
fail() { echo "FAIL: $*" >&2; [ -n "$PID" ] && kill "$PID" 2>/dev/null; rm -rf "$T"; exit 1; }
mkdir -p "$T/home/.local/share/agentzero" "$T/opt"   # the GWT store lives in the guest unified.db there
ln -s "$ROOT/app/vendor" "$T/opt/vendor"
curl -sf -m 1 "$G/health" >/dev/null && fail "port $PORT already in use (stale GUI?)"
MGD_GUI_PORT=$PORT MGD_HOME_DIR="$T/home" MGD_OPT_DIR="$T/opt" MGD_TERM_MG_CMD=bash python3 "$ROOT/guest/opt/mgd/mgd-gui.py" >"$T/gui.log" 2>&1 & PID=$!
for _ in $(seq 1 20); do curl -sf -m 1 "$G/health" >/dev/null && break; sleep 0.5; done
post() { curl -s -o "$T/out.json" -w '%{http_code}' -X POST -H 'X-MGD: 1' -H 'Content-Type: application/json' "$G$1" -d "$2"; }
js() { local code=$1; shift; python3 -c 'import sys,json; d=json.load(open(sys.argv[1])); '"$code" "$T/out.json" "$@"; }

# 1. the page offers the Devices button and both sections of the subpage
P=$(curl -sf "$G/") || fail "no page"
for w in '"Devices"' 'RETINA DEVICES' 'OKULUS REFLECTIONS'; do echo "$P" | grep -qF "$w" || fail "page lacks $w"; done

# 2. fresh home: no devices, no error
curl -sf "$G/api/retina/devices" >"$T/out.json" || fail "devices GET"
js 'assert d["devices"]==[] and "error" not in d, d' || fail "fresh list"

# 3. register: refused without X-MGD; with it -> id + token; listed blocked, modality video, no token material in the list
[ "$(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' "$G/api/retina/register" -d '{"name":"cam1","modality":"video"}')" = 404 ] || fail "register without X-MGD accepted"
[ "$(post /api/retina/register '{"name":"","modality":"video"}')" = 400 ] || fail "empty name accepted"
[ "$(post /api/retina/register '{"name":"cam1","modality":"smell"}')" = 400 ] || fail "bad modality accepted"
[ "$(post /api/retina/register '{"name":"cam1","modality":"video"}')" = 200 ] || fail "register"
ID=$(js 'print(d["id"])'); TOK=$(js 'print(d["token"])'); [ -n "$ID" ] && [ ${#TOK} -ge 16 ] || fail "no id/token"
[ "$(post /api/retina/register '{"name":"mic1","modality":"audio"}')" = 200 ] || fail "register audio"
curl -sf "$G/api/retina/devices" >"$T/out.json"
js 'import sys; v=[x for x in d["devices"] if x["id"]==sys.argv[2]][0]; assert v["approved"] is False and v["modality"]=="video" and v["name"]=="cam1", v; assert sorted(x["modality"] for x in d["devices"])==["audio","video"], d' "$ID" || fail "list after register"
grep -q "$TOK" "$T/out.json" && fail "token in list response"
grep -q token_sha256 "$T/out.json" && fail "token hash in list response"

# 4. a blocked device cannot feed; after approval it can; a wrong token never can; revoke blocks again
push() { post /api/retina/push "{\"id\":\"$ID\",\"token\":\"$1\",\"text\":\"a person at the desk\"}"; }
[ "$(push "$TOK")" = 403 ] || fail "blocked device could push"
[ "$(post /api/retina/device '{"id":"nope","approved":true}')" = 404 ] || fail "unknown id not 404"
[ "$(post /api/retina/device "{\"id\":\"$ID\",\"approved\":true}")" = 200 ] || fail "approve"
[ "$(push "$TOK")" = 200 ] || fail "approved device could not push"
[ "$(push wrongtoken)" = 403 ] || fail "wrong token accepted"
[ "$(post /api/retina/device "{\"id\":\"$ID\",\"approved\":false}")" = 200 ] || fail "revoke"
[ "$(push "$TOK")" = 403 ] || fail "revoked device could push"

# 5. the clear token is nowhere on disk
grep -rqF "$TOK" "$T/home" && fail "clear token stored on disk"
[ -f "$T/home/.machine-god/retina/devices.json" ] || fail "devices.json missing"

# 6. Okulus log: empty at first, then the stored judgements ascending; `after` returns only newer ones
curl -sf "$G/api/gwt/okulus" >/dev/null || fail "okulus status"
curl -sf "$G/api/gwt/okulus/log" >"$T/out.json" || fail "okulus log"
js 'assert d["items"]==[] and d["last"]==0, d' || fail "fresh okulus log"
python3 - "$T/home/.local/share/gwt-immune/okulus.db" <<'EOF' || fail "seed okulus"
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
for i in range(1, 4):
    c.execute("INSERT INTO okulus_urteil(ts, tick, relevanz, konfidenz, kurz, warum, modell, ms) VALUES(?,?,?,?,?,?,?,?)", (1000.0 + i, i, 0.5, 0.25, "kurz %d <b>" % i, "warum %d" % i, "m", 1))
c.commit()
EOF
curl -sf "$G/api/gwt/okulus/log" >"$T/out.json"
js 'assert [i["kurz"] for i in d["items"]]==["kurz 1 <b>","kurz 2 <b>","kurz 3 <b>"] and d["items"][0]["warum"]=="warum 1" and d["items"][0]["relevanz"]==0.5 and d["items"][0]["konfidenz"]==0.25, d; print(d["items"][0]["id"])' >"$T/first" || fail "okulus log content"
curl -sf "$G/api/gwt/okulus/log?after=$(cat "$T/first")" >"$T/out.json"
js 'assert [i["kurz"] for i in d["items"]]==["kurz 2 <b>","kurz 3 <b>"], d' || fail "okulus after filter"
curl -sf "$G/api/gwt/okulus/log?limit=1" >"$T/out.json"
js 'assert [i["kurz"] for i in d["items"]]==["kurz 3 <b>"], d' || fail "okulus limit returns the newest"

kill $PID
rm -rf "$T"
echo PASS t_devices
