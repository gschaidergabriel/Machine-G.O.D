#!/usr/bin/env bash
# CHECK EEA layer next to the ticks: in the VM the daemon ticks AND the event layer steps (shadow); its metrics, append-only logs and numeric replay are intact; shadow mode makes no extra model call.
# 72h rules: with MGD_TEST_KEEP_VM=1 (run against the live VM, no mgd down/up) this check is skipped: starts its own scratch VM (disk clone + mgd up). It then reports SKIP_LIVE and the run is PENDING_VM, not PASS.
[ "${MGD_TEST_KEEP_VM:-}" = 1 ] && { echo "SKIP_LIVE: starts its own scratch VM (disk clone + mgd up)"; exit 0; }
SRC="${MGD_HOME:-$HOME/mgd}"; SCRATCH=$(mktemp -d "${TMPDIR:-/tmp}/mgd-eea-XXXXXX"); trap 'rm -rf "$SCRATCH"' EXIT
for f in "$SRC"/*; do case "$(basename "$f")" in brain.img|data.img|eos|brain.img.*) ;; *) ln -s "$f" "$SCRATCH/";; esac; done
cp --sparse=always "$SRC/brain.img" "$SRC/data.img" "$SCRATCH/"
mkdir -p "$SCRATCH/eos/run"; for f in "$SRC"/eos/*; do [ "$(basename "$f")" = run ] || ln -s "$f" "$SCRATCH/eos/"; done
export MGD_HOME="$SCRATCH"
. "$(dirname "$0")/lib.sh"; need_up
trap 'cleanup; rm -rf "$SCRATCH"' EXIT
R() { curl -sf -m 150 -H 'X-MGD: 1' "$@"; }
R -X POST "$GUI/api/cdaemon/tick" >/dev/null || fail "tick"
for i in 1 2 3 4 5 6; do R -X POST "$GUI/api/cdaemon/eea/step" >/dev/null || fail "eea step $i"; done
curl -sf -m 20 "$GUI/api/cdaemon/eea" | python3 -c 'import sys,json;m=json.load(sys.stdin);assert m["mode"]=="shadow" and m["decisions"]>=6 and m["replay_ok"] is True and m["watchdog_thoughts"]==0 and m["extra_reflections"]==0 and 0<=m["H"]<=1,m;print("q",round(m["q"],3),"would_ignite",m["would_ignite"])' || fail "eea metrics"
curl -sf -m 20 "$GUI/api/cdaemon" | python3 -c 'import sys,json;d=json.load(sys.stdin);assert d["frames"]>=1,d' || fail "ticks stopped"
R -X POST "$GUI/api/gwt/selftest" >/dev/null 2>&1 || true                # long; t_gwt.sh asserts it
echo EEA_VM_OK
