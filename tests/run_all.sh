#!/usr/bin/env bash
# runs every tests/t_*.sh one after the other (one shared VM) and prints "ALL_T_OK <n>" only if each one ends with its *_OK marker
cd "$(dirname "$0")/.." || exit 1
export MGD_GUI_PORT="${MGD_GUI_PORT:-8861}"
n=0; bad=0
for t in tests/t_*.sh; do
  last=$(timeout 900 bash "$t" 2>&1 | tail -1)
  case "$last" in *_OK) n=$((n+1));; *) bad=$((bad+1)); echo "FAIL $t: $last";; esac
done
[ "$bad" = 0 ] && echo "ALL_T_OK $n" || { echo "T_FAILED $bad"; exit 1; }
