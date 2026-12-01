#!/usr/bin/env python3
"""Replace single files inside the existing $MGD_HOME/eos/rootfs-mgd.img (rootless, debugfs), for when the base assets of a
full build (image/inject.py) are not on this host. The VM must be stopped. Every replaced file is dumped first into
$MGD_HOME/backups/patch-<time>/ next to a ROLLBACK.sh that writes the old files back.

usage: patch_image.py HOSTFILE:GUESTPATH[:MODE] ...     e.g. patch_image.py guest/opt/mgd/mgd-gui.py:/opt/mgd/mgd-gui.py:0755
"""
import os
import re
import subprocess
import sys
import time

MGD_HOME = os.environ.get("MGD_HOME") or os.path.expanduser("~/mgd")
IMG = os.path.join(MGD_HOME, "eos", "rootfs-mgd.img")
PIDF = os.path.join(MGD_HOME, "eos", "run", "qemu.pid")


def die(msg):
    print("ERROR: " + msg, file=sys.stderr)
    sys.exit(1)


def debugfs(args, write=False):
    r = subprocess.run(["debugfs"] + (["-w"] if write else []) + args + [IMG], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return [ln for ln in r.stdout.splitlines() if ln.strip() and not ln.startswith(("debugfs ", "Allocated inode"))]


def write_cmds(pairs):
    out = []
    for host, guest, mode in pairs:
        out += ["rm " + guest, "write %s %s" % (host, guest), "sif %s uid 0" % guest, "sif %s gid 0" % guest, "sif %s mode 0%o" % (guest, 0o100000 | mode)]
    return out


def main():
    pairs = []
    for a in sys.argv[1:]:
        host, guest, *mode = a.split(":")
        host = os.path.abspath(host)
        if re.search(r"\s", host + guest) or not guest.startswith("/") or not os.path.isfile(host):
            die("bad pair: " + a)
        pairs.append((host, guest, int(mode[0], 8) if mode else os.stat(host).st_mode & 0o7777))
    if not pairs:
        die(__doc__)
    if os.path.exists(PIDF) and os.path.isdir("/proc/" + open(PIDF).read().strip()):
        die("the VM is running: stop it first (bin/mgd down)")
    bak = os.path.join(MGD_HOME, "backups", "patch-" + time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(bak)
    old = []
    for i, (host, guest, mode) in enumerate(pairs):
        keep = os.path.join(bak, "%02d-%s" % (i, os.path.basename(guest)))
        debugfs(["-R", "dump %s %s" % (guest, keep)])
        if os.path.isfile(keep) and os.path.getsize(keep):
            old.append((keep, guest, mode))      # a file that was not in the image before has nothing to roll back to
    script = os.path.join(bak, "rollback.debugfs")
    open(script, "w").write("\n".join(write_cmds(old)) + "\n")
    rb = os.path.join(bak, "ROLLBACK.sh")
    open(rb, "w").write("#!/usr/bin/env bash\n# stop the VM first (bin/mgd down), then run this\nset -e\ndebugfs -w -f %s %s\ne2fsck -fn %s\n" % (script, IMG, IMG))
    os.chmod(rb, 0o755)
    patch = os.path.join(bak, "patch.debugfs")
    open(patch, "w").write("\n".join(write_cmds(pairs)) + "\n")
    bad = [ln for ln in debugfs(["-f", patch], write=True) if not ln.startswith("debugfs:") and "File not found by ext2_lookup" not in ln]
    if bad:
        die("debugfs reported: " + "; ".join(bad[:3]) + " | rollback: " + rb)
    if subprocess.run(["e2fsck", "-fn", IMG], capture_output=True).returncode:
        die("e2fsck -fn failed after the patch | rollback: " + rb)
    print("IMAGE_PATCHED %d files | rollback: %s" % (len(pairs), rb))


if __name__ == "__main__":
    main()
