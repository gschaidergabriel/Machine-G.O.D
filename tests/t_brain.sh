#!/usr/bin/env bash
# CHECK brain: the guest's unified.db is mounted (since the 11.12. cutover it IS the one real unified.db: ~490 tables, ~90k memories), only the documented private tables exist, no host learning state, the in-DB RL2 index (rt_fts) covers it and answers a probe
. "$(dirname "$0")/lib.sh"; need_up
b() { curl -sf -m 90 "$GUI/api/brain"; }
for _ in $(seq 1 40); do b | python3 -c 'import sys,json;d=json.load(sys.stdin);sys.exit(0 if d.get("rl2_docs",0)>0 else 1)' 2>/dev/null && break; sleep 3; done
b | python3 -c '
import sys, json
d = json.load(sys.stdin)
assert d["mounted"], d
assert d["tables"] > 300, d
# private tables stay by cutover decision (docs/umzug/db-cutover-vergleich.md); anything beyond this list is new and fails
assert set(d["private_tables"]) <= {"kb_konto", "kb_zugang", "vault_uebersicht", "vault_ereignis"}, d
r = d["rows"]
assert r["fehler"] >= 1 and r["artikel_suchtext"] >= 1 and r["durable_memory"] >= 1000 and r["themen_status"] >= 1, d
assert d["rl2_docs"] >= r["durable_memory"] * 0.9, d       # rt_fts follows durable_memory
assert d["host_state_absent"], "net.bin from the host is present"
assert not d.get("error") and any(l.startswith("PASS") for l in d["probe"]), d
' || fail "brain: $(b | head -c 600)"
echo BRAIN_OK
