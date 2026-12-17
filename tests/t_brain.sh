#!/usr/bin/env bash
# CHECK brain: the guest's unified.db is empty (schema + bootstrap rows only), no private tables, no host learning state, RL2 indexes it and finds the self-description
. "$(dirname "$0")/lib.sh"; need_up
b() { curl -sf -m 90 "$GUI/api/brain"; }
for _ in $(seq 1 40); do b | python3 -c 'import sys,json;d=json.load(sys.stdin);sys.exit(0 if d.get("rl2_docs",0)>0 else 1)' 2>/dev/null && break; sleep 3; done
b | python3 -c '
import sys, json
d = json.load(sys.stdin)
assert d["mounted"], d
assert d["tables"] > 300, d
assert d["private_tables"] == [], d
r = d["rows"]
assert 1 <= r["fehler"] <= 20 and 1 <= r["artikel_suchtext"] <= 40 and r["durable_memory"] <= 50, d
assert d["host_state_absent"], "net.bin from the host is present"
assert any("What this system is" in l or "Machine God" in l for l in d["probe"]), d
' || fail "brain: $(b | head -c 600)"
echo BRAIN_OK
