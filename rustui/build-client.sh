#!/bin/bash
# build the Rust/WASM client into rustui/dist (served by mgd-rustui as /app/*). Offline once vendored.
# usage: build-client.sh [--offline]
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
export PATH="/var/tmp/mgd-rustui-tools/bin:$PATH"
TARGET="${CARGO_TARGET_DIR:-/var/tmp/mgd-target-rustui-client}"
mem-guard || exit 75
cd "$HERE"
flock /var/tmp/mgd-build.lock nice -n 10 env CARGO_BUILD_JOBS=2 CARGO_TARGET_DIR="$TARGET" \
  cargo build --profile wasm -p mgd-rustui-client --target wasm32-unknown-unknown ${1:-}
rm -rf dist.new && mkdir -p dist.new/pkg
wasm-bindgen --target web --no-typescript --out-dir dist.new/pkg "$TARGET/wasm32-unknown-unknown/wasm/mgd-rustui-client.wasm"
cp client/assets/index.html dist.new/index.html
cp client/assets/boot.js client/assets/style.css dist.new/
rm -rf dist.old && { [ -d dist ] && mv dist dist.old || true; } && mv dist.new dist && rm -rf dist.old
ls -la dist dist/pkg
