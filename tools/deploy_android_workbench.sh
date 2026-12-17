#!/usr/bin/env bash
# Deploy the Android Workbench (page skin + host bridge) onto a running Machine God, with backup and ROLLBACK.sh.
#   tools/deploy_android_workbench.sh DESK_DIR [BACKUP_DIR]
# Page: copies guest/opt/mgd/assets/android*.{js,css} into DESK_DIR/skin (no index.html rebuild needed, /classic/ loads them).
# Bridge: copies sync/mgd_android*.py + host/android + tools/update_android_links.py to ~/mgd/android-bridge and restarts the bridge
# (ports 8877/8878) from there with the old process's environment. Nothing is deleted; the old files stay in BACKUP_DIR.
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)"
DESK="${1:?desk dir}"; TS="$(date +%Y%m%d-%H%M%S)"
BK="${2:-$HOME/backups/mgd-android-wb-$TS}"; NEW="$HOME/mgd/android-bridge"
mkdir -p "$BK/skin" "$BK/bridge"
for f in android.js android.css android_phone.js android_phone.css; do [ -f "$DESK/skin/$f" ] && cp -p "$DESK/skin/$f" "$BK/skin/"; done
OLDPID="$(pgrep -f 'mgd_android.py serve' | head -1 || true)"
OLDCMD=""; OLDCWD="$HOME"
if [ -n "$OLDPID" ]; then
  OLDCMD="$(tr '\0' ' ' < /proc/$OLDPID/cmdline)"; OLDCWD="$(readlink -f /proc/$OLDPID/cwd)"
  tr '\0' '\n' < /proc/$OLDPID/environ | grep -E '^(MGD_[A-Z_]*|ANDROID_[A-Z_]*|PATH|HOME)=' | grep -v -E 'KEY|TOKEN|SECRET|PASS' > "$BK/bridge/env" || true
fi
# run dir (pid + log) follows the old bridge's MGD_HOME, so it lands where bin/mgd looks for it
OLDHOME="$(grep -m1 '^MGD_HOME=' "$BK/bridge/env" 2>/dev/null | cut -d= -f2- || true)"; RUN="${OLDHOME:-${MGD_HOME:-$HOME/mgd}}/eos/run"; mkdir -p "$RUN"
[ -d "$NEW" ] && cp -a "$NEW" "$BK/bridge/android-bridge.prev"
echo "$OLDCMD" > "$BK/bridge/cmd"; echo "$OLDCWD" > "$BK/bridge/cwd"
mkdir -p "$NEW/sync" "$NEW/host/android" "$NEW/tools"
cp -p "$SRC"/sync/mgd_android.py "$SRC"/sync/mgd_android_core.py "$SRC"/sync/mgd_android_profile.py "$SRC"/sync/mgd_android_kit.py "$NEW/sync/"
cp -p "$SRC"/host/android/*.json "$NEW/host/android/"; cp -p "$SRC/tools/update_android_links.py" "$NEW/tools/" 2>/dev/null || true
for f in android.js android.css android_phone.js android_phone.css; do cp -p "$SRC/guest/opt/mgd/assets/$f" "$DESK/skin/$f"; done
cat > "$BK/ROLLBACK.sh" <<EOF
#!/usr/bin/env bash
# Undo the Android Workbench deploy of $TS: old skin files back, bridge restarted from its old command.
set -e
cp -p "$BK"/skin/* "$DESK/skin/"
pkill -f "$NEW/sync/mgd_android.py serve" || true; sleep 1
cd "$OLDCWD"; env \$(cat "$BK/bridge/env" | xargs) setsid nohup $OLDCMD >>"$RUN/android.log" 2>&1 < /dev/null &
echo \$! > "$RUN/android.pid"; echo "rolled back (skin + bridge)"
EOF
chmod +x "$BK/ROLLBACK.sh"
PORTS="$(echo "$OLDCMD" | grep -oE 'serve( [0-9]+)*' | cut -d' ' -f2- || true)"; [ -n "$PORTS" ] || PORTS="8877 8878"
if [ -n "$OLDPID" ]; then kill -TERM "$OLDPID"; for i in $(seq 1 20); do kill -0 "$OLDPID" 2>/dev/null || break; sleep 0.25; done; fi
cd "$OLDCWD"
env $(cat "$BK/bridge/env" 2>/dev/null | xargs) setsid nohup python3 -I "$NEW/sync/mgd_android.py" serve $PORTS >>"$RUN/android.log" 2>&1 < /dev/null &
echo $! > "$RUN/android.pid"; sleep 2
echo "backup: $BK"; echo "rollback: $BK/ROLLBACK.sh"; echo "bridge pid: $(pgrep -f "$NEW/sync/mgd_android.py serve" | head -1)"
