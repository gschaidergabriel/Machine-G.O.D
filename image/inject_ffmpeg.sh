#!/usr/bin/env bash
# IMAGE: inject debs-root (ffmpeg + deps, from fetch_debs_from_image.sh) into a COPY of the built guest image. Never touches the live image.
# Usage: inject_ffmpeg.sh [--fresh]     --fresh = re-copy ~/mgd/eos/rootfs-mgd.img first (cp --reflink=auto, then e2fsck -fy on the COPY only)
# Existing files in the image are NEVER overwritten: collisions are listed (SKIP_EXISTING) and left alone.
# Libraries: the image's /etc/ld.so.conf.d/x86_64-linux-gnu.conf already lists /usr/lib/x86_64-linux-gnu, and the glibc loader falls back to that
# default dir without ld.so.cache, so no ldconfig step is needed (verified by the boot test, tools/ffmpeg_probe.py).
set -euo pipefail
export MGD_HOME="${MGD_HOME:-$HOME/mgd}"
LIVE="$MGD_HOME/eos/rootfs-mgd.img"
COPY="${FF_COPY:-$MGD_HOME/eos/rootfs-mgd.ffmpeg.img}"
[ -d "$MGD_HOME/debs-root/usr" ] || { echo "debs-root missing: run image/fetch_debs_from_image.sh first" >&2; exit 1; }
if [ "${1:-}" = "--fresh" ]; then
  rm -f "$COPY"
  cp --sparse=always --reflink=auto "$LIVE" "$COPY"
  e2fsck -fy "$COPY" >/dev/null 2>&1 || [ $? -le 1 ]    # live image was dirty-mounted; fix the COPY only
fi
[ -f "$COPY" ] || { echo "no copy $COPY (use --fresh)" >&2; exit 1; }
[ "$(readlink -f "$COPY")" != "$(readlink -f "$LIVE")" ] || { echo "refusing: copy == live image" >&2; exit 1; }
if pgrep -af qemu | grep -F -- "$COPY" >/dev/null; then echo "copy is in use by a qemu, abort" >&2; exit 1; fi
here="$(cd "$(dirname "$0")" && pwd)"
python3 -I - "$here" "$COPY" <<'PY'
import os, subprocess, sys, importlib.util
here, copy = sys.argv[1], sys.argv[2]
spec = importlib.util.spec_from_file_location("inj", os.path.join(here, "inject.py"))
inj = importlib.util.module_from_spec(spec); spec.loader.exec_module(inj)
inj.IMG = copy
DEBS = inj.DEBS
skipdeb = lambda rel: any(rel == s or rel.startswith(s + "/") for s in inj.SKIP_DEB)
# 1. which target paths already exist in the image?
cand = []
for dp, dns, fns in os.walk(DEBS):
    rd = os.path.relpath(dp, DEBS)
    dns[:] = [d for d in dns if not skipdeb(os.path.normpath(os.path.join(rd, d)))]
    for n in fns + [d for d in dns if os.path.islink(os.path.join(dp, d))]:
        rel = os.path.normpath(os.path.join(rd, n))
        if not skipdeb(rel):
            cand.append(rel)
probe = "/tmp/inject_ffmpeg.probe.%d" % os.getpid()
open(probe, "w").write("".join("stat /%s\n" % inj.usrmerge(r) for r in cand))
out = subprocess.run(["debugfs", "-f", probe, copy], capture_output=True, text=True).stdout
os.remove(probe)
exist, last = set(), None
for line in out.splitlines():
    if line.startswith("debugfs:"):
        last = line.split("stat /", 1)[1] if "stat /" in line else None
    elif last and line.startswith("Inode:"):
        exist.add(last); last = None
    elif last and "not found" in line:
        last = None
skip_rel = {r for r in cand if inj.usrmerge(r) in exist}
for r in sorted(r for r in cand if __import__("re").search(r"\s", r)):
    print("SKIP_WHITESPACE /" + r); skip_rel.add(r)
for r in sorted(skip_rel):
    print("SKIP_EXISTING /" + inj.usrmerge(r))
# 2. build commands
inj.add_tree(DEBS, "/", skip=lambda rel: skipdeb(rel) or rel in skip_rel, mapper=inj.usrmerge)
# postinst replacement: Debian creates these two links via update-alternatives (no dpkg run here) -> direct links, only if absent
for lib, d in (("libblas.so.3", "blas"), ("liblapack.so.3", "lapack")):
    g = "/usr/lib/x86_64-linux-gnu/" + lib
    if os.path.lexists(os.path.join(DEBS, "usr/lib/x86_64-linux-gnu", d, lib)) and g not in exist:
        inj.add_link(g, d + "/" + lib)
        print("FIXUP_LINK %s -> %s/%s" % (g, d, lib))
script = copy + ".inject.cmd"
open(script, "w").write("\n".join(inj.cmds) + "\n")
print("injecting %d files, %d links (%d debugfs commands), skipped existing: %d" % (inj.counts["files"], inj.counts["links"], len(inj.cmds), len(skip_rel)), flush=True)
r = subprocess.run(["debugfs", "-w", "-f", script, copy], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
last, bad = "", []
for line in r.stdout.splitlines():
    if line.startswith("debugfs:"):
        last = line[8:].strip()
    elif line.strip() and not line.startswith(("Allocated inode", "debugfs ")):
        ok = (last.startswith("rm ") and ("not found" in line or "lookup" in line)) or (last.startswith("mkdir ") and "exists" in line)
        if not ok:
            bad.append("%s -> %s" % (last[:100], line.strip()[:120]))
os.remove(script)
if bad:
    print("PROBLEMS %d, first: %s" % (len(bad), "; ".join(bad[:5]))); sys.exit(1)
if subprocess.run(["e2fsck", "-fn", copy], capture_output=True).returncode:
    print("e2fsck -fn FAILED on copy"); sys.exit(1)
print("FFMPEG_INJECTED")
PY
