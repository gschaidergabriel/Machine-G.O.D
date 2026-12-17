#!/usr/bin/env bash
# welle3-tausch.sh -- Welle 3 (mgd-72h; Kopie von welle2-tausch.sh): tausche das VM-Image (jetzt der Stand von Welle 2) + baue data.img neu + trage den Gast-Zustand zurueck. FUER DIE AUFSICHT; vom Bau-Agenten NICHT ausgefuehrt.
# usage: welle3-tausch.sh check      Vorpruefung, aendert nichts
#        welle3-tausch.sh swap       der eigentliche Tausch (VM wird ~4-6 min aus sein)
#        welle3-tausch.sh post       Nachpruefung (curl; POST_CHAT=0 = ohne Chat-Testnachricht), aendert sonst nichts
#        welle3-tausch.sh loop       >=17 min nach mgd up: waechst mg72_loop?
#        welle3-tausch.sh rollback   zurueck auf Image + data.img von vor Welle 3
# Telegram-Ankuendigung: macht die Aufsicht selbst (dieses Skript sendet nichts).
set -euo pipefail
MGD_HOME="${MGD_HOME:-$HOME/mgd}"; export MGD_HOME
ROOT="${ROOT:-$HOME/entityos-mgd}"
MGD="$ROOT/bin/mgd"; CARRY="$ROOT/sync/mgd-data-carry"
LIVE_IMG="$MGD_HOME/eos/rootfs-mgd.img"; NEW_IMG="$MGD_HOME/eos/rootfs-mgd.welle3.img"; OLD_IMG="$MGD_HOME/eos/rootfs-mgd.img.vor-welle3"
LIVE_DATA="$MGD_HOME/data.img"; OLD_DATA="$MGD_HOME/data.img.vor-welle3"
W2_IMG="$MGD_HOME/eos/rootfs-mgd.img.vor-welle2"; W2_DATA="$MGD_HOME/data.img.vor-welle2"   # Rueckweg von Welle 2: bleibt liegen, wird nie angefasst
CARRY_DIR="${CARRY_DIR:-/var/tmp/mgd-welle3-carry-swap}"
POST_CHAT="${POST_CHAT:-1}"   # post: 1 = eine Test-Nachricht an den Gast-Chat (Konversation welle3-post, schreibt eine Zeile in chat.jsonl); 0 = rein lesend
EXPECT_LIVE_MTIME=1797046899       # mtime des Live-Images (= Welle-2-Image, VM-Tausch Welle 2 am Sa 12.12. 04:41:39) beim Bau der Kopie; hat es sich geaendert, ist die Welle3-Kopie veraltet -> neu bauen: python3 image/inject_welle.py ~/mgd/eos/rootfs-mgd.welle3.img --fresh
PORT="${MGD_GUI_PORT:-8861}"; DESK="${MGD_DESK_PORT:-8867}"
say() { echo "[welle3 $(date +%H:%M:%S)] $*"; }
die() { say "ABBRUCH: $*"; exit 1; }

vm_running() { pgrep -f "qemu-system-x86_64 -name eos-vm" >/dev/null; }

