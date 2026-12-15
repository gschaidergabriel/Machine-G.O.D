#!/usr/bin/env bash
# CHECK immune_armed: the GWT immune system, armed inside the VM, acts end to end on real router outcomes: it applies ONE bounded knob step (shadow only plans),
# 72h rules: with MGD_TEST_KEEP_VM=1 (run against the live VM, no mgd down/up) this check is skipped: arms the immune system in its own scratch VM (disk clone + mgd up). It then reports SKIP_LIVE and the run is PENDING_VM, not PASS.
[ "${MGD_TEST_KEEP_VM:-}" = 1 ] && { echo "SKIP_LIVE: arms the immune system in its own scratch VM (disk clone + mgd up)"; exit 0; }
# then the settle check keeps or reverts it from fresh observations; history is read back from its own db; disarming returns to plan-only
# runs on a THROW-AWAY clone of the VM state (own brain/data disks, same read-only rootfs): it feeds 60 fake turns and moves a real knob, which must never leave
# fake calibration or a changed knob in the persistent brain (measured: the same pollution made t_brain fail once)
SRC="${MGD_HOME:-$HOME/mgd}"; SCRATCH=$(mktemp -d "${TMPDIR:-/tmp}/mgd-armed-XXXXXX"); trap 'rm -rf "$SCRATCH"' EXIT
for f in "$SRC"/*; do case "$(basename "$f")" in brain.img|data.img|eos|brain.img.*) ;; *) ln -s "$f" "$SCRATCH/";; esac; done
cp --sparse=always "$SRC/brain.img" "$SRC/data.img" "$SCRATCH/"
mkdir -p "$SCRATCH/eos/run"; for f in "$SRC"/eos/*; do [ "$(basename "$f")" = run ] || ln -s "$f" "$SCRATCH/eos/"; done
export MGD_HOME="$SCRATCH"
. "$(dirname "$0")/lib.sh"; need_up
R() { curl -sf -m 60 -H 'X-MGD: 1' "$@"; }
trap 'cleanup; rm -rf "$SCRATCH"' EXIT
python3 - "$GUI" <<'PY' || fail "traffic"
import json, sys, urllib.request
G = sys.argv[1]
def post(p, b):
    return json.load(urllib.request.urlopen(urllib.request.Request(G + p, json.dumps(b).encode(), {"X-MGD": "1"}), timeout=60))
w = "alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima mike november oscar papa quebec romeo sierra tango uniform victor whiskey xray yankee zulu".split()
for i in range(60):   # signals the answer never uses: a real turn per round (signal -> cycle -> learn)
    post("/api/gwt/signal", {"system": "omnipool", "kind": "omni.backend", "key": "w%d" % i, "text": "backend %s %s is degraded" % (w[i % 26], w[(i + 7) % 26]), "severity": 0.8, "value": "v%d" % i})
    p = "explain how %s %s and %s work together in practice today" % (w[(i + 3) % 26], w[(i + 11) % 26], w[(i + 19) % 26])
    post("/api/gwt/cycle", {"prompt": p, "cands": []})
    post("/api/gwt/learn", {"prompt": p, "answer": "Sure. The weather forecast mentions sunshine and calm breezes; please ask about gardening, cooking recipes, football scores or holiday travel instead of this."})
PY
v=$(R -X POST "$GUI/api/gwt/immune/tick") || fail "shadow tick"
echo "$v" | python3 -c 'import sys,json;d=json.load(sys.stdin);a=[x for x in d["actions"] if x["knob"]=="claude_min_sig"];assert all(x["verdict"]=="planned" for x in a),d' || fail "shadow did not only plan: $v"
R -X POST "$GUI/api/gwt/immune/arm?on=1&cooldown=0" | python3 -c 'import sys,json;d=json.load(sys.stdin);assert d["armed"] is True and d["cooldown_s"]==0,d' || fail "arm"
R "$GUI/api/gwt/immune" | python3 -c 'import sys,json;d=json.load(sys.stdin);assert d["armed"] and not d["armed_code"] and not d["halted"],d' || fail "armed status"
v=$(R -X POST "$GUI/api/gwt/immune/tick") || fail "armed tick"
echo "$v" | python3 -c '
import sys, json
d = json.load(sys.stdin)
a = [x for x in d["actions"] if x["knob"] == "claude_min_sig"]
assert a and a[0]["verdict"] == "applied" and abs(a[0]["new"] - a[0]["old"] - 0.03) < 1e-9, d' || fail "armed did not apply one bounded step: $v"
for _ in 1 2 3 4; do R -X POST "$GUI/api/gwt/immune/tick" >/dev/null; sleep 1; done          # fresh observations for the settle check
R "$GUI/api/gwt/immune" | python3 -c '
import sys, json
d = json.load(sys.stdin)
h = [x for x in d["actions_recent"] if x["knob"] == "claude_min_sig"]
assert any(x["verdict"] in ("kept", "reverted") and x["after"] is not None for x in h), h' || fail "no settle verdict: $(R "$GUI/api/gwt/immune" | head -c 700)"
R -X POST "$GUI/api/gwt/immune/arm?on=0" | python3 -c 'import sys,json;assert json.load(sys.stdin)["armed"] is False' || fail "disarm"
echo IMMUNE_ARMED_OK
