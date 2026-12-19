#!/usr/bin/env python3
"""Acceptance checks for the direction ChatGPT -> Machine God / FranKenstein: READ-ONLY knowledge tools only. Written BEFORE host/chatgpt/mgd_readonly_recall.py.
Covers: the read-only recall over a unified.db snapshot (durable_memory), the tool profile host/chatgpt/readonly-tools.json against the real connector's tool list,
and the connector patch proposal (dry-run on a COPY; the live connector is never touched). No network, no live DB (a temporary one is built here).
Spec: docs/umzug/chatgpt-bruecke.md. Standalone: JSON {check: [PASS|FAIL, detail]} and CHATGPT_READONLY_OK."""
import json, os, re, shutil, sqlite3, subprocess, sys, tempfile, traceback
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "host", "chatgpt"))
import mgd_readonly_recall as RR

CONNECTOR = os.path.expanduser("~/frank-brain-chatgpt/connector.py")
PROFILE = os.path.join(ROOT, "host", "chatgpt", "readonly-tools.json")
PATCH = os.path.join(ROOT, "docs", "umzug", "chatgpt-connector-readonly.patch")
KEEP = []
SECRET = "sk-" + "Qq1Ww2Ee3Rr4Tt5Yy6Uu7Ii8"


def mkdb():
    d = tempfile.mkdtemp(prefix="cgr-")
    KEEP.append(d)
    p = os.path.join(d, "u.db")
    c = sqlite3.connect(p)
    c.execute("create table durable_memory(memory_id TEXT PRIMARY KEY,kind TEXT NOT NULL,subject TEXT NOT NULL,value TEXT NOT NULL,source_turn_id TEXT,user_id TEXT,ts REAL NOT NULL,provenance TEXT NOT NULL)")
    rows = [
        ("m1", "decision", "Sauna Preis", "Saunieren kostet 5 Euro fuer Gaeste, Sauna ganzer Tag 29 Euro", 100.0),
        ("m2", "fact", "Werkstatt", "Die Werkstatt hat ein Sektionaltor mit Sommer- und Wintermodus", 200.0),
        ("m3", "fact", "Notiz", "Preis fuer Sauna steht auch in der Hausordnung, Kontakt max@example.org", 300.0),
        ("m4", "vault_entry", "Sauna Zugang", "Sauna Code geheim", 400.0),
        ("m5", "fact", "Telegram", "Sauna Telegram-Token: " + SECRET, 500.0),
        ("m6", "fact", "Bankkonto Sauna", "IBAN AT611904300234573201 Sauna", 600.0),
        ("m7", "fact", "Sauna Mail", "From: a@b.at\nTo: c@d.at\nSubject: Sauna\nbody", 700.0),
        ("m8", "fact", "Retina Sauna", "[retina:screen] Sauna Fenster", 800.0),
        ("m9", "fact", "Lang", "Sauna " + "x" * 3000, 900.0),
        ("m10", "fact", "Passwort Sauna", "geheim123", 950.0),
    ]
    for r in rows:
        c.execute("insert into durable_memory values(?,?,?,?,NULL,'u',?, 'test')", (r[0], r[1], r[2], r[3], r[4]))
    c.commit()
    c.close()
    return p


def test_recall_finds_ranks_and_caps():
    db = mkdb()
    out = RR.recall(db, "Sauna Preis", k=3)
    ids = [h["id"] for h in out["hits"]]
    assert ids[0] == "m1" and "m3" in ids and len(ids) <= 3, ids
    assert all(set(h) >= {"id", "kind", "subject", "snippet", "ts"} and len(h["snippet"]) <= 400 for h in out["hits"])
    assert len(RR.recall(db, "Sauna", k=99)["hits"]) <= 12
    assert RR.recall(db, "", k=3)["hits"] == [] and RR.recall(db, "ab", k=3)["hits"] == [], "too short a query finds nothing"
    assert RR.recall(db, "gibtesnicht", k=3)["hits"] == []


def test_private_rows_and_secret_shapes_never_come_out():
    db = mkdb()
    blob = json.dumps(RR.recall(db, "Sauna", k=12)) + json.dumps([RR.recall_item(db, "m%d" % i) for i in range(1, 11)])
    for forbidden in (SECRET, "Sauna Code geheim", "AT611904300234573201", "max@example.org", "geheim123", "[retina:screen]", "Subject: Sauna"):
        assert forbidden not in blob, forbidden
    ids = [h["id"] for h in RR.recall(db, "Sauna", k=12)["hits"]]
    assert not ({"m4", "m5", "m6", "m7", "m8", "m10"} & set(ids)), ids
    assert RR.recall_item(db, "m4").get("error") == "not_found" and RR.recall_item(db, "m10").get("error") == "not_found"
    assert "[redacted-email]" in RR.recall_item(db, "m3")["text"]


