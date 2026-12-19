#!/usr/bin/env python3
"""mgd_chat_cli: Nachricht an Machine God ueber den Chat-Kanal (wie Andreas), wartet auf Ende, druckt Ereignisse.
Aufruf: mgd_chat_cli.py <conv> <text|@datei> [max_sekunden]"""
import json, sys, time, urllib.request
B = "http://127.0.0.1:8861"
def call(path, data=None):
    req = urllib.request.Request(B + path, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"X-MGD": "1", "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=30))
conv, text = sys.argv[1], sys.argv[2]
if text.startswith("@"): text = open(text[1:], encoding="utf-8").read()
maxs = int(sys.argv[3]) if len(sys.argv) > 3 else 540
j = call("/api/chat/send", {"text": text, "conv": conv}); jid = j.get("job"); print("job", jid, flush=True)
after, t0 = 0, time.time()
while time.time() - t0 < maxs:
    p = call("/api/chat/poll?job=%s&after=%d" % (jid, after))
    for e in p.get("events", []):
        print("[%s] %s" % (e.get("kind"), e.get("text", "")[:1500]), flush=True)
    after = p.get("next", after + len(p.get("events", []))) if "next" in p else after + len(p.get("events", []))
    if p.get("state") in ("done", "failed", "error", "cancelled", "timeout"):
        print("STATE", p.get("state")); break
    time.sleep(5)
else:
    print("STATE still-running job", jid)
