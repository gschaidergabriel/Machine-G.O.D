#!/usr/bin/env python3
"""Freeze the REAL stored signals used by vergleich.py into replay-data.json.gz (read-only SELECTs through the DB bridge; artikel ids shortened, no text exists in these tables).
  frames: f3_grid_v2_log (the GRID's own decision per frame)            turns: gw_wettbewerb rows with all ranks (the old GWT's competition) in the same time range
  labels: gw_lernen aggregate per artikel (n, belohnt): the old GWT's learned 'was it cited' outcome, only where n >= 3
Run:  python3 fasgwt/extract_replay.py"""
import gzip, hashlib, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "sync"))
import mgd_dbclient

c = mgd_dbclient.Connection(None, url=os.environ.get("MGD_DB_BRIDGE_URL", "http://127.0.0.1:8871"))
q = lambda sql: c.execute(sql).fetchall()
frames = [[r[0], r[1], r[2] or "", r[3] or "", int(r[4]), r[5], r[6]] for r in q("select id, ts, legacy_winner, v2_winner, abstain, max_score, thresh from f3_grid_v2_log order by ts, id")]
t0, t1 = frames[0][1], frames[-1][1]
turns, cur, tid = [], None, {}
for r in q("select ts, turn_id, artikel_id, rang, salienz, relevanz, neuheit, wert, zugelassen, gewaehlt from gw_wettbewerb where ts >= %r and ts <= %r and rang <= 80 order by ts, turn_id, rang" % (t0, t1)):
    if cur is None or cur["turn"] != r[1][-12:]:
        cur = {"ts": r[0], "turn": r[1][-12:], "c": []}
        turns.append(cur)
    cur["c"].append([hashlib.sha1(r[2].encode()).hexdigest()[:10], "e" if r[2].startswith("ereignis-") else "a", r[3], round(r[4], 5), round(r[5], 5), round(r[6], 5), round(r[7], 5), int(r[8]), int(r[9])])
lab = {}
want = {hashlib.sha1(x.encode()).hexdigest()[:10] for x in []}
rows = q("select artikel_id, sum(n), sum(belohnt) from gw_lernen group by artikel_id having sum(n) >= 3")
for a, n, b in rows:
    lab[hashlib.sha1(a.encode()).hexdigest()[:10]] = [int(n), int(b)]
used = {x[0] for t in turns for x in t["c"]}
lab = {k: v for k, v in lab.items() if k in used}
data = {"source": "unified.db via bridge, extracted by extract_replay.py", "frames": frames, "turns": turns, "labels": lab}
raw = json.dumps(data, separators=(",", ":")).encode()
out = os.path.join(HERE, "replay-data.json.gz")
with gzip.GzipFile(out, "wb", mtime=0) as f:
    f.write(raw)
print(json.dumps({"frames": len(frames), "turns": len(turns), "cands": sum(len(t["c"]) for t in turns), "labels": len(lab), "ts": [t0, t1], "sha256": hashlib.sha256(open(out, "rb").read()).hexdigest(), "bytes": os.path.getsize(out)}))
