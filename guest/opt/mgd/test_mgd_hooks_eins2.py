"""EINS2 acceptance: guest hooks hintergrund_vm / sinne_vm / abruf_vm / orchestrator notif + titan sources. Sandbox only (tmp HOME data, no host state written).
Run: python3 -m pytest -q guest/opt/mgd/test_mgd_hooks_eins2.py"""
import json, os, sqlite3, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
HOOKS = os.path.join(HERE, "hooks")


def run(script, stdin, env_extra, args=()):
    env = dict(os.environ, **env_extra)
    p = subprocess.run([sys.executable, os.path.join(HOOKS, script), *args], input=stdin, capture_output=True, text=True, timeout=10, env=env)
    return p.returncode, p.stdout, p.stderr


def ctx(out):
    return json.loads(out)["hookSpecificOutput"]["additionalContext"]


def mkdb(tmp_path):
    db = str(tmp_path / "u.db")
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE entityos_arbeitspaket(auftrag TEXT, erstellt REAL, geaendert REAL, stand TEXT)")
    c.execute("INSERT INTO entityos_arbeitspaket VALUES('Baue Test-Paket',?,?,'laeuft')", (time.time() - 600, time.time()))
    c.execute("INSERT INTO entityos_arbeitspaket VALUES('Uralt',?,?,'laeuft')", (time.time() - 90000, time.time() - 90000))
    c.execute("CREATE TABLE durable_memory(memory_id TEXT, kind TEXT, subject TEXT, value TEXT, source_turn_id TEXT, user_id TEXT, ts REAL, provenance TEXT)")
    c.execute("INSERT INTO durable_memory VALUES('1','fakt','Anhaengerverleih Preis','Tagespreis Anhaenger 25 Euro',NULL,NULL,1.0,'t')")
    c.commit()
    c.close()
    return db


def test_hintergrund_hook_shape_and_content(tmp_path):
    db = mkdb(tmp_path)
    ps = tmp_path / "ps.txt"
    ps.write_text("  PID ELAPSED COMMAND\n 11 7300 python3 /opt/mgd/mgd-gui.py\n 12 5 grep mgd-gui\n")
    rc, out, _ = run("hintergrund_vm.py", "{}", {"MGD_UNIFIED_DB": db, "MGD_PS_FILE": str(ps), "ORCH_HOME": str(tmp_path / "o")}, ["--hook"])
    assert rc == 0
    t = ctx(out)
    assert "Laeuft im Hintergrund:" in t and "JEDE Antwort" in t
    assert "Baue Test-Paket" in t and "Uralt" not in t and "1 alte Auftraege" in t
    assert "Oberflaeche/Chat (mgd-gui)" in t and "grep" not in t


def test_hintergrund_fail_silent_without_db(tmp_path):
    rc, out, _ = run("hintergrund_vm.py", "{}", {"MGD_UNIFIED_DB": str(tmp_path / "nix.db"), "MGD_PS_FILE": str(tmp_path / "nix"), "ORCH_HOME": str(tmp_path / "o")}, ["--hook"])
    assert rc == 0 and "nicht ermittelbar" in ctx(out)


def test_sinne_koerper_und_sicht(tmp_path):
    odb = str(tmp_path / "o.db")
    c = sqlite3.connect(odb)
    c.execute("CREATE TABLE okulus_zustand(k TEXT PRIMARY KEY, v TEXT)")
    c.execute("INSERT INTO okulus_zustand VALUES('line','Okulus 10:00: Person am Schreibtisch')")
    c.execute("INSERT INTO okulus_zustand VALUES('line_ts',?)", (str(time.time() - 60),))
    c.commit()
    c.close()
    rc, out, _ = run("sinne_vm.py", "{}", {"MGD_OKULUS_DB": odb})
    t = ctx(out)
    assert rc == 0 and "Koerper (Gast-VM, gemessen)" in t and "Person am Schreibtisch" in t and "nie Bild" in t
    c = sqlite3.connect(odb)
    c.execute("UPDATE okulus_zustand SET v=? WHERE k='line_ts'", (str(time.time() - 5000),))
    c.commit()
    c.close()
    t = ctx(run("sinne_vm.py", "{}", {"MGD_OKULUS_DB": odb})[1])
    assert "Person am Schreibtisch" not in t and "nichts behaupten" in t


