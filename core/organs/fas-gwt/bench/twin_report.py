"""Compare live D with the shadow twin R from the organ (read-only): steps, fires, armed, retries, verdict. Run now and again hours later."""
import json, urllib.request
d = json.load(urllib.request.urlopen("http://127.0.0.1:8482/status", timeout=5))["eca"]
r = d["twin_r"]
print(f"D: n={d['n']} A={d['A']} verdict={d['verdict']} fires={d['fires']} errors={d['errors']} ws_full={d.get('ws_full')}")
print(f"R: n={r['n']} A={r['A']} verdict={r['verdict']} fires={r['fires']} armed={r['armed']} retry={r['retry']} errors={r['errors']}")
