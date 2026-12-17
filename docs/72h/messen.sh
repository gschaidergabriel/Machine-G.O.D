#!/usr/bin/env bash
# 30-min-Messung für STATUS.md (nur lesen)
cd ~/entityos-mgd
q(){ python3 sync/mgd_dbclient.py sql "$1" 2>&1 | tail -1; }
echo "zeit $(date +%F\ %H:%M) vm=$(bin/mgd status | head -1) disk=$(df --output=pcent / | tail -1 | tr -d ' ')"
echo "loop zyklen=$(q 'select count(*) from mg72_loop') letzter=$(q 'select zyklus||" "||ts_iso||" "||hyp_id||" "||verdict from mg72_loop order by zyklus desc limit 1')"
echo "gw_wettbewerb=$(q 'select max(rowid) from gw_wettbewerb') fas_vergleich=$(q 'select count(*) from mg72_gwt_vergleich') ab_lane=$(q 'select count(*) from mg72_grid_v2x_log')"
echo "thalamus=$(curl -s -m 10 http://127.0.0.1:8867/api/thalamus | python3 -c 'import sys,json;d=json.load(sys.stdin);print({k:d.get(k) for k in ("mode","seen","dropped","would_drop","errors")})' 2>&1)"
echo "amygdala=$(curl -s -m 10 http://127.0.0.1:8867/api/amygdala | python3 -c 'import sys,json;d=json.load(sys.stdin);print({k:d.get(k) for k in ("mode","profile","alarms","warns","errors","native")})' 2>&1)"
