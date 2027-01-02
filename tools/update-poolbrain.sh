#!/usr/bin/env bash
# Rebuild the Omni brain from its own repo and take the pyz into Machine God. Image/VM steps are printed, not done (the VM must be stopped to patch the image).
# usage: tools/update-poolbrain.sh [POOLBRAIN_REPO]     (default ~/repos/github_all/poolbrain)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; PB="${1:-$HOME/repos/github_all/poolbrain}"
"$PB/build.sh" | tail -1
cp "$PB/dist/API-OMNI-BRAIN.pyz" "$ROOT/poolbrain/API-OMNI-BRAIN.pyz"
printf 'repo: %s\ncommit: %s%s\nsha256: %s\nbuilt: %s\n' "$(git -C "$PB" remote get-url origin 2>/dev/null || echo poolbrain)" "$(git -C "$PB" rev-parse HEAD)" "$(git -C "$PB" diff --quiet || echo ' (dirty)')" \
  "$(sha256sum "$ROOT/poolbrain/API-OMNI-BRAIN.pyz" | cut -d' ' -f1)" "$(date -u +%FT%TZ)" > "$ROOT/poolbrain/SOURCE"
cat "$ROOT/poolbrain/SOURCE"
echo "next: git add poolbrain && git commit; then bin/mgd down && python3 tools/brainvm-install.py --pyz-only && bin/mgd up   (docs/BRAIN-IN-VM.md)"
