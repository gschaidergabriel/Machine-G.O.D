#!/usr/bin/env bash
# CHECK consciousness daemon (functional): in the VM the daemon ticks every loop, commits a hash-chained frame, calls the omnipool for ONE idle reflection and posts cdaemon.* signals to the GWT router.
# 72h rules: with MGD_TEST_KEEP_VM=1 (run against the live VM, no mgd down/up) this check is skipped: starts its own scratch VM (disk clone + mgd up). It then reports SKIP_LIVE and the run is PENDING_VM, not PASS.
[ "${MGD_TEST_KEEP_VM:-}" = 1 ] && { echo "SKIP_LIVE: starts its own scratch VM (disk clone + mgd up)"; exit 0; }
SRC="${MGD_HOME:-$HOME/mgd}"; SCRATCH=$(mktemp -d "${TMPDIR:-/tmp}/mgd-cd-XXXXXX"); trap 'rm -rf "$SCRATCH"' EXIT
for f in "$SRC"/*; do case "$(basename "$f")" in brain.img|data.img|eos|brain.img.*) ;; *) ln -s "$f" "$SCRATCH/";; esac; done
cp --sparse=always "$SRC/brain.img" "$SRC/data.img" "$SCRATCH/"
mkdir -p "$SCRATCH/eos/run"; for f in "$SRC"/eos/*; do [ "$(basename "$f")" = run ] || ln -s "$f" "$SCRATCH/eos/"; done
export MGD_HOME="$SCRATCH"
. "$(dirname "$0")/lib.sh"; need_up
trap 'cleanup; rm -rf "$SCRATCH"' EXIT
R() { curl -sf -m 150 -H 'X-MGD: 1' "$@"; }
r=$(R -X POST "$GUI/api/cdaemon/tick") || fail "cdaemon tick"
echo "$r" | python3 -c 'import sys,json;d=json.load(sys.stdin);assert len(d["fired"])==9 and d["status"]["frames"]>=1,d;assert "no claim" in d["status"]["policy"],d' || fail "tick result: $r"
curl -sf -m 20 "$GUI/api/gwt/inbox?consumer=gui" | python3 -c 'import sys,json;i=json.load(sys.stdin)["items"];assert any(x["kind"]=="cdaemon.workspace" and x["system"]=="cdaemon" for x in i),[x["kind"] for x in i]' || fail "cdaemon.workspace not in the gui inbox"
curl -sf -m 20 "$GUI/api/cdaemon" | python3 -c 'import sys,json;d=json.load(sys.stdin);assert d["frames"]>=1 and d["llm_calls"]>=1 and d["entropy"]>=0,d;print("llm_fail",d["llm_fail"],"focus",d["focus"])' || fail "cdaemon status"
R -X POST "$GUI/api/gwt/selftest" >/dev/null 2>&1 || true
echo CDAEMON_VM_OK
