#!/usr/bin/env python3
"""G4/G7 helper. Default: no provider key VALUE (from the host key files) may appear in the MGD worktree, the poolbrain repo (files + git history),
the brainvm backup dirs or host run logs. Prints LEAK_FREE or the offending file + slot NAME (never a value).
--egress-log FILE: every line is host-only JSON (known fields, no path/query/header text), >=1 allow and >=1 deny -> EGRESS_LOG_OK."""
import glob
import json
import os
import re
import subprocess
import sys
import zipfile

HOME = os.path.expanduser("~")
REPO = os.environ.get("BRAINVM_REPO") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINE = re.compile(r"^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$")
SRC = [os.path.join(HOME, ".config/omni-brain/keys.env"), os.path.join(HOME, ".last-resort/keys.env")]
ROOTS = [REPO, os.path.join(HOME, "repos/github_all/poolbrain")]
EXTRA = glob.glob(os.path.join(os.environ.get("MGD_HOME") or os.path.join(HOME, "mgd"), "backups/patch-*-brainvm")) + \
        glob.glob(os.path.join(os.environ.get("MGD_HOME") or os.path.join(HOME, "mgd"), "eos/run/*.log")) + glob.glob(os.path.join(HOME, "mgd-test/eos/run/*.log"))
SKIP_EXT = (".img", ".qcow2", ".pyc")
FIELDS = {"ts", "host", "port", "verdict", "reason", "up", "down", "ms"}


def secrets():
    out = {}
    for f in SRC:
        try:
            for ln in open(f):
                m = LINE.match(ln.strip())
                v = m.group(2).strip().strip("\"'") if m else ""
                if m and not ln.lstrip().startswith("#") and len(v) >= 12:
                    out.setdefault(v.encode(), m.group(1))
        except OSError:
            pass
    return out


def blobs(path):
    if path.endswith(".pyz") or path.endswith(".zip"):
        try:
            z = zipfile.ZipFile(path)
            for n in z.namelist():
                yield path + "!" + n, z.read(n)
        except (OSError, zipfile.BadZipFile):
            pass
        return
    try:
        if os.path.getsize(path) < 64 << 20:
            yield path, open(path, "rb").read()
    except OSError:
        pass


def files():
    for r in ROOTS + EXTRA:
        if os.path.isfile(r):
            yield r
        for dp, dns, fns in os.walk(r):
            dns[:] = [d for d in dns if d not in (".git", "__pycache__", "node_modules", "dist")]
            for fn in fns:
                if not fn.endswith(SKIP_EXT):
                    yield os.path.join(dp, fn)


def leakcheck():
    sec = secrets()
    hits, n = [], 0
    for f in files():
        for name, data in blobs(f):
            n += 1
            hits += [(name, slot) for v, slot in sec.items() if v in data]
    for r in ROOTS:
        if os.path.isdir(os.path.join(r, ".git")):
            hist = subprocess.run(["git", "-C", r, "log", "--all", "-p", "--text"], capture_output=True).stdout
            hits += [(r + " (git history)", slot) for v, slot in sec.items() if v in hist]
    if not sec:
        print("NO_SECRETS_TO_CHECK_AGAINST", file=sys.stderr)
        return 2
    if hits:
        for name, slot in hits:
            print("LEAK %s holds a value of %s" % (name, slot))
        return 1
    print("LEAK_FREE files=%d values=%d" % (n, len(sec)))
    return 0


def egress_log(path):
    allow = deny = 0
    for i, ln in enumerate(open(path), 1):
        if not ln.strip():
            continue
        try:
            j = json.loads(ln[ln.index("{"):])
        except ValueError:
            print("line %d: not JSON" % i)
            return 1
        if set(j) - FIELDS or not re.fullmatch(r"[a-z0-9.\-]{1,255}|\?", str(j.get("host", "")).lower()) and not re.fullmatch(r"[0-9a-f:.]+", str(j.get("host", ""))):
            print("line %d: unexpected content" % i)
            return 1
        allow += j.get("verdict") == "allow"
        deny += j.get("verdict") == "deny"
    if not (allow and deny):
        print("need >=1 allow and >=1 deny, got allow=%d deny=%d" % (allow, deny))
        return 1
    print("EGRESS_LOG_OK allow=%d deny=%d" % (allow, deny))
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--egress-log":
        sys.exit(egress_log(sys.argv[2]))
    sys.exit(leakcheck())
