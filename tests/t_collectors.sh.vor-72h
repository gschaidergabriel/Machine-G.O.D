#!/usr/bin/env bash
# CHECK collectors: in the VM the EPQ and Retina collectors post into the GWT router under their own producer names (epq.mood arrives in the gui inbox, a repeat is dropped as unchanged, Retina with nothing seen is a clean skip)
. "$(dirname "$0")/lib.sh"; need_up
R() { curl -sf -m 60 -H 'X-MGD: 1' "$@"; }
r1=$(R -X POST "$GUI/api/gwt/collectors/tick") || fail "collectors tick"
echo "$r1" | python3 -c 'import sys,json;d=json.load(sys.stdin);assert d["epq"]=="posted" and d["retina"].split(":")[0] in ("posted","skip"),d' || fail "first tick: $r1"
n1=$(curl -sf -m 20 "$GUI/api/gwt/inbox?consumer=gui" | python3 -c 'import sys,json;i=json.load(sys.stdin)["items"];assert any(x["kind"]=="epq.mood" and x["system"]=="epq" for x in i),i;print(len(i))') || fail "epq.mood not in the gui inbox"
R -X POST "$GUI/api/gwt/collectors/tick" >/dev/null || fail "second tick"
n2=$(curl -sf -m 20 "$GUI/api/gwt/inbox?consumer=gui" | python3 -c 'import sys,json;print(len(json.load(sys.stdin)["items"]))')
[ "$n1" = "$n2" ] || fail "unchanged mood was posted twice ($n1 -> $n2)"
curl -sf -m 20 "$GUI/api/gwt/collectors" | python3 -c 'import sys,json;d=json.load(sys.stdin);assert d["epq"]=="posted" and d["ts"]>0,d' || fail "collectors status"
echo COLLECTORS_OK
