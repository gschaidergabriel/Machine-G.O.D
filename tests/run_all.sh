#!/usr/bin/env bash
[ "${MGD_TEST_ALLOW_STOP:-}" = 1 ] || export MGD_TEST_KEEP_VM=1   # 12.12.: a plain run stopped the live VM (5 min outage); stopping needs MGD_TEST_ALLOW_STOP=1 and an announcement
# runs every tests/t_*.sh one after the other (one shared VM) and prints "ALL_T_OK <n>" only if each one ends with its *_OK marker
cd "$(dirname "$0")/.." || exit 1
export MGD_GUI_PORT="${MGD_GUI_PORT:-8861}"
n=0; bad=0; skip=0; skipped=""
for t in tests/t_*.sh; do
  last=$(timeout 900 bash "$t" 2>&1 | tail -1)
  case "$last" in *_OK) n=$((n+1));; SKIP_LIVE*) skip=$((skip+1)); skipped="$skipped $(basename $t .sh)"; echo "SKIP $t: $last";; *) bad=$((bad+1)); echo "FAIL $t: $last";; esac
done
# MGD_TEST_KEEP_VM=1 (supervised run, VM stays up): intrusive checks report SKIP_LIVE; then the result is PENDING_VM, never ALL_T_OK
[ "$bad" = 0 ] || { echo "T_FAILED $bad"; exit 1; }
[ "$skip" = 0 ] && echo "ALL_T_OK $n" || { echo "T_PENDING_VM ok=$n skipped=$skip:$skipped"; exit 0; }
