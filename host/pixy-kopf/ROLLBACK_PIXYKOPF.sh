#!/bin/bash
# Rueckweg PIXY-Kopf (15.12.2026). Stellt alles zurueck, was dieser Bau geaendert hat. Daten (Gesichtsvektoren) bleiben, ausser mit --daten-loeschen.
set -u
H=~
echo "1) Dienst aus"; systemctl --user disable --now pixy-kopf 2>/dev/null; rm -f $H/.config/systemd/user/pixy-kopf.service $H/.local/bin/pixy-kopf
echo "2) Retina-Gesichtshelfer zurueck"; cp -p $H/vision/gesicht3d_helfer.py.bak-vor-pixykopf-20261215 $H/vision/gesicht3d_helfer.py
echo "3) CPU-Quote zurueck (12 %)"; rm -f $H/.config/systemd/user/retina-sichtd.service.d/60-pixykopf-cpu.conf; systemctl --user daemon-reload; systemctl --user set-property --runtime retina-sichtd CPUQuota=12%
echo "4) retina-self zurueck (daemon.py, cameras.json -> Kamera-Gesichtsquelle wieder wie vorher; ACHTUNG: die nimmt /dev/video0 wieder, dann PIXY in der Retina AUS lassen)"
cp -p $H/retina-self/rself/daemon.py.bak-vor-pixykopf-20261215 $H/retina-self/rself/daemon.py
cp -p $H/.local/share/retina-self/cameras.json.bak-vor-pixykopf-20261215 $H/.local/share/retina-self/cameras.json
echo "5) Retina-Freigabe der PIXY zurueck (AUS) + Kopf in Privatmodus"; FREIGABE_BY="rollback-pixykopf" python3 $H/vision/freigabe.py aus camera:emeet-pixy-emeet-pixy-23c998; $H/.local/bin/pixy aus
cp -p $H/.local/share/omegacv1/sensor_approvals.json.bak-vor-pixykopf-20261215 /tmp/sensor_approvals.vor-pixykopf.json && echo "   (alte Register-Sicherung: /tmp/sensor_approvals.vor-pixykopf.json, nicht automatisch eingespielt)"
echo "6) Machine-God-Geraete sperren"
python3 - <<'P'
import json,os,urllib.request
d=json.load(open(os.path.expanduser("~/.config/mgd/pixy-kopf/geraete.json")))
for k,v in d.items():
    if not isinstance(v,dict): continue
    r=urllib.request.Request("http://127.0.0.1:8867/api/retina/device",data=json.dumps({"id":v["id"],"approved":False}).encode(),headers={"Content-Type":"application/json","X-MGD":"1"})
    print(k,urllib.request.urlopen(r,timeout=5).read()[:80])
P
echo "7) retina-sichtd neu starten (laedt den alten Helfer)"; systemctl --user restart retina-sichtd
if [ "${1:-}" = "--daten-loeschen" ]; then rm -rf $H/.local/share/pixy-kopf $H/.config/mgd/pixy-kopf; echo "Daten geloescht"; fi
echo fertig
# YOLO fuer die PIXY wieder an: touch ~/vision/PIXY_YOLO_AN ; sichtd_lite.py zurueck: cp -p ~/vision/sichtd_lite.py.bak-vor-pixykopf-20261215 ~/vision/sichtd_lite.py
