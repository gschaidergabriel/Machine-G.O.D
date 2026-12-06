#!/bin/bash
# Acceptance for the bio-gwt unit modules (docs/BIO_GWT_SPEC.md). Prints BIO_UNITS_OK only if all five contract test files pass.
cd "$(dirname "$0")/../guest/opt/mgd" || exit 2
ok=1
for m in ignition habit neuromod homeo allostat appraisal stdp critical resolve spontaneous; do
  out=$(python3 -m pytest -q -p no:cacheprovider test_mgd_bio_$m.py 2>&1 | tail -1)
  case "$out" in *passed*) case "$out" in *failed*|*error*) ok=0;; esac;; *) ok=0;; esac
  echo "$m: $out"
done
[ $ok = 1 ] && echo BIO_UNITS_OK
