#!/usr/bin/env python3
"""Read-only collector of the REAL router signals (GET /api/gwt/inbox?consumer=gui, since=cursor) into a private jsonl under /var/tmp (never copied into reports; the calibration report carries only numbers).
usage: collect_signals.py <out.jsonl> [seconds]   (default one hour, every 20 s, tolerant to VM outages)"""
import json, os, sys, time, urllib.request
out = sys.argv[1]
end = time.time() + float(sys.argv[2] if len(sys.argv) > 2 else 3600)
seen, since = set(), 0
if os.path.exists(out):
    for l in open(out):
        try:
            d = json.loads(l); seen.add(d["id"] + "|" + str(d["seq"])); since = max(since, d["seq"])
        except (ValueError, KeyError):
            pass
while time.time() < end:
    try:
        with urllib.request.urlopen("http://127.0.0.1:8867/api/gwt/inbox?consumer=gui&since=%d&limit=100" % since, timeout=10) as r:
            items = json.load(r).get("items", [])
        with open(out, "a") as f:
            for it in items:
                k = it["id"] + "|" + str(it["seq"])
                if k not in seen:
                    seen.add(k); since = max(since, it["seq"]); f.write(json.dumps(it) + "\n")
    except Exception:                                                         # noqa: BLE001
        pass
    time.sleep(20)