check() {
  [ -f "$NEW_IMG" ] || die "Welle3-Image fehlt: $NEW_IMG"
  [ -x "$CARRY" ] || die "$CARRY fehlt"
  [ -f "$W2_IMG" ] && [ -f "$W2_DATA" ] || die "Welle-2-Rueckweg fehlt ($W2_IMG / $W2_DATA): nicht weitermachen, erst klaeren"
  [ "$OLD_IMG" != "$W2_IMG" ] && [ "$OLD_DATA" != "$W2_DATA" ] || die "interner Fehler: Welle-3-Rueckweg == Welle-2-Rueckweg"
  [ ! -e "$OLD_IMG" ] && [ ! -e "$OLD_DATA" ] || die "Rueckweg-Dateien existieren schon ($OLD_IMG / $OLD_DATA); erst wegsortieren, nie ueberschreiben"
  [ "$(stat -c %Y "$LIVE_IMG")" = "$EXPECT_LIVE_MTIME" ] || die "Live-Image wurde seit dem Bau der Kopie veraendert (mtime) -> Kopie neu bauen"
  local free; free=$(df -BG --output=avail "$MGD_HOME" | tail -1 | tr -dc 0-9); [ "$free" -ge 20 ] || die "weniger als 20 GB frei ($free GB)"
  e2fsck -fn "$NEW_IMG" >/dev/null 2>&1 || die "e2fsck -fn auf Welle3-Image nicht sauber"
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
  say "3/8 Welle3-Image einsetzen (cp, die Kopie bleibt als Reserve liegen)"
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
  # Welle 3: der Host-Browser-Consent (Andreas entscheidet am Host) darf NIE aus dem Gast ins neue data.img kommen
  debugfs -R 'stat /.mgd/browser_consent.json' "$LIVE_DATA" 2>&1 | grep -q 'File not found' || die "/.mgd/browser_consent.json ist im neuen data.img (darf nicht): Rueckweg $0 rollback"
  # neue Persona (guest-CLAUDE.md) und Memory-Erweiterung muessen im neuen data.img stehen
  [ "$(debugfs -R 'cat /CLAUDE.md' "$LIVE_DATA" 2>/dev/null | md5sum | cut -c1-32)" = "$(md5sum < "$ROOT/sync/guest-CLAUDE.md" | cut -c1-32)" ] || die "/CLAUDE.md im neuen data.img != sync/guest-CLAUDE.md"
  say "   Kontrolle: Memory projekte/ Dateien im neuen data.img: $(debugfs -R 'ls -p /.claude/projects/-home-mg-workspace/memory/projekte' "$LIVE_DATA" 2>/dev/null | grep -c '^/')  Verzeichnisse (Soll 4)"
  say "   Kontrolle: Chat-Sitzungen alt=$(debugfs -R 'ls /.claude/projects/-home-mg-workspace' "$OLD_DATA" 2>/dev/null | grep -c jsonl) neu=$(debugfs -R 'ls /.claude/projects/-home-mg-workspace' "$LIVE_DATA" 2>/dev/null | grep -c jsonl)"
  # Welle 3: Carry-Kontrolle - jede Datei, die im ALTEN data.img da war (Profile, Flags, Loop-State), muss im NEUEN da sein und identisch
  local cf cm_old cm_new; for cf in /.machine-god/amygdala/profile.json /.machine-god/thalamus/profile.json /.machine-god/gwt-vorstufe/ON /.machine-god/loop/vorschlaege-mgd.md /.mgd/loop/protokoll.md /.mgd/loop/hypothesen.json /.mgd/loop/mg72_loop.db /.machine-god/chat.jsonl; do
    if debugfs -R "stat $cf" "$OLD_DATA" 2>&1 | grep -q 'File not found'; then say "   Carry $cf: im alten data.img nicht vorhanden (uebersprungen)"; continue; fi
    cm_old=$(debugfs -R "cat $cf" "$OLD_DATA" 2>/dev/null | md5sum | cut -c1-32); cm_new=$(debugfs -R "cat $cf" "$LIVE_DATA" 2>/dev/null | md5sum | cut -c1-32)
    [ "$cm_old" = "$cm_new" ] && say "   Carry OK $cf" || die "Carry $cf weicht ab (alt $cm_old / neu $cm_new): Rueckweg $0 rollback"
  done
  [ "$(debugfs -R 'ls /.claude/projects/-home-mg-workspace' "$OLD_DATA" 2>/dev/null | grep -c jsonl)" = "$(debugfs -R 'ls /.claude/projects/-home-mg-workspace' "$LIVE_DATA" 2>/dev/null | grep -c jsonl)" ] || die "Zahl der Gast-Sitzungen alt != neu: Rueckweg $0 rollback"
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
  chk "gwt/status (mode, kein error, fasgwt-Teil)" /api/gwt/status "'error' not in d and d.get('mode') and d.get('fasgwt') is not None and d['fasgwt'].get('errors')==0"
  chk "thalamus: Feld profile da (Wert None = Profil nicht aktiviert, so gewollt)" /api/thalamus "'error' not in d and 'profile' in d"
  chk "gwt/vergleich"                      /api/gwt/vergleich "'error' not in d"
  chk "gwt/vorfilter Mund+Verlauf an"      /api/gwt/vorfilter "d['mund'] is True and d['verlauf'] is True and not d['aus']"
  chk "amygdala"                           /api/amygdala      "'error' not in d"
  chk "acc"                                /api/acc           "'error' not in d"
  chk "immune"                             /api/immune        "'error' not in d"
  chk "kamera/status"                      /api/kamera/status "'error' not in d"
  chk "health + omnibrain"                 /health            "d['omnibrain'] is True"
  # libgridv2rs.so: Datei im Image == Quelle (md5), Modus; der Import im Gast ist in der Wegwerf-Probe gemessen (ctypes + test_mgd_grid_v2 ohne Skip)
  local sm im; sm=$(md5sum < "$ROOT/guest/opt/mgd/lib/libgridv2rs.so" | cut -c1-32); im=$(debugfs -R 'cat /opt/mgd/lib/libgridv2rs.so' "$LIVE_IMG" 2>/dev/null | md5sum | cut -c1-32)
  [ "$sm" = "$im" ] && say "PASS libgridv2rs.so im Image (md5 $sm)" || { say "FAIL libgridv2rs.so im Image weicht ab ($sm / $im)"; bad=$((bad+1)); }
  # Welle 3: geaenderte MANIFEST-Ziele im Live-Image == Quelle (md5)
  local f; for f in hooks/pool_regel.py mgd_grid_v2.py mgd_grid_v2_golden.json test_mgd_grid_v2.py test_mgd_gwt_hook.py; do
    sm=$(md5sum < "$ROOT/guest/opt/mgd/$f" | cut -c1-32); im=$(debugfs -R "cat /opt/mgd/$f" "$LIVE_IMG" 2>/dev/null | md5sum | cut -c1-32)
    [ "$sm" = "$im" ] && say "PASS $f im Image (md5 ${sm:0:8})" || { say "FAIL $f im Image weicht ab ($sm / $im)"; bad=$((bad+1)); }
  done
  # Carry-Dateien im Live-data.img (nur Lesen)
  for f in /.machine-god/amygdala/profile.json /.machine-god/thalamus/profile.json /.machine-god/gwt-vorstufe/ON /.mgd/loop/protokoll.md; do
    debugfs -R "stat $f" "$LIVE_DATA" 2>&1 | grep -q 'File not found' && { say "FAIL Carry $f fehlt im data.img"; bad=$((bad+1)); } || say "PASS Carry $f da"
  done
  # Sprach-Regel: Hook im Gast liefert SPRACHE (nur lesend ueber die GUI: /api/config hat claude_md; Hook-Ausgabe selbst in der Probe gemessen)
  debugfs -R 'stat /opt/mgd/lib/libamythal.so' "$LIVE_IMG" 2>/dev/null | grep -q 'Type: regular' && say "PASS libamythal.so im Image" || { say "FAIL libamythal.so fehlt"; bad=$((bad+1)); }
  debugfs -R 'stat /.mgd/browser_consent.json' "$LIVE_DATA" 2>&1 | grep -q 'File not found' && say "PASS browser_consent.json im data.img: fehlt (soll)" || { say "FAIL browser_consent.json im data.img vorhanden"; bad=$((bad+1)); }
  say "Chat-Sitzungen im Gast (Dateizaehler am Image, VM-Lesezugriff nur lesend):"
  debugfs -R 'ls /.claude/projects/-home-mg-workspace' "$LIVE_DATA" 2>/dev/null | grep -c jsonl || true
  # mg72_loop waechst: Erstlauf <= 17 min nach mgd up (OnBootSec=15min); hier nur Stand zeigen, Pruefung per `post loop` spaeter
  local n; n=$(python3 "$ROOT/sync/mgd_dbclient.py" sql "select count(*) from mg72_loop" 2>/dev/null | grep -o '[0-9]\+' | tail -1 || true)
  say "mg72_loop Zeilen jetzt: ${n:-?} (merken; Zeitpunkt $(date +%H:%M)). Nach >=17 min: $0 loop"
  echo "${n:-0}" > /var/tmp/mgd-welle3-loop-n0
  if [ "$POST_CHAT" = 1 ]; then
    say "Persona-Antwort: Test-Nachricht an den Gast-Chat (Konversation welle3-post; max 150 s)"
    python3 - "$B" <<'PY' && say "PASS Persona-Antwort (neue guest-CLAUDE.md: Hintergrund-Zeile)" || { say "FAIL Persona-Antwort (keine Antwort / ohne Hintergrund-Zeile; omnipool noetig)"; bad=$((bad+1)); }
import sys, json, time, urllib.request
B = sys.argv[1]
def post(p, d):
    r = urllib.request.Request(B + p, data=json.dumps(d).encode(), headers={"Content-Type": "application/json"}); return json.load(urllib.request.urlopen(r, timeout=20))
def get(p): return json.load(urllib.request.urlopen(B + p, timeout=20))
r = post("/api/chat/send", {"text": "Wer bist du? Antworte in einem Satz.", "conv": "welle3-post"})
job = r["job"]; after = 0; text = ""; t0 = time.time()
while time.time() - t0 < 150:
    p = get("/api/chat/poll?job=%s&after=%d" % (job, after)); after = p.get("next", after)
    for e in p.get("events", []):
        if e.get("kind") in ("text", "result"): text = e.get("text", "") or text
    if p.get("done"): break
    time.sleep(3)
print(text[:300])
sys.exit(0 if text and "hintergrund" in text.lower() and not p.get("state") == "failed" else 1)
PY
  else
    say "Persona-Antwort uebersprungen (POST_CHAT=0)"
  fi
  [ "$bad" = 0 ] && say "POST OK" || { say "POST: $bad Pruefung(en) FEHLGESCHLAGEN -> $0 rollback erwaegen"; return 1; }
}

