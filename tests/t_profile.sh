#!/usr/bin/env bash
# CHECK Settings > Profile: extended profile API (old body still works, new fields validated server-side, unknown keys kept, mode 600),
# approval-gated system prompt of the Console (profile only with use_profile, derived age only with use_age), the subpage in the page. GUI started locally, no VM.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
T=$(mktemp -d)
PORT=${MGD_TEST_PORT:-8903}
G=http://127.0.0.1:$PORT
PROF="$T/profile.json"
PID=
fail() { echo "FAIL: $*" >&2; [ -n "$PID" ] && kill "$PID" 2>/dev/null; rm -rf "$T"; exit 1; }
mkdir -p "$T/home" "$T/opt"
ln -s "$ROOT/app/vendor" "$T/opt/vendor"
curl -sf -m 1 "$G/health" >/dev/null && fail "port $PORT already in use (stale GUI?)"
printf '#!/bin/sh\nprintf "%%s\\n" "$#" "$@" >"%s/argv.tmp" && mv "%s/argv.tmp" "%s/argv"\n' "$T" "$T" "$T" >"$T/console.sh"; chmod 755 "$T/console.sh"
console_start() { rm -f "$T/argv"; curl -s -o /dev/null -m 3 --http1.1 -H 'Connection: Upgrade' -H 'Upgrade: websocket' -H 'Sec-WebSocket-Version: 13' -H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' "$G/ws?term=mg"; for _ in $(seq 1 20); do [ -f "$T/argv" ] && return 0; sleep 0.25; done; return 1; }
argv() { python3 -c 'import sys; a=open(sys.argv[1]).read().split("\n")[:-1]; n=int(a[0]); assert len(a)==n+1, a; p=a[2] if n>=2 else ""; '"$1" "$T/argv"; }
MGD_GUI_BIND=127.0.0.1 MGD_GUI_PORT=$PORT MGD_HOME_DIR="$T/home" MGD_OPT_DIR="$T/opt" MGD_TERM_MG_CMD="$T/console.sh" MGD_PROFILE_FILE="$PROF" python3 "$ROOT/guest/opt/mgd/mgd-gui.py" >"$T/gui.log" 2>&1 & PID=$!
for _ in $(seq 1 20); do curl -sf -m 1 "$G/health" >/dev/null && break; sleep 0.5; done
post() { curl -s -o "$T/out.json" -w '%{http_code}' -X POST -H 'X-MGD: 1' -H 'Content-Type: application/json' "$G/api/profile" --data-binary "$1"; }
js() { python3 -c 'import sys,json; d=json.load(open(sys.argv[1])); '"$1" "$T/out.json"; }
fil() { python3 -c 'import sys,json,os,stat; d=json.load(open(sys.argv[1])); m=stat.S_IMODE(os.stat(sys.argv[1]).st_mode); '"$1" "$PROF"; }

# 1. the page has the Profile subpage with all sections, honest tags and the locked lines; the old ids stay
P=$(curl -sf "$G/") || fail "no page"
for w in '"Profile"' '"Devices"' 's-name' 's-lang' 's-msg' 's-back' 's-devices' 'ABOUT YOU' 'USE CASES' 'APPROVALS' 'recorded only' '"enforced"' 'Always asks first: ' '"sending messages","deleting data","money","trading"' 'Camera and microphone'; do
  echo "$P" | grep -qF -- "$w" || fail "page lacks $w"; done

# 2. fresh GET: all fields empty, approvals all off, catalogue says which are enforced
curl -sf "$G/api/profile" >"$T/out.json" || fail "GET"
js 'assert d["name"]=="" and d["bio"]=="" and d["birth_date"]=="" and d["occupation"]=="" and d["use_cases"]==[] and d["use_case_other"]=="", d
assert d["approvals"]=={"use_profile":False,"use_age":False,"memory":False,"web_search":False,"shared_files":False}, d
assert {a["key"]:a["enforced"] for a in d["approval_info"]}=={"use_profile":True,"use_age":True,"memory":False,"web_search":False,"shared_files":False}, d
assert "Everyday life" in d["use_case_choices"], d' || fail "fresh GET"

# 3. the old body {name, lang} still works alone
[ "$(post '{"name":"Ada","lang":"de"}')" = 200 ] || fail "old body"
fil 'assert d["name"]=="Ada" and d["lang"]=="de" and "user_id" in d and "bio" not in d, d; assert m==0o600, oct(m)' || fail "old body file"
console_start || fail "console not started"
argv 'assert n==2 and "\"Ada\"" in p and "occupation" not in p, a' || fail "old profile prompt changed"

# 4. new fields, approvals off: stored, returned, but nothing of them reaches the Console
python3 -c 'import json; d=json.load(open("'"$PROF"'")); d["mode"]="test"; json.dump(d, open("'"$PROF"'","w"))'
BODY='{"name":"Ada","lang":"de","bio":"Line one\nLine two","birth_date":"1990-06-15","occupation":"carpenter","use_cases":["Writing","Coding"],"use_case_other":"woodwork plans","approvals":{"use_profile":false,"use_age":false,"memory":true}}'
[ "$(post "$BODY")" = 200 ] || { cat "$T/out.json" >&2; fail "new fields"; }
js 'assert d["bio"]=="Line one\nLine two" and d["birth_date"]=="1990-06-15" and d["occupation"]=="carpenter" and d["use_cases"]==["Coding","Writing"] and d["use_case_other"]=="woodwork plans", d
assert d["approvals"]["memory"] is True and d["approvals"]["web_search"] is False, d' || fail "new fields reply"
fil 'assert d["mode"]=="test" and d["occupation"]=="carpenter" and d["approvals"]=={"use_profile":False,"use_age":False,"memory":True}, d; assert m==0o600, oct(m)' || fail "new fields file / unknown key / mode"
console_start || fail "console not started (2)"
argv 'assert n==2 and "carpenter" not in p and "Line one" not in p and "years old" not in p and "1990" not in p, a' || fail "profile reached the Console without approval"

# 5. use_profile on: occupation, use cases, bio reach the Console; the age still not
[ "$(post '{"name":"Ada","lang":"de","approvals":{"use_profile":true}}')" = 200 ] || fail "approve profile"
fil 'assert d["approvals"]=={"use_profile":True,"use_age":False,"memory":True}, d; assert d["bio"]=="Line one\nLine two", d' || fail "partial approvals / old body wiped fields"
console_start || fail "console not started (3)"
argv 'assert "\"carpenter\"" in p and "Coding" in p and "woodwork plans" in p and "Line one" in p and "years old" not in p and "1990" not in p, a' || fail "approved profile not in prompt"
# 6. use_age on: the derived age, never the date
[ "$(post '{"name":"Ada","lang":"de","approvals":{"use_profile":false,"use_age":true}}')" = 200 ] || fail "approve age"
console_start || fail "console not started (4)"
argv 'import datetime,re; t=datetime.date.today(); age=t.year-1990-((t.month,t.day)<(6,15)); assert ("is %d years old" % age) in p and "1990" not in p and "06-15" not in p and "carpenter" not in p, a' || fail "age prompt"

# 7. validation: each bad body is 400 and leaves the file as it was
cp "$PROF" "$T/before.json"
FUT=$(python3 -c 'import datetime; print(datetime.date.today()+datetime.timedelta(days=1))')
TODAY=$(python3 -c 'import datetime; print(datetime.date.today())')
LONG=$(python3 -c 'print("x"*1001)')
for b in '{"name":"Ada","lang":"de","birth_date":"2023-02-30"}' '{"name":"Ada","lang":"de","birth_date":"15.06.1990"}' '{"name":"Ada","lang":"de","birth_date":"19900615"}' \
         "{\"name\":\"Ada\",\"lang\":\"de\",\"birth_date\":\"$FUT\"}" "{\"name\":\"Ada\",\"lang\":\"de\",\"birth_date\":\"$TODAY\"}" '{"name":"Ada","lang":"de","birth_date":"1899-12-31"}' \
         '{"name":"Ada","lang":"de","birth_date":19900615}' "{\"name\":\"Ada\",\"lang\":\"de\",\"bio\":\"$LONG\"}" \
         "{\"name\":\"Ada\",\"lang\":\"de\",\"occupation\":\"$(python3 -c 'print("o"*81)')\"}" "{\"name\":\"Ada\",\"lang\":\"de\",\"use_case_other\":\"$(python3 -c 'print("u"*121)')\"}" \
         '{"name":"Ada","lang":"de","occupation":"bell\u0007"}' '{"name":"Ada","lang":"de","bio":"nul\u0000"}' '{"name":"Ada","lang":"de","use_case_other":"two\nlines"}' \
         '{"name":"Ada","lang":"de","use_cases":["Coding","Gambling"]}' '{"name":"Ada","lang":"de","use_cases":"Coding"}' '{"name":"Ada","lang":"de","bio":5}' \
         '{"name":"Ada","lang":"de","approvals":{"use_profile":"yes"}}' '{"name":"Ada","lang":"de","approvals":{"camera":true}}' '{"name":"Ada","lang":"de","approvals":[true]}' \
         '{"name":"","lang":"de","bio":"x"}' '{"bio":"no name"}'; do
  [ "$(post "$b")" = 400 ] || fail "accepted: ${b:0:90}"
  js 'assert isinstance(d.get("error"), str) and d["error"], d' || fail "no error text: ${b:0:60}"
done
cmp -s "$PROF" "$T/before.json" || fail "a rejected body changed the file"
# a 1000-character bio, an empty birth date and a CRLF bio are fine
[ "$(post "{\"name\":\"Ada\",\"lang\":\"de\",\"bio\":\"$(python3 -c 'print("y"*1000)')\",\"birth_date\":\"\"}")" = 200 ] || fail "1000-char bio refused"
[ "$(post '{"name":"Ada","lang":"de","bio":"a\r\nb"}')" = 200 ] || fail "CRLF bio refused"
fil 'assert d["bio"]=="a\nb" and d["birth_date"]=="" and d["mode"]=="test", d; assert m==0o600, oct(m)' || fail "final file"
ls -A "$T" | grep -q '^\.profile\.' && fail "temp file left behind"

kill $PID
rm -rf "$T"
echo PROFILE_OK