def test_sinne_drei_stufen_kopf_und_aussen_getrennt(tmp_path):
    odb = tmp_path / "okulus.db"                                       # the old single db stays an archive: with stage dbs next to it the hook reads the stages
    for name, line, age in (("okulus-kopf.db", "Mein Kopf (PIXY im Wohnzimmer bei Andreas) 10:00: Andreas sitzt vor mir", 60), ("okulus-aussen-a.db", "Aussenaugen Einfahrt (feste Kameras) 10:00: Tor ruhig", 90),
                            ("okulus-aussen-b.db", "Aussenaugen Hof (feste Kameras) 09:00: alt", 5000)):
        c = sqlite3.connect(str(tmp_path / name))
        c.execute("CREATE TABLE okulus_zustand(k TEXT PRIMARY KEY, v TEXT)")
        c.execute("INSERT INTO okulus_zustand VALUES('line',?)", (line,))
        c.execute("INSERT INTO okulus_zustand VALUES('line_ts',?)", (str(time.time() - age),))
        c.commit()
        c.close()
    t = ctx(run("sinne_vm.py", "{}", {"MGD_OKULUS_DB": str(odb)})[1])
    assert "Mein Kopf (PIXY" in t and "Aussenaugen Einfahrt" in t and "Aussenaugen Hof" not in t and "nie Bild" in t, t


def test_abruf_treffer_skip_und_geheimnis(tmp_path):
    m = tmp_path / "p" / "memory"
    m.mkdir(parents=True)
    (m / "akku.md").write_text("---\nname: akku-regeln\ndescription: Hausakku Regeln Lade Entlade Meldung\n---\nPV Ueberschuss zuerst in den Akku.\n")
    for i in range(8):
        (m / ("x%d.md" % i)).write_text("---\nname: thema%d\ndescription: etwas anderes %d\n---\nfoo bar baz%d\n" % (i, i, i))
    env = {"MGD_MEMORY_GLOB": str(tmp_path / "p" / "memory" / "**" / "*.md"), "MGD_UNIFIED_DB": str(tmp_path / "no.db")}
    rc, out, _ = run("abruf_vm.py", json.dumps({"prompt": "Was gilt bei den Akku-Regeln?"}), env)
    assert rc == 0 and "akku-regeln" in ctx(out) and "akku.md" in ctx(out)
    for p in ("ok", "danke", "/help", "<system-reminder>x", "wetter morgen in rom"):
        rc, out, _ = run("abruf_vm.py", json.dumps({"prompt": p}), env)
        assert rc == 0 and out.strip() == ""


def test_abruf_db_fallback(tmp_path):
    db = mkdb(tmp_path)
    env = {"MGD_MEMORY_GLOB": str(tmp_path / "leer" / "*.md"), "MGD_UNIFIED_DB": db}
    rc, out, _ = run("abruf_vm.py", json.dumps({"prompt": "Welchen Preis hat der Anhaengerverleih pro Tag?"}), env)
    assert rc == 0 and "durable_memory" in ctx(out)


def test_titan_sources_valid_and_scripts_exist():
    d = json.load(open(os.path.join(HOOKS, "titan", "sources.json")))
    names = [s["name"] for s in d["sources"]]
    for n in ("sinne_hook", "abruf_hook", "notif", "hintergrund", "pool_regel"):
        assert n in names
    for s in d["sources"]:
        for tok in s["cmd"].split():
            if tok.startswith("/opt/mgd/hooks/"):
                assert os.path.exists(os.path.join(HOOKS, tok[len("/opt/mgd/hooks/"):])), tok
    assert "star/tools/hintergrund.py" not in json.dumps(d)


def test_notif_silent_on_normal_prompt(tmp_path):
    rc, out, _ = run("orchestrator/hooks/notif.py", json.dumps({"prompt": "hallo"}), {"MGD_HOOKS_DIR": HOOKS})
    assert rc == 0 and out.strip() == ""
