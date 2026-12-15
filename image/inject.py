#!/usr/bin/env python3
"""Build $MGD_HOME/eos/rootfs-mgd.img rootless: copy the EntityOS rootfs, grow it, inject harness + guest files + Debian packages + user mg
with ONE debugfs -w -f script. Prints IMAGE_BUILT. Env: MGD_HOME, MGD_ASSETS."""
import os
import re
import shutil
import stat
import subprocess
import sys

MGD_HOME = os.environ.get("MGD_HOME") or os.path.expanduser("~/mgd")
ASSETS = os.environ.get("MGD_ASSETS") or os.path.expanduser("~/mgd-stage/from-vps")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMG = os.path.join(MGD_HOME, "eos", "rootfs-mgd.img")
MGD_HARNESS_VERSION = os.environ.get("MGD_HARNESS_VERSION", "0.1.3")
HARNESS = os.path.join(ASSETS, "machine-god", MGD_HARNESS_VERSION)
DEBS = os.path.join(MGD_HOME, "debs-root")
CLAUDE = "/opt/machine-god/node_modules/@anthropic-ai/claude-agent-sdk-linux-x64/claude"
SKIP_DEB = ("usr/share/doc", "usr/share/man", "usr/share/info", "usr/share/locale", "usr/share/lintian", "usr/share/bash-completion", "var/lib/dpkg", "var/cache")
cmds, known_dirs, counts = [], set(), {"files": 0, "links": 0}


def die(msg):
    print("ERROR: " + msg, file=sys.stderr)
    sys.exit(1)


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def ensure_dir(path, uid=0, gid=0):
    parts, cur = [p for p in path.split("/") if p], ""
    for p in parts:
        cur += "/" + p
        if cur not in known_dirs:
            known_dirs.add(cur)
            cmds.append("mkdir " + cur)
            cmds.extend(["sif %s uid %d" % (cur, uid), "sif %s gid %d" % (cur, gid)])


def add_file(host, guest, mode=None):
    if re.search(r"\s", host + guest):
        die("whitespace in path: " + host)
    ensure_dir(os.path.dirname(guest))
    m = (mode if mode is not None else os.stat(host).st_mode) & 0o7777
    cmds.extend(["rm " + guest, "write %s %s" % (host, guest), "sif %s uid 0" % guest, "sif %s gid 0" % guest, "sif %s mode 0%o" % (guest, 0o100000 | m)])
    counts["files"] += 1


def add_link(guest, target):
    ensure_dir(os.path.dirname(guest))
    cmds.extend(["rm " + guest, "symlink %s %s" % (guest, target), "sif %s uid 0" % guest, "sif %s gid 0" % guest])
    counts["links"] += 1


def add_tree(src, dst, skip=lambda rel: False, mapper=lambda rel: rel):
    for dp, dns, fns in os.walk(src):
        rel_dir = os.path.relpath(dp, src)
        dns[:] = [d for d in dns if not skip(os.path.normpath(os.path.join(rel_dir, d))) and d != "__pycache__"]
        for name in dns + fns:
            host = os.path.join(dp, name)
            rel = os.path.normpath(os.path.join(rel_dir, name))
            if skip(rel):
                continue
            guest = os.path.join(dst, mapper(rel))
            if os.path.islink(host):
                t = os.readlink(host)
                if os.path.isabs(t) and t.startswith(os.path.expanduser("~")):
                    print("skip host-absolute symlink " + host)
                else:
                    add_link(guest, t)
            elif os.path.isdir(host):
                ensure_dir(guest)
            elif os.path.isfile(host):
                add_file(host, guest)


def usrmerge(rel):
    top = rel.split("/")[0]
    return "usr/" + rel if top in ("bin", "sbin", "lib", "lib64") else rel


def debugfs_cat(path):
    return run(["debugfs", "-R", "cat " + path, IMG]).stdout


def users(tmp):
    pw, gr = debugfs_cat("/etc/passwd"), debugfs_cat("/etc/group")
    sh, gsh = debugfs_cat("/etc/shadow"), debugfs_cat("/etc/gshadow")
    if not pw or not gr:
        die("cannot read /etc/passwd or /etc/group from the image")
    shadow_gid = int((re.search(r"^shadow:x:(\d+):", gr, re.M) or [0, 42])[1])
    add = {"passwd": (pw, "mg:x:1000:1000:Machine God:/home/mg:/bin/bash\n", 0o644, 0), "group": (gr, "mg:x:1000:\n", 0o644, 0),
           "shadow": (sh, "mg:!:20000:0:99999:7:::\n", 0o640, shadow_gid), "gshadow": (gsh, "mg:!::\n", 0o640, shadow_gid)}
    for name, (text, line, mode, gid) in add.items():
        if not text or re.search(r"^mg:", text, re.M):
            continue
        host = os.path.join(tmp, name)
        open(host, "w").write(text + ("" if text.endswith("\n") else "\n") + line)
        add_file(host, "/etc/" + name, mode)
        cmds.append("sif /etc/%s gid %d" % (name, gid))
    ensure_dir("/home/mg", 1000, 1000)


