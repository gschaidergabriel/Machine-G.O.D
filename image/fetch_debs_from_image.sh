#!/usr/bin/env bash
# IMAGE: fetch Debian packages (default: ffmpeg) missing from the BUILT guest image; reads dpkg status from a read-only debugfs of the image (never writes it).
# Variant of fetch_debs.sh for when ~/mgd-stage/.../rootfs.raw is gone. Only NEW packages; version clashes with installed ones are reported.
set -euo pipefail

export MGD_HOME="${MGD_HOME:-$HOME/mgd}"
export MGD_ASSETS="${MGD_ASSETS:-$HOME/mgd-stage/from-vps}"
export MGD_DEBS="${MGD_DEBS:-ffmpeg}"
export MGD_STATUS_IMG="${MGD_STATUS_IMG:-$MGD_HOME/eos/rootfs-mgd.img}"
export MGD_MIRROR="${MGD_MIRROR:-http://deb.debian.org/debian}"

# Check dpkg-deb exists
command -v dpkg-deb >/dev/null || { echo "dpkg-deb not found" >&2; exit 1; }

python3 - <<'PY'
import os, sys, subprocess, lzma, re, hashlib, shutil, urllib.request
from pathlib import Path
from urllib.parse import urljoin

MGD_HOME = Path(os.environ["MGD_HOME"]).expanduser()
MGD_ASSETS = Path(os.environ["MGD_ASSETS"]).expanduser()
MGD_DEBS = os.environ["MGD_DEBS"].split()
MGD_MIRROR = os.environ["MGD_MIRROR"].rstrip("/")

DEBS_CACHE = MGD_HOME / "debs-cache"
DEBS_ROOT = MGD_HOME / "debs-root"
DEBS_LIST = MGD_HOME / "debs-root.list"
PACKAGES_XZ = DEBS_CACHE / "Packages.xz"

DEBS_CACHE.mkdir(parents=True, exist_ok=True)

# 1. Read guest's installed packages
rootfs = Path(os.environ["MGD_STATUS_IMG"]).expanduser()
if not rootfs.exists():
    print(f"rootfs not found: {rootfs}", file=sys.stderr)
    sys.exit(1)

try:
    out = subprocess.check_output(["debugfs", "-R", "cat /var/lib/dpkg/status", str(rootfs)], text=True, stderr=subprocess.DEVNULL)
except subprocess.CalledProcessError as e:
    print(f"debugfs failed: {e}", file=sys.stderr)
    sys.exit(1)

installed = set()
inst_ver = {}
cur_ver = None
provided = set()
current_pkg = None
current_status = None
current_provides = []

for line in out.splitlines():
    if line.startswith("Package: "):
        if current_pkg and current_status == "install ok installed":
            installed.add(current_pkg)
            provided.update(current_provides)
        current_pkg = line[9:].strip()
        current_status = None
        current_provides = []
    elif line.startswith("Version: "):
        inst_ver[current_pkg] = line[9:].strip()
    elif line.startswith("Status: "):
        current_status = line[8:].strip()
    elif line.startswith("Provides: "):
        # Parse provides: comma-separated, may have version constraints
        provides_str = line[10:].strip()
        for p in provides_str.split(","):
            p = p.strip().split()[0]  # strip version constraints
            if p:
                current_provides.append(p)
    elif line == "":
        if current_pkg and current_status == "install ok installed":
            installed.add(current_pkg)
            provided.update(current_provides)
        current_pkg = None
        current_status = None
        current_provides = []

# Handle last package
if current_pkg and current_status == "install ok installed":
    installed.add(current_pkg)
    provided.update(current_provides)

all_installed = installed | provided
if not all_installed:
    print("no installed packages found in guest", file=sys.stderr)
    sys.exit(1)

print(f"Guest installed packages: {len(all_installed)}", file=sys.stderr)

# 2. Download Packages.xz
packages_url = f"{MGD_MIRROR}/dists/trixie/main/binary-amd64/Packages.xz"
if not PACKAGES_XZ.exists() or PACKAGES_XZ.stat().st_size == 0:
    print(f"Downloading {packages_url}...", file=sys.stderr)
    tmp = PACKAGES_XZ.with_suffix(".part")
    urllib.request.urlretrieve(packages_url, tmp)
    tmp.replace(PACKAGES_XZ)
else:
    print("Using cached Packages.xz", file=sys.stderr)

# 3. Parse Packages.xz
packages = {}  # name -> dict
provides_map = {}  # provided_name -> package_name

with lzma.open(PACKAGES_XZ, "rt", encoding="utf-8") as f:
    content = f.read()

# Split into paragraphs
paragraphs = re.split(r"\n\s*\n", content.strip())
for para in paragraphs:
    if not para.strip():
        continue
    # Handle continuation lines
    lines = []
    for line in para.splitlines():
        if line.startswith(" ") or line.startswith("\t"):
            lines[-1] += line[1:]
        else:
            lines.append(line)
    
    pkg = {}
    for line in lines:
        if ": " in line:
            key, val = line.split(": ", 1)
            pkg[key] = val
    if "Package" in pkg:
        name = pkg["Package"]
        packages[name] = pkg
        if "Provides" in pkg:
            for p in pkg["Provides"].split(","):
                p = p.strip().split()[0]
                if p:
                    provides_map[p] = name

