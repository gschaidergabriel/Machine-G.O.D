#!/bin/bash
cd "$(dirname "$0")/.." || exit 1
for f in tests/c[0-9]*_*.py; do python3 "$f" > /tmp/eca_$$.out 2>&1 || { echo "FAIL $f"; cat /tmp/eca_$$.out; exit 1; }; tail -n1 /tmp/eca_$$.out | head -c 160; echo; done
echo ECA_ALL_OK
