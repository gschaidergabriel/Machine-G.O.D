#!/usr/bin/env bash
# Builds machine-god-setup_<version>_all.deb: system dependencies + the setup wizard in the app menu.
# The VM itself is installed per user by the wizard (it downloads the newest release).  usage: packaging/build-deb.sh VERSION [ICON.png]
set -euo pipefail
V="${1:?version, e.g. 2026.12.17}"; ICON="${2:-}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${OUT:-$PWD}"
W="$(mktemp -d)"; trap 'rm -rf -- "${W:?}"' EXIT
R="$W/root"
install -Dm755 "$HERE/install.sh" "$R/usr/bin/machine-god-setup"
mkdir -p "$R/usr/share/applications" "$R/DEBIAN"
cat >"$R/usr/share/applications/machine-god-setup.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Machine God Setup
Comment=Install or update Machine G.O.D. for this user
Exec=machine-god-setup
Icon=machine-god
Terminal=false
Categories=System;Utility;
DESK
chmod 644 "$R/usr/share/applications/machine-god-setup.desktop"
[ -n "$ICON" ] && install -Dm644 "$ICON" "$R/usr/share/icons/hicolor/512x512/apps/machine-god.png"
cat >"$R/DEBIAN/control" <<CTRL
Package: machine-god-setup
Version: $V
Architecture: all
Maintainer: Machine G.O.D. <252012607+gschaidergabriel@users.noreply.github.com>
Depends: qemu-system-x86, qemu-utils, e2fsprogs, fakeroot, dpkg, python3, python3-pil, curl, ca-certificates, zstd, xz-utils, openssl, util-linux, zenity
Recommends: whiptail
Section: utils
Priority: optional
Homepage: https://github.com/gschaidergabriel/Machine-G.O.D
Description: Machine G.O.D. setup wizard
 Installs everything Machine G.O.D. needs from the system and adds
 "Machine God Setup" to the app menu. Start it once: it downloads the
 newest release, asks for free model API keys and builds the VM for your user.
CTRL
cat >"$R/DEBIAN/postinst" <<'POST'
#!/bin/sh
set -e
echo "Machine God: open 'Machine God Setup' from the app menu (or run machine-god-setup) to finish the install for your user."
POST
chmod 755 "$R/DEBIAN/postinst"
dpkg-deb --root-owner-group --build "$R" "$OUT/machine-god-setup_${V}_all.deb" >/dev/null
echo "$OUT/machine-god-setup_${V}_all.deb"
