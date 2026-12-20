#!/usr/bin/env bash
# Throw-away test VM on COPIES of the images (never the live ones): tools/brainvm-testvm.sh prep|up|down|log.   T=${MGD_TEST_HOME:-~/mgd-test}
# prep copies rootfs/data/brain once (then run: MGD_HOME=$T python3 tools/brainvm-install.py --keys-src ...); up starts egress proxy 18870 + qemu (GUI on 18861), no guestfwd to any host brain.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; T="${MGD_TEST_HOME:-$HOME/mgd-test}"; L="${MGD_HOME:-$HOME/mgd}"; A="${MGD_ASSETS:-$HOME/mgd-stage/from-vps}"; R="$T/eos/run"
case "${1:-}" in
  prep) mkdir -p "$T/eos/run" "$T/backups"; chmod 700 "$T"
        for f in eos/rootfs-mgd.img data.img brain.img; do [ -e "$T/$f" ] || cp --sparse=always "$L/$f" "$T/$f"; done; echo "prepared $T" ;;
  up)   [ -e "$R/qemu.pid" ] && kill -0 "$(cat "$R/qemu.pid")" 2>/dev/null && { echo "already up"; exit 0; }
        MGD_EGRESS_LOG="$R/egress.log" setsid nohup python3 -I "$ROOT/sync/mgd_egress.py" serve 18870 >"$R/egress.out" 2>&1 9>&- & echo $! >"$R/egress.pid"
        qemu-img create -q -f qcow2 -b "$T/eos/rootfs-mgd.img" -F raw "$R/overlay.qcow2"; : >"$R/console.log"
        qemu-system-x86_64 -name eos-test -machine q35 -accel kvm -cpu host -smp 2 -m 3072 -nodefaults -no-user-config -display none -monitor none -no-reboot \
          -kernel "$A/eos/vmlinuz" -initrd "$A/eos/initrd.img" -append "console=ttyS0 root=/dev/vda rw rootfstype=ext4 panic=-1 loglevel=4 net.ifnames=0 ipv6.disable=1 systemd.show_status=0" \
          -drive "file=$R/overlay.qcow2,if=none,id=d0,format=qcow2,cache=unsafe" -device virtio-blk-pci,drive=d0 -drive "file=$T/data.img,if=none,id=d1,format=raw" -device virtio-blk-pci,drive=d1 \
          -drive "file=$T/brain.img,if=none,id=d2,format=raw" -device virtio-blk-pci,drive=d2 -object rng-builtin,id=rng0 -device virtio-rng-pci,rng=rng0 \
          -netdev "user,id=net0,restrict=on,guestfwd=tcp:10.0.2.100:8870-cmd:$ROOT/bin/mgd-omni-conn 18870,hostfwd=tcp:127.0.0.1:18861-:8851" -device virtio-net-pci,netdev=net0 \
          -serial "file:$R/console.log" -daemonize -pidfile "$R/qemu.pid"; echo "test VM up, console: $R/console.log" ;;
  down) [ -e "$R/qemu.pid" ] && kill "$(cat "$R/qemu.pid")" 2>/dev/null || true; [ -e "$R/egress.pid" ] && kill "$(cat "$R/egress.pid")" 2>/dev/null || true; rm -f "$R/qemu.pid" "$R/egress.pid" ;;
  log)  grep -a "MGD-OMNI-SELFTEST" "$R/console.log" || true ;;
  *) echo "usage: $0 prep|up|down|log" >&2; exit 2 ;;
esac
