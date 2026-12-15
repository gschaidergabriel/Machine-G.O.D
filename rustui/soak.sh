#!/bin/bash
# Soak for the Rust UI. Examples:
#   rustui/soak.sh --minutes 30 --fake      (reconnect soak against a fake VM, chats + VM outages)
#   rustui/soak.sh --minutes 30 --live      (read-only against the real VM GUI)
#   rustui/soak.sh --minutes 1440 --live    (24 h soak by the supervisor before UI_RESULT: PASS)
# Needs: release binary (cargo build --release -p mgd-rustui-server) and rustui/dist (rustui/build-client.sh).
cd "$(dirname "$0")" || exit 1
mem-guard || exit 75
exec nice -n 10 python3 soak.py "$@"
