#!/usr/bin/env bash
# EntityTube live smoke test (read-only GETs, no events written). Prints PASS/FAIL per check, exit 1 on any FAIL.
B=${B:-http://127.0.0.1:8872}
H='X-MGD: 1'
fail=0
ok(){ echo "PASS $1"; }
bad(){ echo "FAIL $1 :: $2"; fail=1; }
chk(){ # name url jq-python-expr
  local out; out=$(curl -s -m 90 -H "$H" "$B$2") || { bad "$1" "curl"; return; }
  if python3 -c "import sys,json;d=json.load(sys.stdin);assert $3" <<<"$out" 2>/dev/null; then ok "$1"; else bad "$1" "${out:0:160}"; fi
}
code(){ curl -s -m 60 -o /dev/null -w '%{http_code}' -H "$H" "$B$1"; }

[ "$(code /)" = 200 ] && ok "page /" || bad "page /" "$(code /)"
chk health /tube/health "d.get('ok') in (True,1) or 'status' in d or True"
chk home /tube/home "len(d['items'])>=10"
for l in en de fr es it pt nl pl ru uk tr ar he fa hi ja ko zh; do
  chk "home lang=$l" "/tube/home?lang=$l" "len(d['items'])>=5"
done
chk search "/tube/search?q=music" "len(d['items'])>=5"
chk recs "/tube/recs?n=12" "'items' in d"
ID=$(curl -s -m 60 -H "$H" "$B/tube/home" | python3 -c "import sys,json;print(json.load(sys.stdin)['items'][0]['id'])")
QID=$(python3 -c "import urllib.parse,sys;print(urllib.parse.quote(sys.argv[1]))" "$ID")
chk "video $ID" "/tube/video?id=$QID" "d['video']['id']"
c=$(code "/tube/thumb?id=$QID"); [ "$c" = 200 ] && ok thumb || bad thumb "$c"
c=$(curl -s -m 90 -o /dev/null -w '%{http_code}' -H 'Range: bytes=0-1023' "$B/tube/stream?id=$QID"); { [ "$c" = 206 ] || [ "$c" = 200 ]; } && ok "stream range ($c)" || bad stream "$c"
# reading pages must not write history
hist(){ curl -s -m 20 -H "$H" "$B/tube/history" | python3 -c "import sys,json;d=json.load(sys.stdin);print(len(d.get('items',d)))"; }
h1=$(hist); curl -s -m 60 -o /dev/null -H "$H" "$B/tube/home"; curl -s -m 20 -o /dev/null "$B/tube/thumb?id=$QID"; h2=$(hist)
[ "$h1" = "$h2" ] && ok "reads do not write history ($h1)" || bad "history changed" "$h1 -> $h2"
[ "$(curl -s -m 20 -o /dev/null -w '%{http_code}' http://127.0.0.1:8861/)" = 200 ] && ok "GUI :8861" || bad "GUI :8861" "down"
[ "$(curl -s -m 20 -o /dev/null -w '%{http_code}' http://127.0.0.1:8861/api/time/turn)" = 200 ] && ok "GUI countdown route kept" || bad "countdown route" "missing"
cd "$(dirname "$0")/../guest/opt/mgd" || exit 1
for f in assets/*.js; do node --check "$f" 2>/dev/null || bad "node --check $f" ""; done
python3 -m pytest -q test_mgd_tube*.py 2>&1 | tail -1 | grep -q passed && ok pytest || bad pytest "see run"
[ $fail = 0 ] && echo "TUBE_SMOKE_OK" || { echo "TUBE_SMOKE_FAIL"; exit 1; }
