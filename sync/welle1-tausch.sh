#!/usr/bin/env bash
# welle1-tausch.sh -- Welle 1 (mgd-72h): tausche das VM-Image + baue data.img neu + trage den Gast-Zustand zurueck. FUER DIE AUFSICHT; vom Bau-Agenten NICHT ausgefuehrt.
# usage: welle1-tausch.sh check      Vorpruefung, aendert nichts
#        welle1-tausch.sh swap       der eigentliche Tausch (VM wird ~4-6 min aus sein)
#        welle1-tausch.sh post       Nachpruefung (curl), aendert nichts
#        welle1-tausch.sh rollback   zurueck auf Image + data.img von vor Welle 1
# Telegram-Ankuendigung: macht die Aufsicht selbst (dieses Skript sendet nichts).
set -euo pipefail
MGD_HOME="${MGD_HOME:-$HOME/mgd}"; export MGD_HOME
ROOT="${ROOT:-$HOME/entityos-mgd}"
MGD="$ROOT/bin/mgd"; CARRY="$ROOT/sync/mgd-data-carry"
LIVE_IMG="$MGD_HOME/eos/rootfs-mgd.img"; NEW_IMG="$MGD_HOME/eos/rootfs-mgd.welle1.img"; OLD_IMG="$MGD_HOME/eos/rootfs-mgd.img.vor-welle1"
LIVE_DATA="$MGD_HOME/data.img"; OLD_DATA="$MGD_HOME/data.img.vor-welle1"
CARRY_DIR="${CARRY_DIR:-/var/tmp/mgd-welle1-carry-swap}"
EXPECT_LIVE_MTIME=1796977713       # mtime des Live-Images beim Bau der Kopie (Do 11.12. 09:28); hat es sich geaendert, ist die Welle1-Kopie veraltet -> neu bauen: python3 image/inject_welle.py ~/mgd/eos/rootfs-mgd.welle1.img --fresh
PORT="${MGD_GUI_PORT:-8861}"; DESK="${MGD_DESK_PORT:-8867}"
say() { echo "[welle1 $(date +%H:%M:%S)] $*"; }
die() { say "ABBRUCH: $*"; exit 1; }

vm_running() { pgrep -f "qemu-system-x86_64 -name eos-vm" >/dev/null; }

check() {
  [ -f "$NEW_IMG" ] || die "Welle1-Image fehlt: $NEW_IMG"
  [ -x "$CARRY" ] || die "$CARRY fehlt"
  [ ! -e "$OLD_IMG" ] && [ ! -e "$OLD_DATA" ] || die "Rueckweg-Dateien existieren schon ($OLD_IMG / $OLD_DATA); erst wegsortieren, nie ueberschreiben"
  [ "$(stat -c %Y "$LIVE_IMG")" = "$EXPECT_LIVE_MTIME" ] || die "Live-Image wurde seit dem Bau der Kopie veraendert (mtime) -> Kopie neu bauen"
  local free; free=$(df -BG --output=avail "$MGD_HOME" | tail -1 | tr -dc 0-9); [ "$free" -ge 20 ] || die "weniger als 20 GB frei ($free GB)"
  e2fsck -fn "$NEW_IMG" >/dev/null 2>&1 || die "e2fsck -fn auf Welle1-Image nicht sauber"
  python3 -m py_compile "$ROOT/sync/mgd_sync.py" || die "mgd_sync.py compile"
  for f in guest/opt/mgd/mgd_loop.py guest/mgd-loop.timer guest/MANIFEST; do [ -f "$ROOT/$f" ] || die "fehlt $f"; done
  mem-guard || die "mem-guard sagt: warten"
  say "check OK (VM laeuft: $(vm_running && echo ja || echo nein))"
}

swap() {
  check
  trap 'say "FEHLER in Zeile $LINENO. VM bleibt aus. Rueckweg: $0 rollback"' ERR
  say "1/8 mgd down"; "$MGD" down
  ! vm_running || die "qemu laeuft noch"
  say "2/8 Rueckwege (mv, nichts geloescht)"
  mv "$LIVE_IMG" "$OLD_IMG"; mv "$LIVE_DATA" "$OLD_DATA"
  say "3/8 Welle1-Image einsetzen (cp, die Kopie bleibt als Reserve liegen)"
  cp --sparse=always --reflink=auto "$NEW_IMG" "$LIVE_IMG"
  say "4/8 Gast-Zustand aus dem ALTEN data.img sichern (nur lesend)"
  mkdir -p "$CARRY_DIR"; chmod 700 "$CARRY_DIR"
  [ -z "$(ls -A "$CARRY_DIR")" ] || die "$CARRY_DIR nicht leer"
  python3 "$CARRY" export "$OLD_DATA" "$CARRY_DIR"
  say "5/8 mgd sync (baut Stage + data.img NEU; enthaelt Hook-Merge, MUND_AN/VERLAUF_AN, output-styles, guest-CLAUDE.md, Tresor/omni.key/db.token/kamera aus ~/mgd/secret)"
  nice -n 10 "$MGD" sync
  [ -f "$LIVE_DATA" ] || die "mgd sync hat kein data.img gebaut"
  say "6/8 Gast-Zustand ins NEUE data.img (nur Fehlendes, Bestehendes bleibt)"
  python3 "$CARRY" import "$LIVE_DATA" "$CARRY_DIR" --dry
  python3 "$CARRY" import "$LIVE_DATA" "$CARRY_DIR"
  python3 "$CARRY" import "$LIVE_DATA" "$CARRY_DIR" --dry | grep -q 'mkdir 0, write 0, symlink 0' || die "zweiter Import-Trockenlauf nicht leer"
  e2fsck -fn "$LIVE_DATA" >/dev/null 2>&1 || die "e2fsck data.img"
  say "   Kontrolle: Chat-Sitzungen alt=$(debugfs -R 'ls /.claude/projects/-home-mg-workspace' "$OLD_DATA" 2>/dev/null | grep -c jsonl) neu=$(debugfs -R 'ls /.claude/projects/-home-mg-workspace' "$LIVE_DATA" 2>/dev/null | grep -c jsonl)"
  debugfs -R 'stat /etc/systemd/system/timers.target.wants/mgd-loop.timer' "$LIVE_IMG" 2>/dev/null | grep -q 'mgd-loop.timer' || die "mgd-loop.timer nicht verlinkt im Image"
  say "7/8 mgd up"; "$MGD" up
  say "8/8 warte auf GUI (max 300 s)"
  for i in $(seq 1 100); do curl -sf -m 3 "http://127.0.0.1:$PORT/api/config" >/dev/null 2>&1 && break; sleep 3; done
  curl -sf -m 3 "http://127.0.0.1:$PORT/api/config" >/dev/null || die "GUI :$PORT antwortet nicht (Rueckweg: $0 rollback; Konsole: $MGD_HOME/eos/run/console.log)"
  curl -sf -m 5 "http://127.0.0.1:$DESK/api/config" >/dev/null && say "Desk :$DESK antwortet" || say "WARNUNG Desk :$DESK antwortet nicht (nur falls desk.on gesetzt)"
  trap - ERR
  say "Tausch fertig. Weiter: $0 post"
}

