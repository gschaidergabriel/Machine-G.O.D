#!/usr/bin/env python3
"""mgd_improver: guest organ 'DB improver' (host organ frank3-improver: derive mem_doc from the source tables, canonical dedup, contentless FTS5 mem_fts, same-session edges,
drift marking, probe hit-rate, health; additive, never deletes, 50 MB/day write cap inside the tool). The tool itself is the staged ~/.claude/star/tools/frank3_improver.py
(0 tokens, no network, no model). This module makes it RUN in the VM: it seeds the lookup constants a schema-only guest DB lacks (mem_kind, mem_origin_class, mem_trust_tier,
mem_meta: structural constants, no personal rows), sets the organ mode (star_konfig frank3.improver.mode, host value: active) when the key is absent, then runs the tool.
  mgd_improver.py seed   [--db DB]        idempotent INSERT OR IGNORE of the lookup constants, prints SEEDED <n>
  mgd_improver.py run    [--db DB] [--tasks derive,fts,edges,drift,probe,health] [--batch 2000] [--dry]
  mgd_improver.py status [--db DB]        counts of mem_doc / mem_fts / f3_run rows and the mode, one JSON line
DB default: $MGD_UNIFIED_DB or ~/.local/share/agentzero/unified.db. Units: guest/mgd-improver.service + .timer (every ~22 min like the host)."""
import json, os, sqlite3, subprocess, sys, time

HOME = os.path.expanduser("~")
DB = os.environ.get("MGD_UNIFIED_DB") or os.path.join(HOME, ".local", "share", "agentzero", "unified.db")
TOOL = os.environ.get("MGD_IMPROVER_TOOL") or os.path.join(HOME, ".claude", "star", "tools", "frank3_improver.py")

LOOKUP = {
    "mem_kind": ("kind", "mem_class", "semantics", "epistemic", "verification", "basis"),
    "mem_origin_class": ("class", "trust_ceiling", "authority", "packet_code", "note"),
    "mem_trust_tier": ("tier", "rank", "note"),
    "mem_meta": ("key", "value"),
}
ROWS = {
    "mem_kind": [
        ("anomaly_finding", "curated", "append_log", "DERIVED", "unverified", "detector finding"),
        ("capability", "curated", "keyed_versioned", "DERIVED", "unverified", "derived from declared evidence"),
        ("causal_transition", "curated", "keyed_versioned", "DERIVED", "unverified", "transition with support statistics, later rows update the statistics"),
        ("crush_sitzung", "curated", "note", "UNKNOWN", "unverified", "session log note"),
        ("ereignis", "episodic_event", "episodic", "MEASURED", "n/a", "PostToolUse hook rows (provenance hook:PostToolUse:*): an observed tool call; the payload is an input, not a verified fact"),
        ("fehler", "curated", "note", "UNKNOWN", "unverified", "authored failure note"),
        ("forschung", "curated", "note", "UNKNOWN", "unverified", "authored research note"),
        ("gelungen", "curated", "note", "UNKNOWN", "unverified", "authored success note"),
        ("goal_organ_outcome", "curated", "append_log", "MEASURED", "verified", "organ outcome (ok/fail) of a finished goal turn"),
        ("grundfakt", "curated", "note", "UNKNOWN", "unverified", "authored base fact"),
        ("lehre", "curated", "note", "UNKNOWN", "unverified", "authored lesson"),
        ("normative_invariant", "curated", "keyed_versioned", "DERIVED", "unverified", "statement plus source"),
        ("person", "curated", "note", "UNKNOWN", "unverified", "authored person note"),
        ("persona", "curated", "note", "UNKNOWN", "unverified", "authored persona text"),
        ("projekt", "curated", "note", "UNKNOWN", "unverified", "authored project note; truth not verified"),
        ("zugang", "curated", "note", "UNKNOWN", "unverified", "access note; its text may contain credentials: never sent to an external service"),
    ],
    "mem_origin_class": [
        ("environment", "observed", "NONE", "e", "observed from the environment: tool/sensor results; the payload is an input, not a verified fact"),
        ("hypothesis", "stated", "NONE", "h", "unverified conjecture; never evidence, never above stated; promotion = new item with its own origin after a check"),
        ("interaction", "verified", "NONE", "i", "taken up from the exchange between user and system (durable_memory, topics, episodes); tiers verified|observed|derived|stated"),
        ("self", "derived", "NONE", "b", "the system's own operation, state, reflection, curation (Claude Code organ output included); never above derived without an external check"),
        ("wiki", "wiki_sourced", "NONE", "w", "external encyclopedic knowledge (wiki_* tables); sourced from a dated public dump, not verified by the system"),
    ],
    "mem_trust_tier": [
        ("wiki_sourced", 0, "sourced from a public dump, unverified"), ("stated", 1, "authored / user-stated / inferred; not evidence"),
        ("derived", 2, "derived by a mechanism from declared evidence"), ("observed", 3, "measured / observed (tool call, sensor)"),
        ("verified", 4, "an outcome the system checked"),
    ],
    "mem_meta": [("schema_version", "1"), ("fts_tokenizer", "unicode61 remove_diacritics 2")],
}


def _db(path):
    c = sqlite3.connect(path, timeout=8)
    c.execute("pragma busy_timeout=8000")
    return c


def seed(path=DB):
    """-> number of rows inserted (0 when the lookups are already there). Raises if a lookup table does not exist (not a unified.db)."""
    c = _db(path)
    n = 0
    try:
        for t, cols in LOOKUP.items():
            sql = "INSERT OR IGNORE INTO %s(%s) VALUES(%s)" % (t, ",".join('"%s"' % x for x in cols), ",".join("?" * len(cols)))
            for r in ROWS[t]:
                n += c.execute(sql, r).rowcount
        has = c.execute("SELECT 1 FROM star_konfig WHERE schluessel='frank3.improver.mode'").fetchone()
        if not has:
            c.execute("INSERT INTO star_konfig(schluessel,wert,typ,quelle,geaendert) VALUES('frank3.improver.mode','active','str','mgd_improver',?)", (time.time(),))
            n += 1
        c.commit()
    finally:
        c.close()
    return n


def status(path=DB):
    c = _db(path)
    try:
        q = lambda s: (c.execute(s).fetchone() or [None])[0]
        return {"mode": q("select wert from star_konfig where schluessel='frank3.improver.mode'"), "mem_doc": q("select count(*) from mem_doc"),
                "mem_fts": q("select count(*) from mem_fts_docsize"), "runs": q("select count(*) from f3_run where organ='improver'"), "mem_source": q("select count(*) from mem_source")}
    except sqlite3.Error as e:
        return {"error": str(e)[:80]}
    finally:
        c.close()


def run(path=DB, tasks="derive,fts,edges,drift,probe,health", batch=2000, dry=False, timeout=900):
    """-> (rc, stdout). seeds first; the tool prints one dict line."""
    seed(path)
    argv = [sys.executable, "-I", TOOL, "--db", path, "--tasks", tasks, "--batch", str(batch)] + (["--dry"] if dry else [])
    p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout + p.stderr).strip()


def main(a):
    if not a or a[0] not in ("seed", "run", "status"):
        print(__doc__)
        return 2
    arg = lambda n, d: a[a.index(n) + 1] if n in a else d
    path = arg("--db", DB)
    if a[0] == "seed":
        print("SEEDED %d" % seed(path))
        return 0
    if a[0] == "status":
        print(json.dumps(status(path)))
        return 0
    rc, out = run(path, arg("--tasks", "derive,fts,edges,drift,probe,health"), int(arg("--batch", 2000)), "--dry" in a)
    print(out)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
