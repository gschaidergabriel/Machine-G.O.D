#!/usr/bin/env bash
# NICHT AUTOMATISCH AUSGEFUEHRT (Freigabe der Aufsicht/Andreas). Legt den Shim als erstes `python3` in ~/.local/bin
# (steht im Desktop-App-PATH VOR /usr/bin). Wirkung nur in Prozessen mit MGD_DB_BRIDGE_URL (settings.json env); sonst exec /usr/bin/python3.
# Rueckweg: rm ~/.local/bin/python3
set -e
src="$HOME/entityos-mgd/eins/pyshim-fix/python3"
[ -e "$HOME/.local/bin/python3" ] && { echo "~/.local/bin/python3 existiert schon, Abbruch"; exit 1; }
ln -s "$src" "$HOME/.local/bin/python3"
echo "installiert: $(readlink -f ~/.local/bin/python3)"
