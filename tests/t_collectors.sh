#!/usr/bin/env bash
# CHECK collectors: in the VM the EPQ and Retina collectors post into the GWT router under their own producer names (epq.mood arrives in the gui inbox, a repeat is dropped as unchanged, Retina with nothing seen is a clean skip)
. "$(dirname "$0")/lib.sh"; need_up
R() { curl -sf -m 60 -H 'X-MGD: 1' "$@"; }
r1=$(R -X POST "$GUI/api/gwt/collectors/tick") || fail "collectors tick"
echo "$r1" | python3 -c 'import sys,json;d=json.load(sys.stdin);assert d["epq"]=="posted" and d["retina"].split(":")[0] in ("posted","skip"),d' || fail "first tick: $r1"
# the live inbox is busy (100 slots, pages of 50 oldest-first): read ALL pages by cursor, then count the epq.mood items (a repeat of an unchanged mood must not add one)
epqn() { python3 - "$GUI" <<'PY'
import sys, json, urllib.request
since, n = 0, 0
for _ in range(20):
    d = json.load(urllib.request.urlopen("%s/api/gwt/inbox?consumer=gui&since=%d" % (sys.argv[1], since), timeout=20))
    if not d["items"]:
        break
    n += sum(1 for x in d["items"] if x["kind"] == "epq.mood" and x["system"] == "epq")
    since = d["cursor"]
print(n)
PY
}
gate_dropped() { R "$GUI/api/thalamus" | python3 -c 'import sys,json;d=json.load(sys.stdin);print((d.get("by_kind",{}).get("epq.mood",{}) or {}).get("dropped",0))' 2>/dev/null || echo 0; }
# 12.12.: with the thalamus gate ACTIVE a wertgleiche mood repeat is habituated (dropped) before the router; the collector still "posted" it: accept inbox presence OR a gate drop since the first tick
n1=$(epqn); if [ "${n1:-0}" -lt 1 ]; then g1=$(gate_dropped); [ "${g1:-0}" -ge 1 ] || fail "epq.mood neither in the gui inbox nor habituated by the thalamus gate"; fi
R -X POST "$GUI/api/gwt/collectors/tick" >/dev/null || fail "second tick"
n2=$(epqn)
[ "$n1" = "$n2" ] || fail "unchanged mood was posted twice ($n1 -> $n2)"
curl -sf -m 20 "$GUI/api/gwt/collectors" | python3 -c 'import sys,json;d=json.load(sys.stdin);assert d["epq"]=="posted" and d["ts"]>0,d' || fail "collectors status"
echo COLLECTORS_OK
