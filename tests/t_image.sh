#!/usr/bin/env bash
# CHECK image: build produces a consistent system disk with harness, units, network tool, and a data disk with the synced config
. "$(dirname "$0")/lib.sh"
# `mgd build` needs ~/mgd-stage/from-vps/eos/rootfs.raw (one-off base from the VPS, gone since the image is maintained by waves) and would REPLACE the live
# system disk: so it only runs on request (MGD_TEST_BUILD=1). Default = read-only checks of the existing images (image/check_image.sh + the paths below).
if [ "${MGD_TEST_BUILD:-}" = 1 ]; then "$MGD" build >/tmp/mgd-test-build.log 2>&1 || { tail -8 /tmp/mgd-test-build.log >&2; fail "mgd build rc!=0"; }; fi
bash "$ROOT/image/check_image.sh" | grep -q CHECK_IMAGE_OK || fail "image/check_image.sh"
S="$MGD_HOME/eos/rootfs-mgd.img"; D="$MGD_HOME/data.img"
[ -f "$S" ] && [ -f "$D" ] || fail "images missing"
e2fsck -fn "$S" >/dev/null 2>&1 || fail "e2fsck system disk"
# the data disk is mounted read-write by a running VM: fsck -n would report transient states, so only check it when the VM is down
if pgrep -f "qemu-system.*-name eos-vm" >/dev/null 2>&1; then :; else e2fsck -fn "$D" >/dev/null 2>&1 || fail "e2fsck data disk"; fi
for p in /opt/machine-god/machine-god-core /opt/machine-god/node_modules/@anthropic-ai/claude-agent-sdk-linux-x64/claude \
         /etc/systemd/system/mgd-net.service /etc/systemd/system/mgd-gui.service /etc/systemd/system/mgd-data.service /opt/mgd/mgd-gui.py; do
  debugfs -R "stat $p" "$S" 2>/dev/null | grep -q "Inode:" || fail "missing in system disk: $p"
done
ok=0; for p in /usr/sbin/ip /usr/bin/ip /bin/ip /usr/bin/busybox /usr/bin/curl; do debugfs -R "stat $p" "$S" 2>/dev/null | grep -q "Inode:" && ok=1; done
[ $ok = 1 ] || fail "no ip/busybox in guest"
# the data disk is written by the running VM: debugfs on it then reads a moving target (measured: false "missing" 11.12. 21:35), so it is only inspected when the VM is down
if ! pgrep -f "qemu-system.*-name eos-vm" >/dev/null 2>&1; then
for p in /home/mg/.claude/settings.json /home/mg/.claude/CLAUDE.md /home/mg/.claude/skills /home/mg/.claude/hooks; do
  debugfs -R "stat $p" "$D" 2>/dev/null | grep -q "Inode:" || fail "missing in data disk: $p"
done
fi
[ -s "$MGD_HOME/stage/LOCAL_MODEL_EXCLUDED.md" ] || fail "LOCAL_MODEL_EXCLUDED.md missing"
if ! pgrep -f "qemu-system.*-name eos-vm" >/dev/null 2>&1 && debugfs -R "ls -l /home/mg" "$D" 2>/dev/null | grep -q -E "keys.env|frank_vault|last-resort"; then fail "vault material in data disk"; fi
echo IMAGE_OK
