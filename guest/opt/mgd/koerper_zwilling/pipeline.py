"""koerper_zwilling/pipeline.py -- staged intake for the digital twin.

raw (observed) -> staging (schema + consistency checks = reflection) -> promotion (versioned model) -> rollback.
Static inventory changes need TWO consecutive agreeing observations (debounce) before promotion; the first
model ever is promoted after its checks pass. Nothing reaches twz_model without a passed stage row.
All tables live in unified.db (override with ZWILLING_DB for tests).
"""
import hashlib
import json
import os
import re
import sqlite3
import time

DB = os.environ.get("ZWILLING_DB") or os.environ.get("MGD_UNIFIED_DB") or os.path.expanduser("~/.local/share/agentzero/unified.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS twz_raw(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, kind TEXT NOT NULL,
  sha TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS twz_stage(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, raw_id INTEGER NOT NULL,
  sha TEXT NOT NULL, status TEXT NOT NULL, checks TEXT NOT NULL, reason TEXT, confirm_n INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS twz_model(id INTEGER PRIMARY KEY AUTOINCREMENT, version INTEGER NOT NULL, ts REAL NOT NULL,
  status TEXT NOT NULL, fingerprint TEXT NOT NULL, parent_version INTEGER, stage_id INTEGER, note TEXT,
  model_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS twz_event(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, kind TEXT NOT NULL,
  subsystem TEXT, detail TEXT, model_version INTEGER);
CREATE TABLE IF NOT EXISTS twz_sim(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, model_version INTEGER,
  params TEXT NOT NULL, fit TEXT);
CREATE TABLE IF NOT EXISTS twz_fidelity(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, model_version INTEGER,
  subsystem TEXT NOT NULL, metric TEXT NOT NULL, n INTEGER, twin_mae REAL, baseline_mae REAL, unit TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS twz_state(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, model_version INTEGER,
  state TEXT NOT NULL);
"""


def conn(path=None):
    c = sqlite3.connect(path or DB, timeout=60)
    c.execute("PRAGMA busy_timeout=60000")
    c.executescript(SCHEMA)
    return c


def canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha(o):
    return hashlib.sha256(canon(o).encode()).hexdigest()


# volatile/soft parts of the inventory that never count as a hardware change
SOFT = ("services_system_running",)


def hard(inv):
    return {k: v for k, v in inv.items() if k not in SOFT}


def fingerprint(inv):
    return sha(hard(inv))


def diff(a, b, path=""):
    """Flat list of (path, old, new) differences between two JSON-like trees (lists compared as sets of canon when dicts)."""
    out = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            out += diff(a.get(k, "<absent>"), b.get(k, "<absent>"), path + "/" + str(k))
    elif isinstance(a, list) and isinstance(b, list):
        sa, sb = {canon(x): x for x in a}, {canon(x): x for x in b}
        for k in sorted(set(sa) - set(sb)):
            out.append((path, sa[k], "<removed>"))
        for k in sorted(set(sb) - set(sa)):
            out.append((path, "<added>", sb[k]))
    elif a != b:
        out.append((path, a, b))
    return out


# ------------------------------------------------------------------ reflection
def _kib(s):
    m = re.match(r"(\d+)\s*([KMG]?)", s or "")
    return int(m.group(1)) * {"": 1, "K": 1, "M": 1024, "G": 1024 * 1024}[m.group(2)] if m else None


def _count(rng):
    n = 0
    for part in (rng or "").split(","):
        if "-" in part:
            a, b = part.split("-")
            n += int(b) - int(a) + 1
        elif part.strip().isdigit():
            n += 1
    return n


def reflect(inv, prev=None):
    """Consistency checks on a static inventory. -> list of (name, ok, detail). Any ok=False rejects the stage."""
    res = []

    def chk(name, ok, detail=""):
        res.append((name, bool(ok), detail))
    idn, cpu = inv.get("identity") or {}, inv.get("cpu") or {}
    chk("schema_identity", bool(idn.get("device_class")) and bool(idn.get("kernel")), "device_class/kernel present")
    chk("schema_cpu", (cpu.get("logical") or 0) > 0 and bool(cpu.get("model")), "logical>0 and model name")
    chk("cpu_count_consistent", len(cpu.get("cpus") or []) == cpu.get("logical"),
        "sysfs cpus=%s cpuinfo=%s" % (len(cpu.get("cpus") or []), cpu.get("logical")))
    hy = cpu.get("hybrid") or {}
    if hy:
        chk("hybrid_ranges_cover_cpus", sum(_count(v) for v in hy.values()) == cpu.get("logical"),
            "hybrid=%s" % hy)
    c = cpu.get("caches") or {}
    l1, l2, l3 = _kib((c.get("L1d") or {}).get("size")), _kib((c.get("L2") or {}).get("size")), _kib((c.get("L3") or {}).get("size"))
    if l1 and l2:
        chk("cache_order", l1 < l2 and (l3 is None or l2 < l3 * 4), "L1d=%s L2=%s L3=%s KiB" % (l1, l2, l3))
    for d in (inv.get("storage") or {}).get("disks", []):
        s = sum(p.get("sectors") or 0 for p in d.get("partitions", []))
        chk("disk_partitions_fit:" + d["name"], s <= (d.get("sectors") or 0), "sum(parts)=%s disk=%s sectors" % (s, d.get("sectors")))
    sup = (inv.get("power") or {}).get("supplies", [])
    if idn.get("device_class") == "laptop":
        chk("laptop_has_battery", any(x.get("type") == "Battery" for x in sup), "class vs power_supply cross-check")
    if prev:
        # a device swap (identity or cpu model changes) is never an update of the same body
        swapped = (prev.get("identity", {}).get("product_name") != idn.get("product_name")
                   or prev.get("cpu", {}).get("model") != cpu.get("model"))
        chk("same_body_lineage", not swapped, "product/cpu model unchanged" if not swapped else "NEW BODY (device swap)")
    return res


def reflect_dynamic(sample, cpu_fmax_khz=None):
    """Per-channel plausibility of a fast sample. -> (clean_sample, rejected_channels)."""
    bad = {}
    t = {}
    for k, v in (sample.get("temps") or {}).items():
        if v is None or not (-20.0 <= v <= 130.0):
            bad[k] = "temp out of range %s" % v
        else:
            t[k] = v
    m = dict(sample.get("mem") or {})
    if m.get("MemAvailable") is not None and m.get("MemTotal") and m["MemAvailable"] > m["MemTotal"]:
        bad["mem"] = "available>total"
        m = {}
    cpu = dict(sample.get("cpu") or {})
    if cpu_fmax_khz and cpu.get("freq_khz"):
        ok = [f for f in cpu["freq_khz"] if f <= cpu_fmax_khz * 1.05]
        if len(ok) != len(cpu["freq_khz"]):
            bad["cpu_freq"] = "above fmax"
        cpu["freq_khz"] = ok
    s = dict(sample)
    s.update(temps=t, mem=m, cpu=cpu)
    return s, bad


# ------------------------------------------------------------------ pipeline steps
def observe(c, inv, kind="static", force=False):
    """Store a raw observation (sparse: only if it differs from the last of that kind). -> raw_id"""
    h = sha(inv)
    r = c.execute("SELECT id,sha FROM twz_raw WHERE kind=? ORDER BY id DESC LIMIT 1", (kind,)).fetchone()
    if r and r[1] == h and not force:
        return r[0]
    cur = c.execute("INSERT INTO twz_raw(ts,kind,sha,payload) VALUES(?,?,?,?)", (time.time(), kind, h, canon(inv)))
    c.commit()
    return cur.lastrowid


def active_model(c):
    r = c.execute("SELECT version,fingerprint,model_json,id FROM twz_model WHERE status='active' ORDER BY version DESC LIMIT 1").fetchone()
    return None if not r else {"version": r[0], "fingerprint": r[1], "model": json.loads(r[2]), "row": r[3]}


def stage(c, raw_id, inv):
    """Run reflection and write a stage row. Debounce: a differing fingerprint is 'pending_confirm' until seen twice."""
    am = active_model(c)
    prev_inv = am["model"]["inventory"] if am else None
    checks = reflect(inv, prev_inv)
    failed = [n for n, ok, _ in checks if not ok]
    fp = fingerprint(inv)
    status, reason, confirm = "passed", None, 0
    if failed:
        status, reason = "rejected", "failed checks: " + ",".join(failed)
    elif am and am["fingerprint"] == fp:
        status, reason = "unchanged", "fingerprint equals active model"
    elif am:
        last = c.execute("SELECT sha,status,confirm_n FROM twz_stage WHERE status='pending_confirm' AND ts>? ORDER BY id DESC LIMIT 1",
                         (time.time() - 1800,)).fetchone()
        if last and last[0] == fp:
            status, confirm = "passed", last[2] + 1
        else:
            status, reason, confirm = "pending_confirm", "change needs a second agreeing observation", 1
    cur = c.execute("INSERT INTO twz_stage(ts,raw_id,sha,status,checks,reason,confirm_n) VALUES(?,?,?,?,?,?,?)",
                    (time.time(), raw_id, fp, status, canon(checks), reason, confirm))
    c.commit()
    return {"stage_id": cur.lastrowid, "status": status, "checks": checks, "reason": reason}


def promote(c, stage_id, inv, derived, note=""):
    """Promote a passed stage row to a new active model version. Refuses anything not 'passed'."""
    st = c.execute("SELECT status,sha FROM twz_stage WHERE id=?", (stage_id,)).fetchone()
    if not st or st[0] != "passed":
        raise ValueError("promotion refused: stage %s status=%s" % (stage_id, st and st[0]))
    am = active_model(c)
    ver = (c.execute("SELECT MAX(version) FROM twz_model").fetchone()[0] or 0) + 1
    if am:
        c.execute("UPDATE twz_model SET status='superseded' WHERE id=?", (am["row"],))
    c.execute("INSERT INTO twz_model(version,ts,status,fingerprint,parent_version,stage_id,note,model_json) VALUES(?,?,?,?,?,?,?,?)",
              (ver, time.time(), "active", st[1], am and am["version"], stage_id, note,
               canon({"inventory": inv, "derived": derived})))
    changes = diff(am["model"]["inventory"], inv) if am else []
    c.execute("INSERT INTO twz_event(ts,kind,subsystem,detail,model_version) VALUES(?,?,?,?,?)",
              (time.time(), "promote" if am else "first_model", "inventory",
               canon([[p, o, n] for p, o, n in changes][:40]), ver))
    c.commit()
    return ver


def rollback(c, reason="manual"):
    """Deactivate the active version and re-activate its parent. -> restored version or None."""
    am = active_model(c)
    if not am:
        return None
    parent = c.execute("SELECT parent_version FROM twz_model WHERE id=?", (am["row"],)).fetchone()[0]
    c.execute("UPDATE twz_model SET status='rolled_back' WHERE id=?", (am["row"],))
    if parent is not None:
        c.execute("UPDATE twz_model SET status='active' WHERE version=? AND status='superseded'", (parent,))
    c.execute("INSERT INTO twz_event(ts,kind,subsystem,detail,model_version) VALUES(?,?,?,?,?)",
              (time.time(), "rollback", "inventory", reason, parent))
    c.commit()
    return parent


def event(c, kind, subsystem, detail, version=None):
    c.execute("INSERT INTO twz_event(ts,kind,subsystem,detail,model_version) VALUES(?,?,?,?,?)",
              (time.time(), kind, subsystem, canon(detail) if not isinstance(detail, str) else detail, version))
    c.commit()
