#!/bin/bash
# Build the ORIGINAL machine-god-v1 amygdala/acc/gating in a throw-away crate under /var/tmp, run its own tests, and dump oracle files for parity.py.
# usage: run_oracle.sh <outdir>   (needs ~/machine-god-v1; cargo offline; flock + nice + CARGO_BUILD_JOBS=2 as the 72h rules require)
set -e
OUT=${1:-/var/tmp/amythal-oracle-out}; mkdir -p "$OUT"
O=/var/tmp/mgd-amythal-oracle; V=$HOME/machine-god-v1; H=$(cd "$(dirname "$0")" && pwd)
rm -rf $O; mkdir -p $O/src/organs $O/tests
cp $V/src/organs/{amygdala.rs,amygdala_lex.rs,acc.rs} $O/src/organs/
sed -i 's/    fn fp_of/    pub fn fp_of/' $O/src/organs/amygdala.rs
sed -e '/^use serde/d' -e 's/, Serialize, Deserialize//' -e '/#\[serde(/d' $V/src/arbeitsraum/gating.rs > $O/src/gating.rs
printf '[package]\nname = "machine-god-oracle"\nversion = "0.0.0"\nedition = "2024"\n[lib]\nname = "machine_god"\npath = "src/lib.rs"\n[[example]]\nname = "dump"\npath = "dump.rs"\n' > $O/Cargo.toml
printf 'pub mod organs { pub mod amygdala; pub mod acc; }\npub mod gating;\n' > $O/src/lib.rs
cp $V/tests/organs_amygdala_test.rs $V/tests/organs_acc_test.rs $O/tests/
{ echo 'use machine_god::gating::{Config, Gating, Kanal, Modus, RELAY_SCHWELLE, Signal, endgain};'; sed -n '/^fn nahe/,/^\/\/ ---- workspace end to end/p' $V/src/arbeitsraum/tests.rs | sed '$d' | sed 's/super::gating::GateResult/machine_god::gating::GateResult/'; printf '#[test]\nfn relay_schwelle_ist_original() {\n    assert!(nahe(RELAY_SCHWELLE, 0.25));\n}\n'; } > $O/tests/gating_tests.rs
cp $H/dump.rs $O/dump.rs
cd $O
B="flock /var/tmp/mgd-build.lock nice -n 10 env CARGO_BUILD_JOBS=2 CARGO_TARGET_DIR=/var/tmp/mgd-target-amythal"
$B cargo test --offline 2>&1 | grep -E "^test |test result|^error" > "$OUT/oracle-tests.txt" || true
$B cargo build --offline --release --example dump 2>&1 | tail -1
D=/var/tmp/mgd-target-amythal/release/examples/dump
[ -f "$OUT/corpus.txt" ] && $D amy < "$OUT/corpus.txt" > "$OUT/oracle-amy.txt"
$D gate ${CASES:-40} ${CALLS:-300} > "$OUT/oracle-gate.txt"
$D acc ${ACC_CASES:-20} ${ACC_CALLS:-200} > "$OUT/oracle-acc.txt"
echo done "$OUT"; tail -3 "$OUT/oracle-tests.txt"
