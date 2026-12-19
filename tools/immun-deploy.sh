#!/usr/bin/env bash
# immun-deploy.sh: bring the complete immune system into the LIVE VM image (guest side) and start the host doctor. FOR THE OWNER/SUPERVISOR: the build agent does NOT run `deploy` (it stops the VM ~1-2 min).
# What it changes in the image (only these 5 files; everything else of the image stays as other sessions patched it):
#   new     /opt/mgd/mgd_immun.py  mgd_immun_pruefer.py  test_mgd_immun.py
#   hunked  /opt/mgd/mgd-immune.py  mgd-gui.py   = the file taken FROM THE IMAGE + the immune hunks (tools/immun_apply.py; idempotent, exit 3 when an anchor is missing, nothing written)
# usage: immun-deploy.sh check      read-only: VM state, anchors, tests, free space, probe result of the image copy
#        immun-deploy.sh deploy     mgd down -> patch_image.py (backups + ROLLBACK.sh in ~/mgd/backups/patch-*) -> mgd up -> wait for /health and /api/immun
#        immun-deploy.sh post       read-only measurements after the deploy
#        immun-deploy.sh rollback   mgd down -> restore the two hunked files from the newest patch backup -> mgd up
# Rueckweg per hand: bash ~/mgd/backups/patch-<time>/ROLLBACK.sh (VM stopped), then bin/mgd up. The immune DB on the brain disk (/home/mg/.brain/immun) stays; it is only unused after a rollback.
set -euo pipefail
MGD_HOME="${MGD_HOME:-$HOME/mgd}"; export MGD_HOME
ROOT="${ROOT:-$HOME/entityos-mgd}"
MGD="$ROOT/bin/mgd"; IMG="$MGD_HOME/eos/rootfs-mgd.img"; PORT="${MGD_GUI_PORT:-8861}"
STAGE="${STAGE:-/var/tmp/immun-deploy-stage}"
say() { echo "[immun-deploy $(date +%H:%M:%S)] $*"; }
die() { say "ABBRUCH: $*"; exit 1; }
vm_running() { pgrep -f "qemu-system-x86_64 -name eos-vm" >/dev/null; }

stage() {
  rm -rf "$STAGE"; mkdir -p "$STAGE"
  for f in mgd-immune.py mgd-gui.py; do
    debugfs -R "cat /opt/mgd/$f" "$IMG" > "$STAGE/live-$f" 2>/dev/null
    [ -s "$STAGE/live-$f" ] || die "konnte $f nicht aus dem Image lesen"
  done
  python3 "$ROOT/tools/immun_apply.py" immune "$STAGE/live-mgd-immune.py" "$STAGE/mgd-immune.py" || die "Anker fuer mgd-immune.py fehlt (Image weicht ab): nichts geaendert"
  python3 "$ROOT/tools/immun_apply.py" gui "$STAGE/live-mgd-gui.py" "$STAGE/mgd-gui.py" || die "Anker fuer mgd-gui.py fehlt (Image weicht ab): nichts geaendert"
  # the link of the one immune entity (mgd_immune_link) must survive: it is in the live file and therefore in the staged one
  if grep -q mgd_immune_link "$STAGE/live-mgd-immune.py"; then grep -q mgd_immune_link "$STAGE/mgd-immune.py" || die "mgd_immune_link ging verloren"; fi
}

check() {
  say "VM laeuft: $(vm_running && echo ja || echo nein)"
  stage; say "Anker ok, Stage in $STAGE"
  for t in test_mgd_immun.py; do python3 "$ROOT/guest/opt/mgd/$t" | python3 -c 'import sys,json;d=json.loads(sys.stdin.read().strip().splitlines()[-1]);b=[k for k,v in d.items() if v[0]!="PASS"];print("host-Test %d/%d"%(len(d)-len(b),len(d)));sys.exit(1 if b else 0)' || die "Host-Test faellt"; done
  python3 "$ROOT/host/doktor/test_mgd_doktor.py" | python3 -c 'import sys,json;d=json.loads(sys.stdin.read().strip().splitlines()[-1]);b=[k for k,v in d.items() if v[0]!="PASS"];print("Doktor-Test %d/%d"%(len(d)-len(b),len(d)));sys.exit(1 if b else 0)' || die "Doktor-Test faellt"
  local free; free=$(df -BG --output=avail "$MGD_HOME" | tail -1 | tr -dc 0-9); [ "$free" -ge 10 ] || die "weniger als 10 GB frei"
  say "check OK"
}

deploy() {
  check
  trap 'say "FEHLER in Zeile $LINENO. Rueckweg: $0 rollback (VM bleibt ggf. aus: bin/mgd up)"' ERR
  say "1/4 mgd down (die VM ist ~1-2 min weg)"; "$MGD" down
  vm_running && die "qemu laeuft noch"
  stage
  say "2/4 Image patchen (Sicherung + ROLLBACK.sh werden angelegt)"
  python3 "$ROOT/image/patch_image.py" "$STAGE/mgd-immune.py:/opt/mgd/mgd-immune.py:0755" "$STAGE/mgd-gui.py:/opt/mgd/mgd-gui.py:0755" \
    "$ROOT/guest/opt/mgd/mgd_immun.py:/opt/mgd/mgd_immun.py:0755" "$ROOT/guest/opt/mgd/mgd_immun_pruefer.py:/opt/mgd/mgd_immun_pruefer.py:0755" \
    "$ROOT/guest/opt/mgd/test_mgd_immun.py:/opt/mgd/test_mgd_immun.py:0755"
  say "3/4 mgd up"; "$MGD" up
  for _ in $(seq 1 90); do curl -s -m 2 -o /dev/null "http://127.0.0.1:$PORT/health" && break; sleep 2; done
  say "4/4 warten auf den ersten Immun-Lauf (60 s)"; sleep 60
  post
}

post() {
  curl -sf -m 5 "http://127.0.0.1:$PORT/health" || die "GUI antwortet nicht"; echo
  curl -sf -m 8 "http://127.0.0.1:$PORT/api/immun" | python3 -c '
import sys, json
d = json.load(sys.stdin)
print("ampel=%s mode=%s alter_s=%s pruefer=%d offen=%d" % (d.get("ampel"), d.get("mode"), d.get("alter_s"), len(d.get("pruefer", {})), len(d.get("offen", []))))
for k, v in sorted(d.get("pruefer", {}).items()):
    print("  %-18s %-9s %s" % (k, v["status"], str(v["detail"])[:110]))
assert d.get("schema") == "MGD_IMMUN/v1", "kein MGD_IMMUN-Status"' || die "/api/immun liefert keinen Status"
  say "post OK (Schattenmodus: nichts wird selbst repariert, bis ~/.machine-god/immun/ARMED existiert)"
}

rollback() {
  say "mgd down"; "$MGD" down
  local bk; bk=$(ls -d "$MGD_HOME"/backups/patch-* | tail -1)
  [ -x "$bk/ROLLBACK.sh" ] || die "kein ROLLBACK.sh in $bk"
  say "Rueckweg aus $bk"; bash "$bk/ROLLBACK.sh"
  say "mgd up"; "$MGD" up
}

case "${1:-}" in check) check ;; deploy) deploy ;; post) post ;; rollback) rollback ;; *) sed -n 2,14p "$0"; exit 2 ;; esac
