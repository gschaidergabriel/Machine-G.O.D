#!/usr/bin/env bash
# G8: install on a COPY of the image, run its ROLLBACK.sh, and compare file by file with the original. Prints ROLLBACK_OK. Copy lives in a 0700 temp dir that is removed.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; L="${MGD_HOME:-$HOME/mgd}"; SRC="${1:-${MGD_TEST_HOME:-$HOME/mgd-test}/eos/rootfs-mgd.img}"
[ -f "$SRC" ] || SRC="$L/eos/rootfs-mgd.img"
T="$(mktemp -d)"; chmod 700 "$T"; trap 'rm -rf "$T"' EXIT
cp --sparse=always "$SRC" "$T/a.img"; cp --sparse=always "$SRC" "$T/b.img"
# the SRC may already carry the brain; start from a clean pre-brain image: undo what the installer did to the copy first by installing over a copy of the backup
export MGD_HOME="$T/home"; mkdir -p "$MGD_HOME"
OUT="$(python3 "$ROOT/tools/brainvm-install.py" --image "$T/b.img" --keys-src "${KEYS_SRC:-$HOME/.config/omni-brain/keys.env}")"
RB="$(printf '%s\n' "$OUT" | sed -n 's/.*rollback: //p')"
bash "$RB" >/dev/null
cmp_list="/etc/systemd/system/mgd-gui.service /etc/systemd/system/mgd-immune.service /etc/systemd/system/mgd-dbgw.service /etc/systemd/system/mgd-status.service /opt/mgd/mgd-immune.py /opt/mgd/mgd_omni_init.py /opt/mgd/omni/API-OMNI-BRAIN.pyz /opt/mgd/secret/brain-keys.env /opt/mgd/ca-bundle.crt /opt/mgd/mgd_omni_selftest.py /etc/systemd/system/multi-user.target.wants/mgd-omni.service /etc/systemd/system/multi-user.target.wants/mgd-relay.service"
bad=0
for p in $cmp_list; do
  ea="$(debugfs -R "stat $p" "$T/a.img" 2>&1 | grep -ci 'not found' || true)"; eb="$(debugfs -R "stat $p" "$T/b.img" 2>&1 | grep -ci 'not found' || true)"
  da="$(debugfs -R "cat $p" "$T/a.img" 2>/dev/null | sha256sum)"; db="$(debugfs -R "cat $p" "$T/b.img" 2>/dev/null | sha256sum)"
  { [ "$ea" = "$eb" ] && [ "$da" = "$db" ]; } || { echo "DIFFERS: $p"; bad=1; }
done
e2fsck -fn "$T/b.img" >/dev/null 2>&1 || { echo "e2fsck failed after rollback"; bad=1; }
[ "$bad" = 0 ] && echo ROLLBACK_OK
