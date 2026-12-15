#!/bin/bash
# One command that reproduces every number of docs/72h/AMYGDALA-THALAMUS.md into amythal/results/. Heavy parts run under flock + nice + CARGO_BUILD_JOBS=2 (72h rules).
# usage: run_all.sh [signals.jsonl]
set -e
H=$(cd "$(dirname "$0")" && pwd); R=$H/results; mkdir -p "$R" /var/tmp/amythal-oracle-out
SIG=${1:-/var/tmp/amythal-data/signals.jsonl}
B="flock /var/tmp/mgd-build.lock nice -n 10 env CARGO_BUILD_JOBS=2 CARGO_TARGET_DIR=/var/tmp/mgd-target-amythal"
mem-guard
python3 "$H/gen_lex_rs.py" | diff -q - "$H/rs/src/lex.rs" >/dev/null || { echo "lex.rs stale: run gen_lex_rs.py > rs/src/lex.rs"; exit 2; }
$B cargo test --offline --release --manifest-path "$H/rs/Cargo.toml" 2>&1 | grep -E "^test |test result|^error" > "$R/crate-tests.txt"
$B cargo build --offline --release --manifest-path "$H/rs/Cargo.toml" 2>&1 | tail -1
cp /var/tmp/mgd-target-amythal/release/libamythal.so "$H/dist/libamythal.so"; cp "$H/dist/libamythal.so" "$H/../guest/opt/mgd/lib/libamythal.so"
sha256sum "$H/dist/libamythal.so" > "$R/libamythal.sha256"
objdump -T "$H/dist/libamythal.so" | grep -o "GLIBC_[0-9.]*" | sort -uV | tail -1 > "$R/glibc-max.txt"
"$H/oracle/run_oracle.sh" /var/tmp/amythal-oracle-out > /dev/null 2>&1; cp /var/tmp/amythal-oracle-out/oracle-tests.txt "$R/oracle-tests.txt"
python3 "$H/parity.py" /var/tmp/amythal-oracle-out > "$R/parity.json"
python3 "$H/bench.py" 3000 > "$R/bench.json"
python3 "$H/calibrate.py" --samples 6000 --signals "$SIG" --out "$H/profile.cal1.json" > "$R/calibration.json"
python3 "$H/gate_replay.py" "$SIG" > "$R/gate_replay.json"
cd "$H/../guest/opt/mgd"
for t in test_mgd_amygdala test_mgd_acc test_mgd_okulus_thalamus test_mgd_thalamus_gate test_mgd_amythal; do python3 $t.py > "$R/$t.json" || true; done
python3 - <<'P'
import json,glob,os
for f in sorted(glob.glob(os.path.join("/home/andreas/entityos-mgd/amythal/results","test_mgd_*.json"))):
    d=json.load(open(f)); print(os.path.basename(f), sum(v[0]=="PASS" for v in d.values()), "/", len(d))
P
