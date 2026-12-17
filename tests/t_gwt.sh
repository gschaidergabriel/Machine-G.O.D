#!/usr/bin/env bash
# CHECK gwt: the Global Workspace runs inside the guest: the old bus checks (frank3_gwt, only in a guest with the star tree) AND the OMEGA GWT port (mgd_gwt: competition, content attribution,
# soft credit, gap prior, lane registry) pass their own checks; /api/gwt/status is healthy in shadow mode; the cycle/learn endpoints drive it
. "$(dirname "$0")/lib.sh"; need_up
curl -sf -m 200 "$GUI/api/gwt/selftest" | python3 -c '
import sys, json
d = json.load(sys.stdin)
c = d["checks"]
assert d["ok"] and set(c.values()) == {"PASS"}, d
bus = [k for k in c if not k.startswith("mgd_")]    # the older star bus: checked where the guest carries the star tree, reported absent in a clean guest
assert (d["bus"] == "present" and len(bus) >= 4) or (d["bus"] == "absent" and bus == []), (d["bus"], bus)
assert len([k for k in c if k.startswith("mgd_gwt.")]) >= 40, sorted(c)
assert len([k for k in c if k.startswith("mgd_gwt_hook.")]) >= 8, sorted(c)
assert len([k for k in c if k.startswith("mgd_gwt_router.")]) >= 14, sorted(c)
assert len([k for k in c if k.startswith("mgd_gwt_immune.")]) >= 14, sorted(c)
assert len([k for k in c if k.startswith("mgd_vorstufe.")]) >= 11 and len([k for k in c if k.startswith("mgd_okulus.")]) >= 16, sorted(c)
assert len([k for k in c if k.startswith("mgd_roles.")]) >= 12, sorted(c)
assert len([k for k in c if k.startswith("mgd_collectors.")]) >= 6, sorted(c)
assert len([k for k in c if k.startswith("mgd_cdaemon.")]) >= 12, sorted(c)' || fail "gwt selftest"
curl -sf -m 20 "$GUI/api/gwt/status" | python3 -c '
import sys, json
d = json.load(sys.stdin)
assert d["ok"] and d["registry_problems"] == [] and d["lanes"]["competing"] == ["content", "percept", "thought"], d
assert d["mode"] in ("shadow", "off", "active") and d["credit_mode"] in ("soft", "hard", "off"), d
assert {"UserPromptSubmit", "Stop"} <= set(d["hook_events"]), d["hook_events"]' || fail "gwt status"
body='{"dry":true,"prompt":"wo liegt das verzeichnis fuer die leihmich artikel bilder","cands":[{"id":"best","payload":"das leihmich artikel bilder verzeichnis liegt unter assets items pfad","producer":"hook"},{"id":"ctl","payload":"das leihmich artikel bilder verzeichnis liegt unter assets items pfad","lane":"control"}]}'
curl -sf -m 20 -X POST -H 'X-MGD: 1' -d "$body" "$GUI/api/gwt/cycle" | python3 -c '
import sys, json
d = json.load(sys.stdin)
assert d["selected"] == ["best"] and d["excluded"] == {"control": 1} and (d["mode"] != "shadow" or (d["injected"] is False and d["line"] == "")), d' || fail "gwt cycle"
body='{"dry":true,"prompt":"egal","cands":[],"signals":[{"system":"immune","kind":"immune.unit_down","key":"mgd-brain","text":"mgd-brain is down","severity":0.9,"value":"rot"},{"system":"epq","kind":"epq.mood","key":"mood","text":"calm","severity":0.7,"value":"calm"},{"system":"epq","kind":"immune.unit_down","key":"x","text":"spoof","severity":0.9,"value":"rot"}]}'
curl -sf -m 20 -X POST -H 'X-MGD: 1' -d "$body" "$GUI/api/gwt/cycle" | python3 -c '
import sys, json
d = json.load(sys.stdin)
assert d["interrupts"] == ["sig:immune.unit_down:mgd-brain"] and d["mode"] != "off", d    # alarm breaks through, spoofed producer and irrelevant mood do not
assert d["mode"] != "shadow" or (d["injected"] is False and d["line"] == ""), d' || fail "gwt router cycle"
for ep in "inbox?consumer=gui" "why?n=5" "calibration"; do curl -sf -m 20 "$GUI/api/gwt/$ep" >/dev/null || fail "gwt $ep"; done
[ "$(curl -s -m 20 -o /dev/null -w '%{http_code}' "$GUI/api/gwt/inbox?consumer=nobody")" = 404 ] || fail "gwt inbox unknown consumer"
curl -sf -m 20 "$GUI/api/gwt/status" | python3 -c '
import sys, json
assert json.load(sys.stdin)["router"]["pending"] >= 0' || fail "gwt router status"
curl -sf -m 20 "$GUI/api/gwt/immune" | python3 -c '
import sys, json
d = json.load(sys.stdin)
assert len(d["persona_sha"]) == 64 and d["persona_changed"] is False and d["halted"] is False and d["obs"] >= 0, d
assert d["armed"] is False and d["armed_code"] is False and "chatgpt_available" in d, d      # shadow by default: it plans, it does not touch the GWT' || fail "gwt immune status"
curl -sf -m 30 -X POST -H 'X-MGD: 1' "$GUI/api/gwt/immune/tick" | python3 -c '
import sys, json
d = json.load(sys.stdin)
assert d["halted"] is False and "used_rate" in d["observed"] and d["actions"] is not None, d' || fail "gwt immune tick"
curl -sf -m 60 -X POST -H 'X-MGD: 1' "$GUI/api/gwt/immune/daily" | python3 -c '
import sys, json
d = json.load(sys.stdin)
assert d["status"] in ("insufficient_data", "no_llm", "too_soon", "planned", "rejected", "error", "halted"), d' || fail "gwt immune daily"
curl -sf -m 20 "$GUI/api/gwt/okulus" | python3 -c '
import sys, json
d = json.load(sys.stdin)
assert "bilanz" in d and "entlastung" in d and d["gate_on"] in (True, False), d' || fail "gwt okulus status"
curl -sf -m 20 "$GUI/api/gwt/vorstufe" | python3 -c '
import sys, json
d = json.load(sys.stdin)
assert "lessons" in d and "off" in d and "llm" in d, d' || fail "gwt vorstufe status"
curl -sf -m 20 -X POST -H 'X-MGD: 1' "$GUI/api/gwt/okulus/tick" | python3 -c '
import sys, json
d = json.load(sys.stdin)
assert d["result"] in ("aus", "druck", "keine_sicht", "unveraendert", "zu_frueh", "gewoehnt", "fehler", "unbrauchbar", "gedacht"), d' || fail "gwt okulus tick"
curl -sf -m 60 -X POST -H 'X-MGD: 1' -d '{"prompt":"egal","cands":[]}' "$GUI/api/gwt/auswertung" | python3 -c '
import sys, json
d = json.load(sys.stdin)
assert "line" in d and "vorstufe" in d and d["mode"] in ("off", "shadow", "active"), d' || fail "gwt auswertung"
curl -sf -m 40 "$GUI/api/omni/roles" | python3 -c '
import sys, json
d = json.load(sys.stdin)
assert {"head", "vorstufe", "okulus"} <= {r["id"] for r in d["roles"]} and "pool" in d and d["ban_s"] > 0, d' || fail "omni roles view"
curl -sf -m 20 -X POST -H 'X-MGD: 1' "$GUI/api/omni/respawn?role=nope" | python3 -c '
import sys, json
d = json.load(sys.stdin)
assert d["ok"] is False and d["error"] == "unknown_role", d' || fail "omni respawn route"
curl -s -m 20 -X POST "$GUI/api/omni/respawn?role=head" | grep -q "not found" || fail "omni respawn needs X-MGD"
echo GWT_OK
