#!/usr/bin/env bash
# Keeps the live voice server alive: restarts it after a crash with growing pause (2 s .. 60 s), pause resets after 2 minutes of stable running.
# Stops for good when ~/mgd/voice_stop exists. The voice block flag is not touched here (server and page own it).
cd "$(dirname "$0")" || exit 1
PY="${MGD_VOICE_PY:-$HOME/omega-voice/venv/bin/python}"
pause=2
while [ ! -e "$HOME/mgd/voice_stop" ]; do
  start=$(date +%s)
  "$PY" run_server.py
  up=$(( $(date +%s) - start ))
  [ "$up" -ge 120 ] && pause=2
  echo "voice server exited after ${up}s, restart in ${pause}s" >&2
  sleep "$pause"
  pause=$(( pause * 2 > 60 ? 60 : pause * 2 ))
done
