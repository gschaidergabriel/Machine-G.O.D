#!/usr/bin/env python3
"""IMAGE (Owner-Welle 2026-12-09): write ALL files of guest/MANIFEST + the systemd links of the Welle into a COPY of the guest image (default ~/mgd/eos/rootfs-mgd.welle.img),
rootless with ONE debugfs -w -f script, same helpers as image/inject.py. Never touches the live image (refuses it) and never a running qemu's image.
usage: inject_welle.py [--fresh] [COPY]     --fresh = re-copy the live image first (cp --sparse=always --reflink=auto, then e2fsck -fy on the COPY only)
Rules: MANIFEST source missing on the host (e.g. stage/pulse/mg-pulse) = SKIP_MISSING_SRC (the image keeps what it has); owner of every file root:root, mode from MANIFEST;
mgd-improver.timer is linked into timers.target.wants; mgd-kamera is installed but NOT enabled (inert: needs /home/mg/.mgd/kamera/AN + targets.json). Prints WELLE_INJECTED."""
import importlib.util
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("inj", os.path.join(HERE, "inject.py"))
inj = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inj)
LIVE = os.path.join(inj.MGD_HOME, "eos", "rootfs-mgd.img")
LINKS = (("/etc/systemd/system/timers.target.wants/mgd-improver.timer", "../mgd-improver.timer"),
         ("/etc/systemd/system/timers.target.wants/mgd-loop.timer", "../mgd-loop.timer"),
         ("/etc/systemd/system/multi-user.target.wants/mgd-dbd.service", "../mgd-dbd.service"))   # DB bridge (needs /home/mg/.secret/db.token, else it exits and restarts quietly)


def main():
    args = [a for a in sys.argv[1:] if a != "--fresh"]
    copy = os.path.abspath(args[0]) if args else os.path.join(inj.MGD_HOME, "eos", "rootfs-mgd.welle.img")
    if os.path.realpath(copy) == os.path.realpath(LIVE):
        sys.exit("refusing: copy == live image")
    if subprocess.run(["pgrep", "-f", "qemu.*" + copy], capture_output=True).returncode == 0:
        sys.exit("copy is in use by a qemu, abort")
    if "--fresh" in sys.argv:
        if os.path.exists(copy):
            os.rename(copy, copy + ".alt")          # nothing is deleted
        subprocess.run(["cp", "--sparse=always", "--reflink=auto", LIVE, copy], check=True)
        if subprocess.run(["e2fsck", "-fy", copy], capture_output=True).returncode > 1:
            sys.exit("e2fsck -fy on the copy failed")
    if not os.path.isfile(copy):
        sys.exit("no copy " + copy + " (use --fresh)")
    inj.IMG = copy
    seen, skipped = set(), []
    for line in open(os.path.join(inj.ROOT, "guest", "MANIFEST")):
        if not line.strip():
            continue
        rel, target, mode = line.rstrip("\n").split("\t")
        src = os.path.normpath(os.path.join(inj.MGD_HOME, rel) if rel.startswith("stage/") else os.path.join(inj.ROOT, "guest", rel))
        if not os.path.isfile(src):
            skipped.append(target)
            print("SKIP_MISSING_SRC %s (%s)" % (target, src))
            continue
        if target in seen:
            print("DUP_MANIFEST_LINE %s (written once)" % target)
            continue
        seen.add(target)
        inj.add_file(src, target, int(mode, 8))
    for guest, tgt in LINKS:
        inj.add_link(guest, tgt)
    # debugfs `mkdir` of a directory that already exists allocates an inode and then fails: the inode stays behind without a bitmap bit (measured 2026-12-11: e2fsck -fn "Unconnected Verzeichnis Inode").
    # So the mkdir (and its two sif lines) is dropped for every directory the image already has.
    def _exists(d):
        r = subprocess.run(["debugfs", "-R", "stat " + d, copy], capture_output=True, text=True)
        return "Type: directory" in r.stdout
    have = {c.split(" ", 1)[1] for c in inj.cmds if c.startswith("mkdir ") and _exists(c.split(" ", 1)[1])}
    inj.cmds[:] = [c for c in inj.cmds if not ((c.startswith("mkdir ") and c.split(" ", 1)[1] in have) or (c.startswith("sif ") and c.split(" ")[1] in have))]
    script = copy + ".welle.cmd"
    open(script, "w").write("\n".join(inj.cmds) + "\n")
    print("injecting %d files, %d links (%d debugfs commands), skipped (source missing): %d" % (inj.counts["files"], inj.counts["links"], len(inj.cmds), len(skipped)), flush=True)
    r = subprocess.run(["debugfs", "-w", "-f", script, copy], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    last, bad = "", []
    for ln in r.stdout.splitlines():
        if ln.startswith("debugfs:"):
            last = ln[8:].strip()
        elif ln.strip() and not ln.startswith(("Allocated inode", "debugfs ")):
            ok = (last.startswith("rm ") and ("not found" in ln or "lookup" in ln)) or (last.startswith("mkdir ") and "exists" in ln)
            if not ok:
                bad.append("%s -> %s" % (last[:100], ln.strip()[:120]))
    os.remove(script)
    if bad:
        sys.exit("debugfs reported %d problems, first: %s" % (len(bad), "; ".join(bad[:5])))
    if subprocess.run(["e2fsck", "-fn", copy], capture_output=True).returncode:
        sys.exit("e2fsck -fn FAILED on the copy")
    print("WELLE_INJECTED")


if __name__ == "__main__":
    main()