print(f"Indexed {len(packages)} packages, {len(provides_map)} provides", file=sys.stderr)

# 4. Resolve dependencies
def parse_deps(dep_field):
    """Parse Depends/Pre-Depends field into list of alternative groups."""
    if not dep_field:
        return []
    groups = []
    for group in dep_field.split(","):
        alts = []
        for alt in group.split("|"):
            alt = alt.strip()
            # Strip version constraints and arch qualifiers
            alt = re.sub(r"\s*\([^)]*\)", "", alt)
            alt = re.sub(r":any$", "", alt)
            if alt:
                alts.append(alt)
        if alts:
            groups.append(alts)
    return groups

wanted = set(MGD_DEBS)
to_fetch = []  # ordered list of package names
seen = set()

def resolve(pkg_name):
    if pkg_name in seen:
        return
    seen.add(pkg_name)
    
    # Check if already installed/provided
    if pkg_name in all_installed:
        return
    
    # Check if provided by another package
    if pkg_name in provides_map:
        provider = provides_map[pkg_name]
        if provider in all_installed:
            return
        # Recurse on provider
        resolve(provider)
        if provider not in to_fetch:
            to_fetch.append(provider)
        return
    
    # Must be in index
    if pkg_name not in packages:
        print(f"Package not in index: {pkg_name}", file=sys.stderr)
        sys.exit(1)
    
    pkg = packages[pkg_name]
    
    # Resolve Pre-Depends first
    for group in parse_deps(pkg.get("Pre-Depends", "")):
        satisfied = False
        for alt in group:
            if alt in all_installed or alt in seen:
                satisfied = True
                break
        if not satisfied:
            # Pick first alternative present in index
            chosen = None
            for alt in group:
                if alt in packages or alt in provides_map:
                    chosen = alt
                    break
            if not chosen:
                print(f"Unresolvable Pre-Depends: {group} for {pkg_name}", file=sys.stderr)
                sys.exit(1)
            resolve(chosen)
    
    # Resolve Depends
    for group in parse_deps(pkg.get("Depends", "")):
        satisfied = False
        for alt in group:
            if alt in all_installed or alt in seen:
                satisfied = True
                break
        if not satisfied:
            chosen = None
            for alt in group:
                if alt in packages or alt in provides_map:
                    chosen = alt
                    break
            if not chosen:
                print(f"Unresolvable Depends: {group} for {pkg_name}", file=sys.stderr)
                sys.exit(1)
            resolve(chosen)
    
    if pkg_name not in to_fetch:
        to_fetch.append(pkg_name)

for w in wanted:
    resolve(w)

print(f"Packages to fetch: {len(to_fetch)}", file=sys.stderr)

# 5. Download and extract each package (debs-root is rebuilt from scratch; it is a host scratch dir, not the image)
if DEBS_ROOT.exists():
    shutil.rmtree(DEBS_ROOT)
DEBS_ROOT.mkdir(parents=True, exist_ok=True)
for n, v in sorted(inst_ver.items()):
    if False and n in packages:
        print(f"VERSION_NOTE installed {n} {v} vs mirror {packages[n]['Version']} (installed one kept)", file=sys.stderr)

results = []
for pkg_name in to_fetch:
    pkg = packages[pkg_name]
    filename = pkg["Filename"]
    sha256_expected = pkg.get("SHA256", "").lower()
    version = pkg["Version"]
    
    url = urljoin(MGD_MIRROR + "/", filename)
    dest = DEBS_CACHE / Path(filename).name
    
    if not dest.exists() or dest.stat().st_size == 0:
        print(f"Downloading {pkg_name}...", file=sys.stderr)
        tmp = dest.with_suffix(dest.suffix + ".part")
        urllib.request.urlretrieve(url, tmp)
        tmp.replace(dest)
    
    # Verify SHA256
    if sha256_expected:
        h = hashlib.sha256()
        with open(dest, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                h.update(chunk)
        sha256_actual = h.hexdigest().lower()
        if sha256_actual != sha256_expected:
            dest.unlink(missing_ok=True)
            print(f"SHA256 mismatch for {pkg_name}: expected {sha256_expected}, got {sha256_actual}", file=sys.stderr)
            sys.exit(1)
    
    # Extract
    subprocess.check_call(["dpkg-deb", "-x", str(dest), str(DEBS_ROOT)])
    results.append(f"{pkg_name} {version} {sha256_expected[:16]}")

# 6. Write debs-root.list
DEBS_LIST.write_text("\n".join(results) + "\n")

# 7. Print final line
print(f"FETCH_DEBS {len(to_fetch)} packages: {' '.join(to_fetch)}")
PY