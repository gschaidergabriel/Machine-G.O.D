#!/usr/bin/env bash
# CHECK image: build produces a consistent system disk with harness, units, network tool, and a data disk with the synced config
. "$(dirname "$0")/lib.sh"
"$MGD" build >/tmp/mgd-test-build.log 2>&1 || { tail -8 /tmp/mgd-test-build.log >&2; fail "mgd build rc!=0"; }
S="$MGD_HOME/eos/rootfs-mgd.img"; D="$MGD_HOME/data.img"
[ -f "$S" ] && [ -f "$D" ] || fail "images missing"
e2fsck -fn "$S" >/dev/null 2>&1 || fail "e2fsck system disk"
e2fsck -fn "$D" >/dev/null 2>&1 || fail "e2fsck data disk"
for p in /opt/machine-god/machine-god-core /opt/machine-god/node_modules/@anthropic-ai/claude-agent-sdk-linux-x64/claude \
         /etc/systemd/system/mgd-net.service /etc/systemd/system/mgd-gui.service /etc/systemd/system/mgd-data.service /opt/mgd/mgd-gui.py; do
  debugfs -R "stat $p" "$S" 2>/dev/null | grep -q "Inode:" || fail "missing in system disk: $p"
done
ok=0; for p in /usr/sbin/ip /usr/bin/ip /bin/ip /usr/bin/busybox /usr/bin/curl; do debugfs -R "stat $p" "$S" 2>/dev/null | grep -q "Inode:" && ok=1; done
[ $ok = 1 ] || fail "no ip/busybox in guest"
for p in /home/mg/.claude/settings.json /home/mg/.claude/CLAUDE.md /home/mg/.claude/skills /home/mg/.claude/hooks; do
  debugfs -R "stat $p" "$D" 2>/dev/null | grep -q "Inode:" || fail "missing in data disk: $p"
done
[ -s "$MGD_HOME/stage/LOCAL_MODEL_EXCLUDED.md" ] || fail "LOCAL_MODEL_EXCLUDED.md missing"
if debugfs -R "ls -l /home/mg" "$D" 2>/dev/null | grep -q -E "keys.env|frank_vault|last-resort"; then fail "vault material in data disk"; fi
echo IMAGE_OK
