# shared helpers for acceptance checks (owner-written; do not edit)
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export MGD_HOME="${MGD_HOME:-$HOME/mgd}" MGD_ASSETS="${MGD_ASSETS:-$HOME/mgd-stage/from-vps}" MGD_GUI_PORT="${MGD_GUI_PORT:-8851}"
MGD="$ROOT/bin/mgd"
GUI="http://127.0.0.1:$MGD_GUI_PORT"
fail() { echo "FAIL: $*" >&2; exit 1; }
cleanup() { "$MGD" down >/dev/null 2>&1 || true; }
need_up() {
  cleanup; trap cleanup EXIT
  "$MGD" up >/tmp/mgd-test-up.log 2>&1 || { tail -5 /tmp/mgd-test-up.log >&2; fail "mgd up rc!=0"; }
  for _ in $(seq 1 120); do curl -sf -m 2 "$GUI/health" >/dev/null 2>&1 && return 0; sleep 1; done
  fail "gui not healthy within 120s"
}
