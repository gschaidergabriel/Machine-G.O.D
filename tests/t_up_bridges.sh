#!/usr/bin/env bash
# mgd down stops every host bridge, so mgd up must start them again (other sessions restart the VM with down+up; the browser bridge 8865 stayed dead
# and Machine God lost his Chrome). Runs cmd_up from bin/mgd with the VM reported as running and stubbed helpers. Prints UP-BRIDGES-OK on success.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
MGD_HOME="$TMP"; RUN="$TMP"; CALLED=""; touch "$TMP/data.img" "$TMP/brain.img"; mkdir -p "$TMP/eos"; touch "$TMP/eos/rootfs-mgd.img"
eval "$(sed -n '/^bridges_up() {/p;/^cmd_up() {/,/^}/p' "$ROOT/bin/mgd")"
for f in mb_up phone_up browser_up mail_up files_up android_up setup_up wachat_up; do eval "$f() { CALLED=\"\$CALLED $f\"; }"; done
omni_up() { :; }; cmd_build() { :; }; vm_pid() { echo 1; }
cmd_up
for f in mb_up phone_up browser_up mail_up files_up android_up setup_up wachat_up; do
  case " $CALLED " in *" $f "*) ;; *) echo "FAIL: mgd up does not start $f (called:$CALLED)"; exit 1 ;; esac
done
echo UP-BRIDGES-OK
