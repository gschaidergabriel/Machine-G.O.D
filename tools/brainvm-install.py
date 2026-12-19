#!/usr/bin/env python3
"""Put the Omni brain INTO the MGD rootfs image (rootless, debugfs) and move the provider keys there. The VM must be stopped.
usage: brainvm-install.py [--image IMG] [--keys-src FILE] [--dry-run] [--keys-only] [--pyz-only] [--rollback-dir DIR]
Keys: only slots whose provider host is in host/egress-allow.txt (+ never GROQ_API_KEY/GROQ2_API_KEY); names + sha256[:8] are printed, never values.
Backs up every touched file into $MGD_HOME/backups/patch-<ts>-brainvm/ with ROLLBACK.sh. Env: MGD_HOME, BRAINVM_REPO."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

MGD_HOME = os.environ.get("MGD_HOME") or os.path.expanduser("~/mgd")
REPO = os.environ.get("BRAINVM_REPO") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_IMG = os.path.join(MGD_HOME, "eos", "rootfs-mgd.img")
PIDF = os.path.join(MGD_HOME, "eos", "run", "qemu.pid")
KEYS_GUEST = "/opt/mgd/secret/brain-keys.env"
PYZ_GUEST = "/opt/mgd/omni/API-OMNI-BRAIN.pyz"
NEVER = {"GROQ_API_KEY", "GROQ2_API_KEY"}
LINK_DIR = "/etc/systemd/system/multi-user.target.wants/"
LINE = re.compile(r"^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$")
G = lambda rel: os.path.join(REPO, "guest", rel)
# (repo path, guest path, mode): every guest file this change touched
FILES = [(G(u), "/etc/systemd/system/" + u, 0o644) for u in ("mgd-omni.service", "mgd-omni-selftest.service", "mgd-dbgw.service", "mgd-gui.service", "mgd-immune.service", "mgd-status.service")] + \
        [(G("opt/mgd/" + f), "/opt/mgd/" + f, 0o755) for f in ("mgd-immune.py", "test_mgd_immune.py", "mgd_omni_init.py", "test_mgd_omni_init.py", "mgd_omni_selftest.py", "test_mgd_omni_selftest.py")] + \
        [(G("opt/mgd/ca-bundle.crt"), "/opt/mgd/ca-bundle.crt", 0o644)]   # the image ships no CA certificates: every provider TLS handshake failed
PYZ = (os.path.join(REPO, "poolbrain", "API-OMNI-BRAIN.pyz"), PYZ_GUEST, 0o755)


def die(msg):
    print("ERROR: " + msg, file=sys.stderr)
    sys.exit(1)


def sh8(v):
    return hashlib.sha256(v.encode()).hexdigest()[:8]


def debugfs(img, args, write=False):
    r = subprocess.run(["debugfs"] + (["-w"] if write else []) + args + [img], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return [ln for ln in r.stdout.splitlines() if ln.strip() and not ln.startswith(("debugfs ", "Allocated inode"))]


def exists(img, path):
    return not any("not found" in ln.lower() for ln in debugfs(img, ["-R", "stat " + path]))


def providers_allowed(pyz, allow_file):
    allow = {ln.split("#")[0].strip().lower() for ln in open(allow_file)} - {""}
    z = zipfile.ZipFile(pyz)
    name = next(n for n in z.namelist() if n.endswith("providers_free.json"))
    out = []
    for p in json.loads(z.read(name)).get("providers", []):
        host = re.sub(r"^https?://([^/:]+).*$", r"\1", (p.get("check") or {}).get("url", "")).lower()
        if host in allow:
            pat = p.get("pattern")
            rx = re.compile("^" + re.escape(pat).replace(re.escape("{n}"), r"(\d*)") + "$") if pat else None
            out.append((p["id"], set(p.get("slots", [])), rx))
    return out


def build_keys(src, pyz, allow_file):
    provs = providers_allowed(pyz, allow_file)
    kept, lines = [], []
    for ln in open(src):
        m = LINE.match(ln.strip())
        if not m or ln.lstrip().startswith("#") or m.group(1) in NEVER or not m.group(2).strip().strip("\"'"):
            continue
        name, val = m.group(1), m.group(2).strip().strip("\"'")
        pid = next((i for i, slots, rx in provs if name in slots or (rx and rx.match(name))), None)
        if pid:
            kept.append((name, sh8(val), pid))
            lines.append("%s=%s\n" % (name, val))
    return kept, "".join(lines)


def wcmds(pairs):
    out = []
    for host, guest, mode in pairs:
        out += ["rm " + guest, "write %s %s" % (host, guest), "sif %s uid 0" % guest, "sif %s gid 0" % guest, "sif %s mode 0%o" % (guest, 0o100000 | mode)]
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--image", default=DEFAULT_IMG)
    ap.add_argument("--keys-src", default=os.path.expanduser("~/.config/omni-brain/keys.env"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--keys-only", action="store_true")
    ap.add_argument("--pyz-only", action="store_true")
    ap.add_argument("--rollback-dir")
    a = ap.parse_args()
    img = os.path.abspath(a.image)
    if not os.path.isfile(img):
        die("no image: " + img)
    if os.path.exists(PIDF) and os.path.isdir("/proc/" + (open(PIDF).read().strip() or "x")) and os.path.realpath(img) == os.path.realpath(DEFAULT_IMG):
        die("the VM is running: stop it first (bin/mgd down)")
    full = not (a.keys_only or a.pyz_only)
    tmp = tempfile.mkdtemp(prefix="brainvm-")
    os.chmod(tmp, 0o700)
    try:
        pairs, kept = [], []
        if a.pyz_only or full:
            for f in (PYZ[0],):
                if not os.path.isfile(f):
                    die("missing " + f)
            pairs.append(PYZ)
        if full:
            pairs += [p for p in FILES]
            for h, _g, _m in FILES:
                if not os.path.isfile(h):
                    die("missing " + h)
        if a.keys_only or full:
            kept, text = build_keys(a.keys_src, PYZ[0], os.path.join(REPO, "host", "egress-allow.txt"))
            if not kept:
                die("no usable key slots in " + a.keys_src)
            kf = os.path.join(tmp, "brain-keys.env")
            fd = os.open(kf, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(text)
            pairs.append((kf, KEYS_GUEST, 0o600))
            for n, h, p in kept:
                print("key %-22s %s  %s" % (n, h, p))
        mk = [d for d in ("/opt/mgd/omni", "/opt/mgd/secret") if (full or (d.endswith("omni") and a.pyz_only) or (d.endswith("secret") and a.keys_only))]
        links = [LINK_DIR + "mgd-omni.service", LINK_DIR + "mgd-omni-selftest.service"] if full else []
        if a.dry_run:
            print("DRY-RUN %d files, %d dirs, %d links into %s" % (len(pairs), len(mk), len(links), img))
            return 0
        bak = a.rollback_dir or os.path.join(MGD_HOME, "backups", "patch-" + time.strftime("%Y%m%d-%H%M%S") + "-brainvm")
        os.makedirs(bak, mode=0o700)
        os.chmod(bak, 0o700)
        undo = []
        for i, (_h, guest, mode) in enumerate(pairs):
            keep = os.path.join(bak, "%02d-%s" % (i, os.path.basename(guest)))
            debugfs(img, ["-R", "dump %s %s" % (guest, keep)])
            if os.path.isfile(keep) and os.path.getsize(keep):
                os.chmod(keep, 0o600)
                undo += wcmds([(keep, guest, mode)])
            else:
                undo.append("rm " + guest)
        relay = LINK_DIR + "mgd-relay.service"
        relay_was = full and exists(img, relay)
        cmds = []
        for d in mk:
            if not exists(img, d):
                cmds += ["mkdir " + d, "sif %s uid 0" % d, "sif %s gid 0" % d, "sif %s mode 040700" % d]
        cmds += wcmds(pairs)
        if full:
            cmds.append("rm " + relay)
            for l in links:
                cmds += ["rm " + l, "symlink %s ../%s" % (l, os.path.basename(l)), "sif %s uid 0" % l, "sif %s gid 0" % l]
            undo += ["rm " + l for l in links]
            if relay_was:
                undo.append("symlink %s ../mgd-relay.service" % relay)
        patch = os.path.join(bak, "patch.debugfs")
        open(patch, "w").write("\n".join(cmds).replace(os.path.join(tmp, "brain-keys.env"), "<KEYFILE>") + "\n")
        script = os.path.join(bak, "rollback.debugfs")
        open(script, "w").write("\n".join(undo) + "\n")
        marker = os.path.join(MGD_HOME, "brain-in-vm.on")
        rb = os.path.join(bak, "ROLLBACK.sh")
        open(rb, "w").write("#!/usr/bin/env bash\n# stop the VM first (bin/mgd down), then run this\nset -e\ndebugfs -w -f %s %s\ne2fsck -fn %s\nrm -f %s\n" % (script, img, img, marker))
        os.chmod(rb, 0o755)
        run_f = os.path.join(tmp, "run.debugfs")
        open(run_f, "w").write("\n".join(cmds) + "\n")
        bad = [ln for ln in debugfs(img, ["-f", run_f], write=True) if not ln.startswith("debugfs:") and "File not found by ext2_lookup" not in ln]
        if bad:
            die("debugfs reported: " + "; ".join(bad[:3]) + " | rollback: " + rb)
        if subprocess.run(["e2fsck", "-fn", img], capture_output=True).returncode:
            die("e2fsck -fn failed after the patch | rollback: " + rb)
        if a.keys_only or full:
            back = os.path.join(tmp, "back.env")
            debugfs(img, ["-R", "dump %s %s" % (KEYS_GUEST, back)])
            st = " ".join(debugfs(img, ["-R", "stat " + KEYS_GUEST]))
            if not os.path.isfile(back) or open(back).read() != text or not re.search(r"Mode:\s+0600", st) or not re.search(r"User:\s+0\b", st):
                die("key file in the image does not match (content/mode/owner) | rollback: " + rb)
        if full and os.path.realpath(img) == os.path.realpath(DEFAULT_IMG):
            open(marker, "w").write(time.strftime("%Y-%m-%dT%H:%M:%S") + "\n")
        print("BRAINVM_INSTALLED files=%d | rollback: %s" % (len(pairs), rb))
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
