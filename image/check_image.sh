#!/usr/bin/env bash
# Read-only checks of the system disk. Prints CHECK_IMAGE_OK.
S="${MGD_HOME:-$HOME/mgd}/eos/rootfs-mgd.img"; bad=0
e2fsck -fn "$S" >/dev/null 2>&1 || { echo "e2fsck failed"; bad=1; }
for p in /opt/machine-god/machine-god-core /usr/local/bin/claude /etc/systemd/system/mgd-gui.service /opt/mgd/mgd-gui.py /usr/bin/ip /usr/bin/busybox /usr/bin/jq /usr/bin/sqlite3 /home/mg; do
  debugfs -R "stat $p" "$S" 2>/dev/null | grep -q "Inode:" || { echo "missing $p"; bad=1; }
done
debugfs -R "cat /etc/passwd" "$S" 2>/dev/null | grep -q '^mg:x:1000:1000' || { echo "no user mg"; bad=1; }
[ $bad = 0 ] && echo CHECK_IMAGE_OK
exit $bad
