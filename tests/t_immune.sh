#!/usr/bin/env bash
# CHECK immune: the immune daemon supervises the guest units; a stopped unit is brought back (drill), mode is shadow by default
# 72h rules: with MGD_TEST_KEEP_VM=1 (run against the live VM, no mgd down/up) this check is skipped: stops mgd-relay in the live VM (drill) = brief outage of the owner's chat. It then reports SKIP_LIVE and the run is PENDING_VM, not PASS.
[ "${MGD_TEST_KEEP_VM:-}" = 1 ] && { echo "SKIP_LIVE: stops mgd-relay in the live VM (drill) = brief outage of the owner's chat"; exit 0; }
. "$(dirname "$0")/lib.sh"; need_up
st() { curl -sf -m 5 "$GUI/api/immune"; }
for _ in $(seq 1 40); do st | python3 -c 'import sys,json;d=json.load(sys.stdin);sys.exit(0 if len(d.get("dienste",{}))==4 else 1)' 2>/dev/null && break; sleep 2; done
st | python3 -c 'import sys,json;d=json.load(sys.stdin);assert len(d["dienste"])==4 and d["mode"]=="shadow" and not d["armed"] and not d["halted"],d' || fail "immune status: $(st)"
curl -sf -m 5 -X POST -H "X-MGD: 1" "$GUI/api/immune/drill?unit=mgd-relay.service" >/dev/null || fail "drill request"
for _ in $(seq 1 45); do
  st | python3 -c 'import sys,json;d=json.load(sys.stdin);sys.exit(0 if any(i["service"]=="mgd-relay.service" and i["event"]=="restart" and "erfolg=True" in i["detail"] for i in d["incidents"]) else 1)' 2>/dev/null && ok=1 && break; sleep 2
done
[ "${ok:-0}" = 1 ] || fail "no successful restart of mgd-relay recorded: $(st | head -c 400)"
for _ in $(seq 1 30); do curl -sf -m 5 "$GUI/health" | grep -q '"omnibrain": true' && { echo IMMUNE_OK; exit 0; }; sleep 2; done
fail "omnibrain did not recover after the drill"
