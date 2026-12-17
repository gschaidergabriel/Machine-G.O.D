#!/usr/bin/env bash
# First start: install the newest release into /data (or MG_VERSION). Every start: boot the VM, stop it cleanly on docker stop.
set -euo pipefail
export HOME="${HOME:-/data/home}"; mkdir -p "$HOME"
P="${MG_PREFIX:-/data/machine-god}"
if [ ! -f "$P/home/eos/rootfs-mgd.img" ] || [ "${MG_REINSTALL:-0}" = 1 ]; then
  machine-god-install --unattended --no-desktop --no-start --prefix "$P" ${MG_VERSION:+--version "$MG_VERSION"}
fi
[ -e /dev/kvm ] || echo "WARNING: no /dev/kvm in the container (add --device /dev/kvm); the VM will be very slow" >&2
MGD="$P/app/bin/mgd"
"$MGD" up
trap '"$MGD" down; exit 0' TERM INT
echo "Machine God is up: GUI http://127.0.0.1:${MGD_GUI_PORT:-8861}  Desk http://127.0.0.1:${MGD_DESK_PORT:-8874}"
PIDF="$P/home/eos/run/qemu.pid"
while [ -s "$PIDF" ] && kill -0 "$(cat "$PIDF")" 2>/dev/null; do sleep 5 & wait $!; done
echo "the VM stopped (log: $P/home/eos/run/console.log)" >&2; exit 1
