#!/usr/bin/env bash
# Shared definitions for mgd-cutover-vorbereiten / -umschalten / -rueckweg (sourced, not run). See docs/umzug/db-cutover-vergleich.md.
# Two worlds: REAL (the live host) and PROBE (a sandbox directory with COPIES, no systemctl, no qemu, no live path is ever written).
set -euo pipefail
SYNC="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
ROOT="$(dirname "$SYNC")"
HOME_="${HOME}"
TOOL="$SYNC/mgd_db_migrate.py"; CLIENT="$SYNC/mgd_dbclient.py"; INV="$SYNC/mgd_db_inventory.py"; DROPINS="$SYNC/mgd_cutover_dropins.py"; DELTA="$SYNC/mgd_db_delta.py"; MIRROR="$SYNC/mgd-db-mirror"

# --- unit lists (final list: docs/umzug/db-cutover-vergleich.md section 4; every name is checked against `systemctl --user` at run time) ---
GUARD_UNITS=(frank-db-wache frank-db-snapshot frank-db-snapshot-stuendlich frank-db-probe uu-sync)   # stay OFF for good: the first four would "repair" the frozen file; uu-sync needs sqlite3 create_function (uu_core.py), which the bridge cannot do -> belongs into the VM (open)
TIMER_UNITS=(retrieval-waechter frank3-improver frank-heal neue-systeme-gwt okulus-wache grid10-regressions-waechter grid10-wettbewerbswaechter)
DAEMON_UNITS=(retina-zentrale grid-koerper okulus frank-brain-chatgpt frank-sichtsatz retina-reaktion retina-sichtd pc-buero)
# daemons that must NEVER be stopped by this tool (Regel 8: smart-home, EntityOS container, voice mode, grid standby)
NEVER_TOUCH=(entityos frank-grid-standby frankenstein-gespraechsmodus)

# --- worlds ---
if [ -n "${MGD_CUTOVER_PROBE:-}" ]; then
  SB="$(readlink -f "$MGD_CUTOVER_PROBE")"; MODE=PROBE
  LIVE="$SB/host/unified.db"; B="$SB/backups"; MGDH="$SB/mgd"; UDIR="$SB/userunits"; SETTINGS="$SB/claude/settings.json"; BRIDGE_PORT="${MGD_DB_PORT:-28871}"
else
  SB=""; MODE=REAL
  LIVE=/var/lib/entityos/data/unified.db; B="$HOME_/backups/mgd-umzug-20261209"; MGDH="$HOME_/mgd"; UDIR="$HOME_/.config/systemd/user"; SETTINGS="$HOME_/.claude/settings.json"; BRIDGE_PORT="${MGD_DB_PORT:-8871}"
fi
BRAIN="$MGDH/brain.img"; TOKEN="$MGDH/secret/db.token"; DBFLAG="$MGDH/db/BRUECKE_AN"; FROZEN="$MGDH/db/HOST_DB_STILLGELEGT"; APPROVAL="$MGDH/db/FREIGABE_TEIL2"
BRIDGE_URL="http://127.0.0.1:$BRIDGE_PORT"; SPOOL="$HOME_/.local/state/mgd-dbspool"; [ "$MODE" = PROBE ] && SPOOL="$SB/spool"
SIZE="${MGD_CUTOVER_IMG_SIZE:-6G}"