loop_check() {   # 17+ min nach mgd up: waechst mg72_loop? (Timer laeuft im Gast)
  local n0 n1; n0=$(cat /var/tmp/mgd-welle3-loop-n0 2>/dev/null || echo 0)
  n1=$(python3 "$ROOT/sync/mgd_dbclient.py" sql "select count(*) from mg72_loop" 2>/dev/null | grep -o '[0-9]\+' | tail -1)
  python3 "$ROOT/sync/mgd_dbclient.py" sql "select zyklus,ts_iso,hyp_id,verdict from mg72_loop order by zyklus desc limit 3" 2>/dev/null || true
  [ -n "$n1" ] && [ "$n1" -gt "$n0" ] && say "PASS mg72_loop gewachsen ($n0 -> $n1)" || { say "FAIL mg72_loop nicht gewachsen ($n0 -> ${n1:-?}); Timer pruefen"; return 1; }
}

rollback() {
  say "ROLLBACK: mgd down; Welle3-Image/-data.img beiseite; Rueckwege zurueck; mgd up"
  [ -f "$OLD_IMG" ] && [ -f "$OLD_DATA" ] || die "Rueckweg-Dateien fehlen ($OLD_IMG, $OLD_DATA)"
  "$MGD" down
  mv "$LIVE_IMG" "$MGD_HOME/eos/rootfs-mgd.img.welle3-fehl-$(date +%H%M)" 2>/dev/null || true
  mv "$LIVE_DATA" "$MGD_HOME/data.img.welle3-neu-$(date +%H%M)" 2>/dev/null || true
  mv "$OLD_IMG" "$LIVE_IMG"; mv "$OLD_DATA" "$LIVE_DATA"
  "$MGD" up
  for i in $(seq 1 100); do curl -sf -m 3 "http://127.0.0.1:$PORT/api/config" >/dev/null 2>&1 && break; sleep 3; done
  curl -sf -m 3 "http://127.0.0.1:$PORT/api/config" >/dev/null && say "ROLLBACK OK (alter Stand laeuft; Gast-Aenderungen seit dem Tausch sind nur in data.img.welle3-neu-*)" || die "GUI nach Rollback nicht erreichbar"
}

case "${1:-}" in check) check;; swap) swap;; post) post;; loop) loop_check;; rollback) rollback;; *) sed -n 2,10p "$0"; exit 2;; esac
