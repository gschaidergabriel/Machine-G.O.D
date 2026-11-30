#!/usr/bin/env bash
# Build $MGD_HOME/eos/rootfs-mgd.img rootless (debugfs injection). Prints IMAGE_BUILT.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
export MGD_HOME="${MGD_HOME:-$HOME/mgd}" MGD_ASSETS="${MGD_ASSETS:-$HOME/mgd-stage/from-vps}"
[ -d "$MGD_HOME/debs-root" ] || bash ./fetch_debs.sh
bash ./gen_status_cert.sh
exec python3 ./inject.py