post() {
  local B="http://127.0.0.1:$PORT" bad=0
  j() { curl -sf -m 8 "$B$1" 2>/dev/null; }
  chk() { local name="$1" path="$2" expr="$3" out; out=$(j "$path") || { say "FAIL $name: keine Antwort"; bad=$((bad+1)); return; }
          echo "$out" | python3 -c "import sys,json; d=json.load(sys.stdin); assert $expr, d" 2>/dev/null && say "PASS $name" || { say "FAIL $name: $(echo "$out" | head -c 200)"; bad=$((bad+1)); }; }
  chk "config: Hooks>=60, CLAUDE.md"      /api/config        "d['hooks_loaded']>=60 and d['claude_md']"
  chk "gwt/status"                         /api/gwt/status    "'error' not in d and d.get('mode')"
  chk "thalamus (NEU in Welle1)"           /api/thalamus      "'error' not in d"
  chk "gwt/vergleich (fasgwt, NEU)"        /api/gwt/vergleich "'error' not in d"
  chk "gwt/vorfilter Mund+Verlauf an"      /api/gwt/vorfilter "d['mund'] is True and d['verlauf'] is True and not d['aus']"
  chk "amygdala"                           /api/amygdala      "'error' not in d"
  chk "acc"                                /api/acc           "'error' not in d"
  chk "immune"                             /api/immune        "'error' not in d"
  chk "kamera/status"                      /api/kamera/status "'error' not in d"
  chk "health + omnibrain"                 /health            "d['omnibrain'] is True"
  say "Chat-Sitzungen im Gast (Dateizaehler am Image, VM-Lesezugriff nur lesend):"
  debugfs -R 'ls /.claude/projects/-home-mg-workspace' "$LIVE_DATA" 2>/dev/null | grep -c jsonl || true
  say "mgd-loop.timer: im Gast per systemctl ist ueber die GUI nicht erreichbar (Terminal-Tab = interaktive Maschine-God-Sitzung, kein Shell). Belege stattdessen:"
  say "  a) Image: debugfs -R 'stat /etc/systemd/system/timers.target.wants/mgd-loop.timer' $LIVE_IMG  (Link ../mgd-loop.timer)"
  say "  b) 17 min nach mgd up (OnBootSec=15min + <=60 s): python3 $ROOT/sync/mgd_dbclient.py sql \"select zyklus,ts_iso,hyp_id,verdict from mg72_loop order by zyklus desc limit 3\"  -> mindestens 1 Zeile = Timer lief im Gast"
  say "  c) Testdateien im Gast: python3 /opt/mgd/test_mgd_loop.py (28/28) liefen schon in der Wegwerf-Probe"
  [ "$bad" = 0 ] && say "POST OK" || { say "POST: $bad Pruefung(en) FEHLGESCHLAGEN -> $0 rollback erwaegen"; return 1; }
}

rollback() {
  say "ROLLBACK: mgd down; Welle1-Image/-data.img beiseite; Rueckwege zurueck; mgd up"
  [ -f "$OLD_IMG" ] && [ -f "$OLD_DATA" ] || die "Rueckweg-Dateien fehlen ($OLD_IMG, $OLD_DATA)"
  "$MGD" down
  mv "$LIVE_IMG" "$MGD_HOME/eos/rootfs-mgd.img.welle1-fehl-$(date +%H%M)" 2>/dev/null || true
  mv "$LIVE_DATA" "$MGD_HOME/data.img.welle1-neu-$(date +%H%M)" 2>/dev/null || true
  mv "$OLD_IMG" "$LIVE_IMG"; mv "$OLD_DATA" "$LIVE_DATA"
  "$MGD" up
  for i in $(seq 1 100); do curl -sf -m 3 "http://127.0.0.1:$PORT/api/config" >/dev/null 2>&1 && break; sleep 3; done
  curl -sf -m 3 "http://127.0.0.1:$PORT/api/config" >/dev/null && say "ROLLBACK OK (alter Stand laeuft; Gast-Aenderungen seit dem Tausch sind nur in data.img.welle1-neu-*)" || die "GUI nach Rollback nicht erreichbar"
}

case "${1:-}" in check) check;; swap) swap;; post) post;; rollback) rollback;; *) sed -n 2,8p "$0"; exit 2;; esac
