#!/usr/bin/env bash
# bin/mgd waits for /dev/kvm before falling back to TCG (at boot the ACL comes ~2 min after the VM start; the VM then ran under TCG all day,
# the GUI missed its health probe and was restarted every few minutes). Checks: the wait loop ends at once when it may (rw, MGD_KVM=tcg),
# and waits the full MGD_KVM_WAIT when /dev/kvm exists but is not usable. Prints KVM-WAIT-OK on success.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LOOP="$(grep -m1 'for i in $(seq 1 "${MGD_KVM_WAIT' "$ROOT/bin/mgd")" || { echo "FAIL: no kvm wait loop in bin/mgd"; exit 1; }
t() { local s=$SECONDS; eval "$LOOP"; echo $((SECONDS - s)); }
[ -e /dev/kvm ] || { echo "SKIP: no /dev/kvm here"; echo KVM-WAIT-OK; exit 0; }
if [ -r /dev/kvm ] && [ -w /dev/kvm ]; then [ "$(MGD_KVM_WAIT=5 t)" -le 1 ] || { echo "FAIL: waited although /dev/kvm is usable"; exit 1; }; fi
[ "$(MGD_KVM=tcg MGD_KVM_WAIT=5 t)" -le 1 ] || { echo "FAIL: waited although MGD_KVM=tcg"; exit 1; }
# unusable /dev/kvm: shadow the test with a stub that always fails
d=$(MGD_KVM_WAIT=2 bash -c "$(declare -f t); LOOP='${LOOP//\'/\'\\\'\'}'; test() { case \"\$1\" in -r|-w) return 1;; *) builtin test \"\$@\";; esac; }; [() { case \"\$1\" in -r|-w) return 1;; *) builtin [ \"\$@\";; esac; }; t")
[ "$d" -ge 2 ] || { echo "FAIL: did not wait for an unusable /dev/kvm (waited ${d}s)"; exit 1; }
echo KVM-WAIT-OK
