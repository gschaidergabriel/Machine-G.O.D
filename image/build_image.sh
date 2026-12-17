#!/usr/bin/env bash
# Build $MGD_HOME/eos/rootfs-mgd.img rootless (debugfs injection). Prints IMAGE_BUILT.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
export MGD_HOME="${MGD_HOME:-$HOME/mgd}" MGD_ASSETS="${MGD_ASSETS:-$HOME/mgd-stage/from-vps}"
[ -d "$MGD_HOME/debs-root" ] || bash ./fetch_debs.sh
bash ./gen_status_cert.sh
# DB-Pulse binary: built locally by bin/mgd-build-pulse, or shipped prebuilt in the release assets (mgd-sync wipes stage/, so copy it after sync)
if [ ! -x "$MGD_HOME/stage/pulse/mg-pulse" ] && [ -x "$MGD_ASSETS/pulse/mg-pulse" ]; then
  install -Dm755 "$MGD_ASSETS/pulse/mg-pulse" "$MGD_HOME/stage/pulse/mg-pulse"
fi
exec python3 ./inject.py