log() { printf '%s %s\n' "$(date +%H:%M:%S)" "$*" | tee -a "${LOGFILE:-/dev/null}" >&2; }
die() { log "FEHLER: $*"; if declare -F notfall >/dev/null 2>&1 && [ -z "${IN_DIE:-}" ]; then IN_DIE=1; (exit 1); notfall; fi; exit 1; }   # before the swap a die() must restore the start state like an ERR does (found 2026-12-11: a plain exit left the host DB frozen and all units stopped)
sc() {  # systemctl --user, only in the REAL world; the probe records the call
  if [ "$MODE" = PROBE ]; then echo "systemctl --user $*" >> "$SB/systemctl.calls"; return 0; fi
  systemctl --user "$@"
}
unit_exists() { [ "$MODE" = PROBE ] && return 0; systemctl --user cat "$1" >/dev/null 2>&1; }
unit_active() { [ "$MODE" = PROBE ] && return 1; systemctl --user is-active --quiet "$1"; }
never() { local u; for u in "${NEVER_TOUCH[@]}"; do [ "$1" = "$u" ] && return 0; done; return 1; }
vm_pid() { local f="$MGDH/eos/run/qemu.pid" p; [ -s "$f" ] || return 1; p="$(cat "$f")"; [ -r "/proc/$p/cmdline" ] && tr '\0' ' ' </proc/$p/cmdline | grep -q -- '-name eos-vm' && echo "$p"; }
sha() { sha256sum "$1" | cut -c1-64; }
need_free_gib() { local avail want="${MGD_CUTOVER_MIN_GIB:-$2}"; avail=$(df -BG --output=avail "$1" | tail -1 | tr -dc 0-9); [ "$avail" -ge "$want" ] || die "weniger als $2 GiB frei auf $1 ($avail)"; }
port_free() { ! ss -ltn "sport = :$1" 2>/dev/null | grep -q LISTEN; }
bridge_ping() { MGD_DB_BRIDGE_URL="$BRIDGE_URL" python3 "$CLIENT" ping 2>/dev/null | grep -q '"ok": *true'; }
bridge_sql() { MGD_DB_BRIDGE_URL="$BRIDGE_URL" MGD_DB_BRIDGE_TOKEN_FILE="$TOKEN" python3 "$CLIENT" sql "$1"; }

# --- shared actions (need $STOPPED, $TOKEN, $SB, $BRAIN) ---
stop_units() {
  local u
  for u in "$@"; do
    never "$u" && { log "NIE anfassen: $u"; continue; }
    for kind in timer service; do
      if [ "$MODE" = PROBE ]; then echo "$u.$kind" >> "$STOPPED"; sc stop "$u.$kind"; continue; fi
      if unit_exists "$u.$kind" && unit_active "$u.$kind"; then echo "$u.$kind" >> "$STOPPED"; sc stop "$u.$kind"; log "gestoppt: $u.$kind"; fi
    done
  done
}
restart_stopped() {   # daemons first, timers last (reverse of the stop order is not needed, but timers must come after services)
  local u
  [ -s "$STOPPED" ] || return 0
  for u in $(grep '\.service$' "$STOPPED" | sort -u) ; do sc start "$u" || log "WARN Start $u fehlgeschlagen"; done
  for u in $(grep '\.timer$' "$STOPPED" | sort -u) ; do sc start "$u" || log "WARN Start $u fehlgeschlagen"; done
}
vm_up_real() {
  if [ "$MODE" = PROBE ]; then probe_vm_up; return; fi
  "$ROOT/bin/mgd" up
}
vm_down_real() {
  if [ "$MODE" = PROBE ]; then probe_vm_down; return; fi
  "$ROOT/bin/mgd" down
  ! vm_pid >/dev/null || die "VM laeuft noch"
}
probe_vm_up() {   # PROBE: a local mgd_dbd on the DB extracted from the NEW brain.img stands in for the VM
  mkdir -p "$SB/vmdata"; rm -f "$SB/vmdata/unified.db"*
  python3 "$TOOL" dump --image "$BRAIN" --inner /agentzero/unified.db --out "$SB/vmdata/unified.db" >/dev/null
  MGD_DBD_DB="$SB/vmdata/unified.db" MGD_DBD_TOKEN_FILE="$TOKEN" MGD_DBD_BIND=127.0.0.1 MGD_DBD_PORT="$BRIDGE_PORT" nohup python3 "$ROOT/guest/opt/mgd/mgd_dbd.py" > "$SB/vmdata/dbd.log" 2>&1 &
  echo $! > "$SB/vmdata/dbd.pid"; sleep 1
}
probe_vm_down() { [ -s "$SB/vmdata/dbd.pid" ] && kill "$(cat "$SB/vmdata/dbd.pid")" 2>/dev/null || true; rm -f "$SB/vmdata/dbd.pid"; }

