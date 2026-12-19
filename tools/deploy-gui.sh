#!/usr/bin/env bash
# Deploy the GUI files (mgd-gui.py, mgd_omnisearch.py, every assets/*) into the VM image, restart the VM and the host bridge.
# Rollback dir is printed by patch_image.py (~/mgd/backups/patch-*/ROLLBACK.sh). Takes about 25 s.
set -e
cd "$(dirname "$0")/.."
python3 tests/ui_check.py | tail -1
"$HOME/mgd-integrate-wt/bin/mgd" down
args=(guest/opt/mgd/mgd-gui.py:/opt/mgd/mgd-gui.py:0755 guest/opt/mgd/mgd_omnisearch.py:/opt/mgd/mgd_omnisearch.py:0755)
for m in mgd_sessions mgd_chromeview mgd_chrome mgd_media mgd_image mgd_video mgd_tube_ui mgd_name mgd_idguard; do [ -f guest/opt/mgd/$m.py ] && args+=("guest/opt/mgd/$m.py:/opt/mgd/$m.py:0755"); done
for b in mgd-show mgd-image mgd-research mgd-video; do [ -f guest/opt/mgd/bin/$b ] && args+=("guest/opt/mgd/bin/$b:/opt/mgd/bin/$b:0755"); done
for f in guest/opt/mgd/assets/*; do args+=("$f:/opt/mgd/assets/$(basename "$f"):0644"); done
python3 image/patch_image.py "${args[@]}" 2>&1 | tail -4
"$HOME/mgd-integrate-wt/bin/mgd" up
for _ in $(seq 1 60); do curl -s -m 2 -o /dev/null "http://127.0.0.1:${MGD_GUI_PORT:-8861}/" && echo UP && break; sleep 2; done
systemctl --user restart mgd-bridge.service 2>/dev/null || true
