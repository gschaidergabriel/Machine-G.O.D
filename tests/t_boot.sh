#!/usr/bin/env bash
# CHECK boot: VM boots under KVM, GUI answers inside the VM, omnibrain reachable through the single forward
. "$(dirname "$0")/lib.sh"; need_up
h="$(curl -sf -m 5 "$GUI/health")" || fail "no health"
echo "$h" | python3 -c 'import sys,json;d=json.load(sys.stdin);assert d["vm"]=="entityos" and d["harness"].startswith("machine-god") and d["omnibrain"] is True,d' || fail "health content: $h"
pgrep -af "qemu-system-x86_64.*eos-vm" | grep -q -- "-accel kvm" || fail "not running under kvm"
pgrep -af "qemu-system-x86_64.*eos-vm" | grep -q "restrict=on" || fail "net not restricted"
echo BOOT_OK
