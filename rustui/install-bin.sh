#!/bin/bash
# build the release server and copy it to rustui/bin/mgd-rustui (where bin/mgd and the systemd unit look for it)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; cd "$HERE"
mem-guard || exit 75
flock /var/tmp/mgd-build.lock nice -n 10 env CARGO_BUILD_JOBS=2 CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-/var/tmp/mgd-target-rustui}" cargo build --release -p mgd-rustui-server
mkdir -p bin && install -m 755 "${CARGO_TARGET_DIR:-/var/tmp/mgd-target-rustui}/release/mgd-rustui" bin/mgd-rustui.new && mv bin/mgd-rustui.new bin/mgd-rustui
ls -la bin/mgd-rustui
