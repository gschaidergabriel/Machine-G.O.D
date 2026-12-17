[ "${MGD_TEST_ALLOW_STOP:-}" = 1 ] || export MGD_TEST_KEEP_VM=1   # 12.12.: a plain run stopped the live VM (5 min outage); stopping needs MGD_TEST_ALLOW_STOP=1 and an announcement
# shared helpers for acceptance checks (owner-written; do not edit)
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export MGD_HOME="${MGD_HOME:-$HOME/mgd}" MGD_ASSETS="${MGD_ASSETS:-$HOME/mgd-stage/from-vps}" MGD_GUI_PORT="${MGD_GUI_PORT:-8851}"
MGD="$ROOT/bin/mgd"
GUI="http://127.0.0.1:$MGD_GUI_PORT"
fail() { echo "FAIL: $*" >&2; exit 1; }
# MGD_TEST_KEEP_VM=1 (72h rules: no mgd down/up during a supervised run): use the VM that is already up, never stop or restart it
cleanup() { [ "${MGD_TEST_KEEP_VM:-}" = 1 ] && return 0; "$MGD" down >/dev/null 2>&1 || true; }
need_up() {
  if [ "${MGD_TEST_KEEP_VM:-}" = 1 ]; then
    curl -sf -m 5 "$GUI/health" >/dev/null 2>&1 || fail "MGD_TEST_KEEP_VM=1 but gui not healthy at $GUI"
    return 0
  fi
  cleanup; trap cleanup EXIT
  "$MGD" up >/tmp/mgd-test-up.log 2>&1 || { tail -5 /tmp/mgd-test-up.log >&2; fail "mgd up rc!=0"; }
  for _ in $(seq 1 120); do curl -sf -m 2 "$GUI/health" >/dev/null 2>&1 && return 0; sleep 1; done
  fail "gui not healthy within 120s"
}
