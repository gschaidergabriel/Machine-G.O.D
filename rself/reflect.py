"""Stage 4: reflection. The single path from staging (tentative) to the world model (unified.db). Pure measurement + rules, no model.
Promote only after repeated consistent evidence (n >= MIN_N over >= MIN_SPAN seconds, confidence >= MIN_CONF) or an explicit confirmation by Gabriel.
Contradiction (same slot, different value, both supported) blocks promotion and is flagged. Every decision is logged in `reflection`.
Whole path honors the pause switches (common.active()). Rollback: world row deleted, item returns to staging as 'held'."""
import os, sqlite3, time, json
from . import common

def P():
    g = lambda k, d: float(os.environ.get(k, d))
    return {"min_n": int(g("RSELF_MIN_N", 3)), "min_span": g("RSELF_MIN_SPAN", 600), "min_conf": g("RSELF_MIN_CONF", 0.55), "contra_win": g("RSELF_CONTRA_WIN", 7 * 86400), "min_gap": g("RSELF_MIN_GAP", 0)}

def _log(c, sid, dec, why): c.execute("INSERT INTO reflection(ts,staging_id,decision,reason) VALUES(?,?,?,?)", (common.now(), sid, dec, why))

def _world(c, r):
    wid = common.world_write(r["ent_id"], r["art"], r["wert"], r["konf"], json.dumps({"staging_id": r["id"], "n": r["n"], "span_s": round(r["last_ts"] - r["first_ts"]), "explicit": bool(r["explicit"]), "evid": r["evid"]}, default=str)[:900])
    c.execute("UPDATE staging SET status='promoted',world_id=?,promoted_ts=?,promoted_n=n WHERE id=?", (wid, common.now(), r["id"]))
    return wid

def reflect():
    ok, why = common.active()
    if not ok: return {"skipped": why}
    p = P(); c = common.db(); c.row_factory = sqlite3.Row; t = common.now(); out = {"promoted": 0, "held": 0, "contradiction": 0, "refreshed": 0}
    rows = c.execute("SELECT * FROM staging WHERE status IN ('tentative','promoted')").fetchall()
    for r in rows:
        if r["status"] == "promoted":      # refresh the world row only after substantial new evidence
            if r["n"] - (r["promoted_n"] or 0) >= p["min_n"] and t - r["promoted_ts"] >= max(p["min_span"], p["min_gap"]):
                _world(c, r); _log(c, r["id"], "refresh", f"n {r['promoted_n']}->{r['n']}"); out["refreshed"] += 1
            continue
        flag, dec, why = None, None, ""
        if r["slot"]:
            rivals = c.execute("SELECT id,key,n FROM staging WHERE ent_id=? AND art IN (?, 'praeferenz_bestaetigt') AND slot IS ? AND id!=? AND status!='rejected' AND last_ts>?",
                               (r["ent_id"], r["art"], r["slot"], r["id"], t - p["contra_win"])).fetchall()
            rivals = [x for x in rivals if x["n"] >= 2]
            if rivals and r["n"] >= 2: flag = "contradiction with " + ",".join(str(x["id"]) for x in rivals)
        span = r["last_ts"] - r["first_ts"]
        if flag: dec, why = "hold", flag; out["contradiction"] += 1
        elif r["explicit"]: dec, why = "promote", "explicit confirmation"
        elif r["n"] >= p["min_n"] and span >= p["min_span"] and r["konf"] >= p["min_conf"]: dec, why = "promote", f"n={r['n']} span={span:.0f}s conf={r['konf']:.2f}"
        else: dec, why = "wait", f"n={r['n']}/{p['min_n']} span={span:.0f}/{p['min_span']:.0f}s conf={r['konf']:.2f}/{p['min_conf']}"
        if r["art"] == "aussehen_drift" and r["konf"] < 0.6: flag = (flag or "") + " drift: cos<0.6"
        if flag: c.execute("UPDATE staging SET flag=? WHERE id=?", (flag.strip(), r["id"]))
        if dec == "promote": _world(c, r); out["promoted"] += 1
        elif dec == "hold": out["held"] += 1
        if dec != "wait" or r["n"] in (1, p["min_n"]): _log(c, r["id"], dec, why)
    c.commit(); c.close(); return out

def promote_explicit(sid):
    """Gabriel confirms one staged item by hand."""
    ok, why = common.active()
    if not ok: return {"skipped": why}
    c = common.db(); c.row_factory = sqlite3.Row; r = c.execute("SELECT * FROM staging WHERE id=?", (sid,)).fetchone()
    if not r or r["status"] == "promoted": c.close(); return {"error": "no such tentative item"}
    c.execute("UPDATE staging SET explicit=1,flag=NULL WHERE id=?", (sid,)); r = c.execute("SELECT * FROM staging WHERE id=?", (sid,)).fetchone()
    wid = _world(c, r); _log(c, sid, "promote", "explicit confirmation by Gabriel (CLI)"); c.commit(); c.close(); return {"world_id": wid}

def rollback(sid):
    c = common.db(); r = c.execute("SELECT world_id FROM staging WHERE id=? AND status='promoted'", (sid,)).fetchone()
    if not r: c.close(); return {"error": "not promoted"}
    u = sqlite3.connect(common.UNIFIED, timeout=30); n = u.execute("DELETE FROM f2_retina_obs WHERE quelle='retina_self' AND evid LIKE ?", (f'%"staging_id": {sid},%',)).rowcount; u.commit(); u.close()
    c.execute("UPDATE staging SET status='held',world_id=NULL,flag='rolled back' WHERE id=?", (sid,)); _log(c, sid, "rollback", f"{n} world row(s) removed"); c.commit(); c.close(); return {"world_rows_removed": n}

def delete(sid=None, all_=False):
    c = common.db()
    n = c.execute("DELETE FROM staging WHERE status!='promoted'").rowcount if all_ else c.execute("DELETE FROM staging WHERE id=? AND status!='promoted'", (sid,)).rowcount
    c.commit(); c.close(); return n

def listing():
    c = common.db(); r = c.execute("SELECT id,ent_id,art,key,n,round(konf,2),status,flag FROM staging ORDER BY id").fetchall(); c.close(); return r