def test_recall_item_opens_one_row_capped():
    db = mkdb()
    it = RR.recall_item(db, "m9")
    assert it["id"] == "m9" and len(it["text"]) <= 3000
    assert RR.recall_item(db, "nope").get("error") == "not_found" and RR.recall_item(db, "m1; drop table durable_memory").get("error") == "not_found"


def test_connection_is_read_only_and_file_stays_identical():
    db = mkdb()
    before = open(db, "rb").read()
    RR.recall(db, "Sauna", k=5)
    RR.recall_item(db, "m1")
    assert open(db, "rb").read() == before, "reading must not touch the file"
    c = RR.open_ro(db)
    try:
        c.execute("insert into durable_memory values('x','k','s','v',NULL,'u',1,'p')")
        assert False, "the connection must be read-only"
    except sqlite3.OperationalError:
        pass
    finally:
        c.close()
    assert RR.recall(os.path.join(os.path.dirname(db), "missing.db"), "Sauna")["hits"] == [], "a missing DB must not be created by a read"
    assert not os.path.exists(os.path.join(os.path.dirname(db), "missing.db"))


def test_tool_profile_is_read_only_and_covers_every_connector_tool():
    prof = json.load(open(PROFILE))
    allowed, denied = set(prof["allowed"]), set(prof["denied"])
    assert not (allowed & denied) and prof["mode"] == "read-only"
    assert allowed <= {"recall", "recall_item", "brain_state", "epq", "self_architecture", "organs", "frank_fast"}, allowed
    for must in ("merken", "programmierauftrag_vorbereiten", "programmierauftrag_bestaetigen", "frank_turn", "okulus", "verbindung_testen", "auftrag_status"):
        assert must in denied, must
    src = open(CONNECTOR).read()
    registered = set(re.findall(r"@mcp\.tool\([^)]*\)\s*\n\s*async def (\w+)", src))
    assert registered >= {"recall", "merken", "frank_turn"} and registered, registered
    assert registered <= allowed | denied, "unclassified connector tools: %s" % sorted(registered - allowed - denied)
    assert not (set(prof.get("write_or_send_words", [])) & allowed)


def test_connector_patch_applies_to_a_copy_and_filters_tools():
    d = tempfile.mkdtemp(prefix="cgp-")
    KEEP.append(d)
    os.makedirs(os.path.join(d, "frank-brain-chatgpt"))
    cp = os.path.join(d, "frank-brain-chatgpt", "connector.py")
    shutil.copy(CONNECTOR, cp)
    deployed = subprocess.run(["patch", "-p1", "-R", "--dry-run", "-d", d, "-i", PATCH], capture_output=True, text=True).returncode == 0   # the patch is live since 10.12.
    if not deployed:
        r = subprocess.run(["patch", "-p1", "--dry-run", "-d", d, "-i", PATCH], capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
        r = subprocess.run(["patch", "-p1", "-d", d, "-i", PATCH], capture_output=True, text=True)
        assert r.returncode == 0
    new = open(cp).read()
    assert "FBC_TOOLSET" in new and "readonly" in new
    compile(new, cp, "exec")
    # the filter itself, exercised on a stand-in of the decorator
    ns = {}
    m = re.search(r"(READONLY_TOOLS = \{[^}]*\})", new)
    assert m, "READONLY_TOOLS set missing"
    exec(m.group(1), ns)
    assert ns["READONLY_TOOLS"] == set(json.load(open(PROFILE))["allowed"]), "patch and profile must name the same tools"
    if not deployed:
        assert open(CONNECTOR).read() != new and "FBC_TOOLSET" not in open(CONNECTOR).read(), "the live connector stays untouched"


def test_no_key_like_strings_in_the_new_files():
    for p in (os.path.join(ROOT, "host", "chatgpt", "mgd_readonly_recall.py"), PROFILE, PATCH):
        assert not re.search(r"sk-[A-Za-z0-9_-]{16,}|Bearer [A-Za-z0-9]{20,}", open(p).read()), p


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-700:]]
    for d in KEEP:
        shutil.rmtree(d, ignore_errors=True)
    print(json.dumps(res, indent=1))
    if rc == 0:
        print("CHATGPT_READONLY_OK")
    return rc


if __name__ == "__main__":
    sys.exit(main())
