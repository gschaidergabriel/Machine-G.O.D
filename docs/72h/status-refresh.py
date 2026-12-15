#!/usr/bin/env python3
"""aktualisiert in STATUS.md nur die Zeit und den Messblock der AKTUELL-Zeile (alles Übrige bleibt, wie die Aufsicht es zuletzt von Hand gesetzt hat)"""
import re,subprocess,time
H="/home/andreas/entityos-mgd/docs/72h/"
try:
    m=subprocess.run([H+"messen.sh"],capture_output=True,text=True,timeout=100).stdout.strip().splitlines()
except Exception as e:
    m=["x","MESSUNG-TIMEOUT (DB-Brücke antwortet nicht, Host-Swap-Druck)"]
kurz=" ; ".join(x.strip() for x in m[1:]) if m else "keine Messung"
s=open(H+"STATUS.md").read()
t=time.strftime("%Y-%m-%d %H:%M")
def f(mo):
    z=mo.group(2)
    z=re.sub(r" \|\| AUTOMESSUNG:.*$","",z)
    return mo.group(1)+t+" |"+z.split("|",1)[1].rstrip("\n")+" || AUTOMESSUNG: "+kurz+"\n"
s=re.sub(r"(## AKTUELL\n)(\d{4}-\d\d-\d\d \d\d:\d\d \|.*\n)",f,s,count=1)
open(H+"STATUS.md","w").write(s)
print(t,kurz[:200])
