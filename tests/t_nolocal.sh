#!/usr/bin/env bash
# CHECK nolocal: static audit of the guest image/config finds no local-model use
. "$(dirname "$0")/lib.sh"
out="$("$MGD" audit-local 2>&1)" || { echo "$out" | tail -5 >&2; fail "audit-local rc!=0"; }
echo "$out" | grep -q "violations: 0" || { echo "$out" | tail -5 >&2; fail "violations present"; }
echo NOLOCAL_OK
