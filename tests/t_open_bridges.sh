#!/usr/bin/env bash
# mgd open with the window already open must (re)start every host bridge: after `mgd down` (VM restart) the browser bridge 8865 stayed down,
# so Machine God lost his Chrome. Runs cmd_open from bin/mgd with stubbed helpers, starts nothing real. Prints OPEN-BRIDGES-OK on success.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
RUN="$TMP"; CALLED=""
eval "$(sed -n '/^bridges_up() {/p;/^cmd_open() {/,/^}/p' "$ROOT/bin/mgd")"
for f in mb_up phone_up browser_up mail_up files_up android_up setup_up wachat_up; do eval "$f() { CALLED=\"\$CALLED $f\"; }"; done
gui_open() { return 0; }; note() { :; }
cmd_open
for f in mb_up phone_up browser_up mail_up files_up android_up setup_up wachat_up; do
  case " $CALLED " in *" $f "*) ;; *) echo "FAIL: $f not started when the window is already open (called:$CALLED)"; exit 1 ;; esac
done
echo OPEN-BRIDGES-OK