def main():
    for p in (os.path.join(ASSETS, "eos", "rootfs.raw"), os.path.join(HARNESS, "machine-god-core"), os.path.join(ROOT, "guest", "MANIFEST")):
        if not os.path.exists(p):
            die("missing input: " + p)
    if not os.path.isdir(DEBS):
        r = subprocess.run([os.path.join(ROOT, "image", "fetch_debs.sh")])
        if r.returncode:
            die("fetch_debs.sh failed")
    os.makedirs(os.path.dirname(IMG), exist_ok=True)
    if os.path.exists(IMG):
        os.remove(IMG)
    subprocess.run(["cp", "--sparse=always", os.path.join(ASSETS, "eos", "rootfs.raw"), IMG], check=True)
    with open(IMG, "r+b") as f:
        f.truncate(4 << 30)
    if run(["e2fsck", "-fy", IMG]).returncode > 1:
        die("e2fsck before resize failed")
    r = run(["resize2fs", IMG])
    if r.returncode:
        die("resize2fs: " + r.stderr[-200:])
    tmp = os.path.join(MGD_HOME, "eos", "tmp-inject")
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    # harness (without node_modules except @anthropic-ai)
    add_tree(HARNESS, "/opt/machine-god", skip=lambda rel: rel.startswith("node_modules/") and rel.split("/")[1] != "@anthropic-ai")
    # guest files listed in the MANIFEST
    for line in open(os.path.join(ROOT, "guest", "MANIFEST")):
        if not line.strip():
            continue
        rel, target, mode = line.rstrip("\n").split("\t")
        src = os.path.join(MGD_HOME, rel) if rel.startswith("stage/") else os.path.join(ROOT, "guest", rel)   # stage/ = host-built artefacts (the pulse binary)
        add_file(os.path.normpath(src), target, int(mode, 8))
    # Debian packages (usr-merge mapping, no docs)
    add_tree(DEBS, "/", skip=lambda rel: any(rel == s or rel.startswith(s + "/") for s in SKIP_DEB), mapper=usrmerge)
    if not os.path.lexists(os.path.join(DEBS, "usr/bin/ip")) and not os.path.lexists(os.path.join(DEBS, "usr/sbin/ip")):
        add_link("/usr/bin/ip", "busybox")
    add_link("/usr/local/bin/claude", CLAUDE)
    for u in ("mgd-net", "mgd-data", "mgd-brain", "mgd-relay", "mgd-status", "mgd-gui", "mgd-immune", "mgd-pulse", "mgd-dbgw", "mgd-powerkey"):
        add_link("/etc/systemd/system/multi-user.target.wants/%s.service" % u, "../%s.service" % u)
    users(tmp)
    extra = os.path.join(MGD_HOME, "extra-tree")
    if os.path.isdir(extra):
        add_tree(extra, "/")
    script = os.path.join(MGD_HOME, "eos", "inject.cmd")
    open(script, "w").write("\n".join(cmds) + "\n")
    print("injecting %d files, %d links (%d debugfs commands)" % (counts["files"], counts["links"], len(cmds)), flush=True)
    out = subprocess.run(["debugfs", "-w", "-f", script, IMG], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    last, bad = "", []
    for line in out.stdout.splitlines():
        if line.startswith("debugfs:"):
            last = line[8:].strip()
        elif line.strip() and not line.startswith(("Allocated inode", "debugfs ")):
            ok = (last.startswith("rm ") and ("not found" in line or "lookup" in line)) or (last.startswith("mkdir ") and "exists" in line)
            if not ok:
                bad.append("%s -> %s" % (last[:100], line.strip()[:120]))
    if bad:
        die("debugfs reported %d problems, first: %s" % (len(bad), "; ".join(bad[:3])))
    shutil.rmtree(tmp, ignore_errors=True)
    os.remove(script)
    if run(["e2fsck", "-fn", IMG]).returncode:
        die("e2fsck -fn failed after injection")
    print("IMAGE_BUILT")


if __name__ == "__main__":
    main()
