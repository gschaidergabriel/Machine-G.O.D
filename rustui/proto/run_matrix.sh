#!/bin/bash
# frame-time matrix of the three prototypes against the Rust server on the test port; results as JSON lines
export BENCH_FLAGS="--use-angle=gl --use-gl=angle --ignore-gpu-blocklist"
OUT=${1:-/var/tmp/mgd-rustui-matrix.jsonl}; : > "$OUT"
for rep in 1 2; do for v in js leptos egui; do
  echo "{\"variant\":\"$v\",\"rep\":$rep,\"load\":\"$(cut -d' ' -f1 /proc/loadavg)\",\"r\":$(nice -n 5 node "$(dirname "$0")/bench.mjs" "http://127.0.0.1:8868/?v=$v&dur=20" 1 90 | tail -1)}" >> "$OUT"
done; done
for v in js leptos egui; do
  echo "{\"variant\":\"$v\",\"rep\":\"throttle4\",\"load\":\"$(cut -d' ' -f1 /proc/loadavg)\",\"r\":$(nice -n 5 node "$(dirname "$0")/bench.mjs" "http://127.0.0.1:8868/?v=$v&dur=20" 4 120 | tail -1)}" >> "$OUT"
done
echo MATRIX-DONE >> "$OUT"
