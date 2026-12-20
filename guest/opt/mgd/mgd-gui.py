#!/usr/bin/env python3
"""MGD GUI server (runs inside the EntityOS guest as user mg): xterm.js page, stdlib WebSocket pty bridge, health/selftest/config.
Env overrides (for local tests): MGD_GUI_PORT, MGD_GUI_BIND, MGD_HOME_DIR, MGD_OPT_DIR, MGD_TERM_MG_CMD, MGD_PROFILE_FILE."""
import sys, glob, shutil, sqlite3, tempfile, base64, fcntl, hashlib, json, os, re, select, shlex, signal, socket, struct, subprocess, termios, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, quote

PORT = int(os.environ.get("MGD_GUI_PORT", "8851"))
HOME = os.environ.get("MGD_HOME_DIR", "/home/mg")
OPT = os.environ.get("MGD_OPT_DIR", "/opt/mgd")
BASE = os.environ.get("ANTHROPIC_BASE_URL", "http://127.0.0.1:8799").rstrip("/")
CLAUDE = "/usr/local/bin/claude"
TERMS = {"mg": shlex.split(os.environ.get("MGD_TERM_MG_CMD", "/opt/machine-god/machine-god-core"))}   # no separate Claude terminal: the Omni Brain tab replaced it
STATIC = {"/static/xterm.js": ("vendor/xterm/xterm.js", "application/javascript"),
          "/static/xterm.css": ("vendor/xterm/css/xterm.css", "text/css"),
          "/static/addon-fit.js": ("vendor/xterm-addon-fit/xterm-addon-fit.js", "application/javascript")}
GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
LOCAL_MODEL_RE = re.compile(r"(?i)llama|ollama|whisper|vosk|gguf|vllm|llama-server")

def _read_harness_version():
    try:
        with open("/opt/machine-god/package.json") as f:
            return json.load(f).get("version", "unknown")
    except Exception:
        return "unknown"

HARNESS_VERSION = _read_harness_version()


def read_key():
    try:
        return open(os.path.join(HOME, ".secret", "omni.key")).read().strip()
    except OSError:
        return ""


def epq_status(probe=False):
    """EPQ (gefuehl layer: personality set-points + drift, topic feelings, functional emotions) as it runs in the guest; state lives on the persistent brain disk"""
    gd = os.path.join(HOME, ".claude", "hooks", "gefuehl", "claude_gefuehl.py")
    if not os.path.exists(gd):
        return {"ok": False, "error": "gefuehl layer not present in the guest"}
    env = child_env()

    def run(*a, inp=None, e=None):
        p = subprocess.run(["python3", "-I", gd] + list(a), capture_output=True, text=True, timeout=60, env=e or env, input=inp)
        return p.stdout.strip()
    try:
        ctx = ""
        if probe:   # the hook records a turn in the EPQ state: only on request, never from the UI poll
            tmp = tempfile.mkdtemp(prefix="epq-")   # throw-away state: the probe must not change the real personality, and a fresh state always answers
            try:
                hook = run("hook", inp=json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": "mgd-epq-probe", "prompt": "status"}), e=dict(env, GEFUEHL_STATE_DIR=tmp))
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            ctx = json.loads(hook)["hookSpecificOutput"]["additionalContext"] if hook else ""
        feel = run("gefuehle")
        sett = load_json(os.path.join(HOME, ".claude", "settings.json"))
        wired = sorted(ev for ev, gs in (sett.get("hooks") or {}).items() for g in gs for h in g.get("hooks", []) if "gefuehl" in h.get("command", ""))
        line = [l for l in feel.splitlines() if l.startswith("Gefuehl:")]
        return {"ok": bool(feel) and (bool(ctx) or not probe), "hook_output": ctx, "state_dir": env["GEFUEHL_STATE_DIR"], "on_brain_disk": "/.brain/" in env["GEFUEHL_STATE_DIR"], "hook_events": wired,
                "stimmung": line[0].split("(")[0].replace("Gefuehl:", "").strip() if line else "ausgeglichen", "charakter": run("charakter"), "gefuehle": feel}
    except (subprocess.TimeoutExpired, ValueError, KeyError, OSError) as e:
        return {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:200])}


def epq_selftest():
    gd = os.path.join(HOME, ".claude", "hooks", "gefuehl", "claude_gefuehl.py")
    try:
        p = subprocess.run(["python3", "-I", gd, "selftest"], capture_output=True, text=True, timeout=150, env=child_env())
        return {"ok": p.returncode == 0 and "SELFTEST OK" in p.stdout, "result": (p.stdout.strip().splitlines() or [""])[-1], "stderr": p.stderr[-300:]}
    except (subprocess.TimeoutExpired, OSError) as e:
        return {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:200])}


def schema_copy(src, dst):
    """empty copy (schema only, no rows) of a DB. Since the 11.12. cutover the guest DB is the real unified.db (~1 GB, 90k memories): a full backup per selftest filled the
    disk ("database or disk is full") and took minutes. FTS shadow tables are skipped (created by the virtual table itself)."""
    sc = sqlite3.connect("file:%s?mode=ro" % src, uri=True)
    try:
        rows = sc.execute("SELECT type, name, tbl_name, sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY CASE type WHEN 'table' THEN 0 WHEN 'index' THEN 1 WHEN 'view' THEN 2 ELSE 3 END, rowid").fetchall()
        sample = sc.execute("SELECT * FROM durable_memory ORDER BY ts DESC LIMIT 600").fetchall()   # the bus replay check publishes from the newest memories: a bounded sample, never the table
    finally:
        sc.close()
    virtual = [n for t, n, _, s in rows if t == "table" and s.upper().startswith("CREATE VIRTUAL")]
    shadow = {n for t, n, _, _ in rows if t == "table" and any(n.startswith(v + x) for v in virtual for x in ("_data", "_idx", "_content", "_docsize", "_config"))}
    dc = sqlite3.connect(dst)
    try:
        for t, n, tbl, sql in rows:
            if n.startswith("sqlite_") or n in shadow or tbl in shadow:
                continue
            try:
                dc.execute(sql)
            except sqlite3.Error:
                pass   # a view or trigger that needs something not copied: the checks only use the tables
        if sample:
            dc.executemany("INSERT OR IGNORE INTO durable_memory VALUES (%s)" % ",".join("?" * len(sample[0])), sample)
        dc.commit()
    finally:
        dc.close()


def gwt_selftest():
    """run the Global Workspace checks inside the guest on a throw-away DB: the OMEGA GWT port and its modules always, the older star bus
    (frank3_gwt: bounded queue, conservation law, failure drill, registry) only in a guest that carries the star tree the bus belongs to"""
    star = os.path.join(HOME, ".claude", "star")
    bus = os.path.exists(os.path.join(star, "frank3_gwt.py"))   # a guest built from a clean home has no star tree: its workspace is the port alone
    tmp = tempfile.mkdtemp(prefix="gwt-")
    try:
        src = os.path.join(HOME, ".local", "share", "agentzero", "unified.db")
        schema_copy(src, os.path.join(tmp, "t.db"))   # the checks write to the DB they get: a throw-away copy of the guest SCHEMA (no rows), never the live brain
        checks, ok = {}, True
        if bus:
            p = subprocess.run(["python3", os.path.join(star, "test_frank3_gwt.py"), "--db", os.path.join(tmp, "t.db")], capture_output=True, text=True, timeout=150,
                               cwd=star, env=dict(child_env(), FRANK3_DB=os.path.join(tmp, "t.db")))
            if "{" not in p.stdout:
                return {"ok": False, "error": "rc=%s stderr=%s" % (p.returncode, p.stderr[-400:])}
            res = json.loads(p.stdout[p.stdout.index("{"):])
            checks, ok = {k: v[0] for k, v in res.items()}, p.returncode == 0
        q = subprocess.run(["python3", os.path.join(OPT, "test_mgd_gwt.py"), "--db", os.path.join(tmp, "t.db")], capture_output=True, text=True,
                           timeout=120, cwd=OPT, env=child_env())   # the OMEGA GWT port (competition, attribution, credit, gap prior, lane registry)
        if "{" not in q.stdout:
            return {"ok": False, "error": "mgd_gwt rc=%s stderr=%s" % (q.returncode, q.stderr[-400:])}
        checks.update({"mgd_gwt." + k: v[0] for k, v in json.loads(q.stdout[q.stdout.index("{"):]).items()})
        rcs = [q.returncode]
        for name in ("mgd_gwt_hook", "mgd_rl2", "mgd_gwt_router", "mgd_gwt_immune", "mgd_vorstufe", "mgd_okulus", "mgd_roles", "mgd_collectors", "mgd_kanaele", "mgd_inhalt", "mgd_omni_wahl", "mgd_vorraum", "mgd_rueckgriff", "mgd_verlauf", "mgd_sprachvorstufe", "mgd_vorfilter", "mgd_chatgpt", "mgd_cdaemon", "mgd_dream", "mgd_eea_math", "mgd_eea_gate", "mgd_eea_store", "mgd_eea_bench", "mgd_eea_info", "mgd_eea_hyper", "mgd_eea_spsa", "mgd_eea_grid", "mgd_eea", "mgd_amygdala", "mgd_acc"):
            h = subprocess.run(["python3", os.path.join(OPT, "test_%s.py" % name)], capture_output=True, text=True, timeout=60, cwd=OPT, env=child_env())
            if "{" not in h.stdout:
                return {"ok": False, "error": "%s rc=%s stderr=%s" % (name, h.returncode, h.stderr[-400:])}
            checks.update({name + "." + k: v[0] for k, v in json.loads(h.stdout[h.stdout.index("{"):]).items()})
            rcs.append(h.returncode)
        return {"ok": ok and not any(rcs), "bus": "present" if bus else "absent", "checks": checks}
    except (subprocess.TimeoutExpired, ValueError, OSError, sqlite3.Error) as e:
        return {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:200])}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


_gwt = None


def gwt_store():
    """the one GWT store of this server: boosts, broadcast window and aggregates live in the guest's own unified.db (shadow mode by default)"""
    global _gwt
    if _gwt is None:
        if OPT not in sys.path:
            sys.path.insert(0, OPT)
        import mgd_gwt
        _gwt = mgd_gwt.Store(os.environ.get("MGD_GWT_DB") or os.path.join(HOME, ".local", "share", "agentzero", "unified.db"))
    return _gwt


def gwt_status():
    try:
        sett = load_json(os.path.join(HOME, ".claude", "settings.json"))
        wired = sorted(ev for ev, gs in (sett.get("hooks") or {}).items() for g in gs for h in g.get("hooks", []) if "mgd_gwt_hook" in h.get("command", ""))
        st = gwt_store()
        rt = gwt_router(st)
        duo = getattr(st, "_fasgwt", None)
        return dict(st.status(), ok=True, hook_events=wired, router=rt.status(), fasgwt=(dict(duo.status(), tick=bool(duo.tick())) if duo else None))
    except (ImportError, OSError, sqlite3.Error) as e:
        return {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:200])}


def gwt_router(s):
    """the signal router of a store (who gets what, how, when, why): one per store"""
    if getattr(s, "_router", None) is None:
        import mgd_gwt_router
        s._router = mgd_gwt_router.Router(s)
        if os.environ.get("MGD_FASGWT_MODE", "shadow").strip().lower() != "off":      # FAS-GWT as the SECOND (shadow) workspace: both get the same signals and cycles, comparison in mg72_gwt_vergleich
            try:
                import mgd_fasgwt, mgd_fasgwt_adapter
                s._fasgwt = mgd_fasgwt_adapter.Duo(s._router, mgd_fasgwt.FasGwt(), s.path).install()
            except Exception:                                                           # noqa: BLE001 -- never break the old GWT
                s._fasgwt = None
        try:                                            # thalamus gate in front of the router (mgd_thalamus_gate): shadow by default, ~/.machine-god/thalamus/AKTIV = drops, AUS = pass-through
            import mgd_thalamus_gate
            s._router = mgd_thalamus_gate.Gate(s._router, flags_dir=os.path.join(HOME, ".machine-god", "thalamus"), epq_sink=epq_event_sink)
        except Exception:                               # noqa: BLE001  fail open: the plain router
            pass
    return s._router


_immune = None


def gwt_immune():
    """the GWT's own immune system: own db on the brain disk, shadow unless ~/.machine-god/gwt-immune/ARMED exists; runs inside this process so it shares the router lock"""
    global _immune
    if _immune is None:
        import mgd_gwt_immune
        base = os.environ.get("MGD_GWT_IMMUNE_DIR") or os.path.join(HOME, ".local", "share", "gwt-immune")
        key = os.path.join(HOME, ".secret", "omni.key")
        _immune = mgd_gwt_immune.Immune(gwt_store(), gwt_router(gwt_store()), os.path.join(base, "immune.db"), flags_dir=os.path.join(HOME, ".machine-god", "gwt-immune"),
                                        persona_path=os.path.join(OPT, "gwt_immune_persona.txt"), code_dir=OPT, picker=mgd_gwt_immune.omni_picker(BASE, skip=lambda: gwt_roles().banned_models()),
                                        llm=mgd_gwt_immune.omni_llm(BASE, key) if os.path.isfile(key) else None,
                                        chatgpt=mgd_gwt_immune.omni_models(BASE, key) if os.path.isfile(key) else None)
    return _immune


def gwt_immune_loop():
    """tick every 60 s; the daily improver gates itself (24 h, enough outcomes, a model) so asking each minute is cheap"""
    while True:
        try:
            im = gwt_immune()
            im.tick()
            if OMNI["ok"]:
                im.daily()
        except Exception:
            pass
        time.sleep(60)


def gwt_immune_view(path, q=None, post=False):
    try:
        im = gwt_immune()
        if post and path.endswith("/arm"):              # the user's switch for knob changes (shadow <-> armed); ARMED_CODE (code edits) is never set from here
            flag = os.path.join(im.flags_dir, "ARMED")
            cool = os.path.join(im.flags_dir, "COOLDOWN_S")
            if (q or {}).get("on", ["0"])[0] == "1":
                os.makedirs(im.flags_dir, exist_ok=True)
                open(flag, "w").close()
                if (q or {}).get("cooldown"):           # optional: seconds between two steps of one knob (default 3600); removed again on disarm
                    open(cool, "w").write(str(float(q["cooldown"][0])))
            else:
                for f in (flag, cool):
                    if os.path.exists(f):
                        os.remove(f)
            return 200, {"armed": im.armed, "cooldown_s": im._cooldown_s()}
        if post:
            return 200, im.tick() if path.endswith("/tick") else im.daily(force=bool(q and q.get("force")))
        return 200, dict(im.status(), actions_recent=im.history("actions", 10), builds_recent=[{k: v for k, v in b.items() if k != "proposal"} for b in im.history("builds", 5)],
                         models_recent=im.history("models", 5), lessons_recent=im.lessons(5))
    except (ImportError, OSError, sqlite3.Error) as e:
        return 500, {"error": "%s: %s" % (type(e).__name__, str(e)[:200])}


_okulus = _vorstufe = None


_retina = None
_eyes = False


def retina():
    """the one shared Retina instance for this server (mgd_retina.Retina). Used by gwt_eyes() and the Retina API routes."""
    global _retina
    if _retina is None:
        try:
            import mgd_retina
            _retina = mgd_retina.Retina(os.path.join(HOME, ".machine-god", "retina"))
        except Exception:                               # noqa: BLE001
            _retina = None
    return _retina


def gwt_eyes():
    """the guest's OWN Retina as read() -> {'text','hash'} or None (text only); None when the module is missing. One instance for Okulus and the collectors."""
    global _eyes
    if _eyes is False:
        try:
            import mgd_okulus
            r = retina()
            _eyes = mgd_okulus.own_retina(r) if r else None
        except Exception:                               # noqa: BLE001
            _eyes = None
    return _eyes


_collected = {}


def gwt_collectors_tick():
    """EPQ mood and Retina percept -> the router (mgd_collectors); the router drops unchanged values; cheap reads only (no EPQ probe)"""
    import mgd_collectors
    eyes = gwt_eyes()
    res = mgd_collectors.collect(gwt_router(gwt_store()), epq=lambda: epq_status(False), retina=eyes or (lambda: None))
    _collected.update(res, ts=time.time())
    return dict(_collected)


def gwt_collectors_loop():
    time.sleep(90)                                      # boot first: the EPQ read spawns the gefuehl layer
    while True:
        try:
            gwt_collectors_tick()
        except Exception:                               # noqa: BLE001
            pass
        time.sleep(60)

_kanaele = None


def gwt_kanaele():
    """mail / WhatsApp / phone as STATE (mgd_kanaele): classes the host feed pushed into the guest's Retina (Z|kanal-*) -> router kinds kanal.zustand / kanal.ausfall; an outage also becomes an immune alert. Never content, never sends."""
    global _kanaele
    if _kanaele is None:
        import mgd_kanaele
        r = retina()
        try:
            hook = mgd_kanaele.alarm_immune(gwt_immune())
        except Exception:                               # noqa: BLE001
            hook = None
        _kanaele = mgd_kanaele.Produzent(gwt_router(gwt_store()), (lambda: r.recent(3600, 400)) if r else (lambda: []), on_ausfall=hook, entprell_s=float(os.environ.get("MGD_KANAELE_ENTPRELL_S", "60")))
    return _kanaele


def gwt_kanaele_loop():
    """every 30 s after a boot wait; ~/.machine-god/kanaele/AUS or MGD_KANAELE=0 turns it off"""
    time.sleep(100)
    while True:
        try:
            if not os.path.exists(os.path.join(HOME, ".machine-god", "kanaele", "AUS")):
                gwt_kanaele().tick()
        except Exception:                               # noqa: BLE001
            pass
        time.sleep(30)

_inhalt = None


def gwt_inhalt():
    """Okulus' CONTENT track (mgd_inhalt): excerpt lines N|... of the host device host-inhalt -> habituation -> ONE model judgment per new message (omnipool only, hourly budgets) -> router kind okulus.inhalt (the verdict, never the raw text).
    Own db file gwt-immune/okulus-inhalt.db (hash + verdict only). Switches in ~/.machine-god/okulus/: INHALT_AUS, INHALT_MAIL_AUS, INHALT_WA_AUS, INHALT_PHONE_AUS. Never sends, never answers."""
    global _inhalt
    if _inhalt is None:
        import mgd_inhalt, mgd_gwt_immune as I
        r = retina()
        key = os.path.join(HOME, ".secret", "omni.key")
        _inhalt = mgd_inhalt.Inhalt(gwt_router(gwt_store()), os.path.join(HOME, ".local", "share", "gwt-immune", "okulus-inhalt.db"), (lambda: r.recent(3600, 400)) if r else (lambda: []),
                                    flags_dir=os.path.join(HOME, ".machine-god", "okulus"), picker=I.omni_picker(BASE, klasse="json", skip=lambda: gwt_roles().banned_models()),
                                    llm=I.omni_llm(BASE, key) if os.path.isfile(key) else None)
    return _inhalt


def gwt_inhalt_loop():
    """every 30 s after a boot wait; the Okulus switch AUS or MGD_INHALT=0 turns it off too"""
    time.sleep(110)
    while True:
        try:
            if OMNI["ok"] and not os.path.exists(os.path.join(HOME, ".machine-god", "okulus", "AUS")):
                gwt_inhalt().tick()
        except Exception:                               # noqa: BLE001
            pass
        time.sleep(30)

_amygdala = None
_EPQ_FIRE = """import sys, time
sys.path.insert(0, sys.argv[1])
import claude_gefuehl as C
with C.transaction(C.default_state_dir(), time.time(), "amygdala") as ctx:
    ctx.fire_epq(sys.argv[2], None, sys.argv[3])
"""


def epq_event_sink(event, sentiment):
    """the amygdala's E-PQ event (hostile_input, warmth_detected ...) into the guest's feeling layer, in the background (20 s cap); ~/.machine-god/amygdala/EPQ_AUS turns it off. The state dir is the guest's own (brain disk)."""
    gd = os.path.join(HOME, ".claude", "hooks", "gefuehl")
    if os.path.exists(os.path.join(HOME, ".machine-god", "amygdala", "EPQ_AUS")) or not os.path.exists(os.path.join(gd, "claude_gefuehl.py")):
        return

    def fire():
        try:
            subprocess.run(["python3", "-I", "-c", _EPQ_FIRE, gd, str(event)[:40], str(sentiment)[:12]], capture_output=True, timeout=20, env=child_env())
        except (subprocess.TimeoutExpired, OSError):
            pass
    threading.Thread(target=fire, daemon=True).start()


def gwt_amygdala():
    """the fast appraisal organ (mgd_amygdala, docs/AMYGDALA.md): reads what the router carries, appraises the user's message before the model answers, posts only the condensed result (kinds amygdala.alarm / amygdala.prio).
    Own db file gwt-immune/amygdala.db (fingerprints and numbers only). Switches in ~/.machine-god/amygdala: AUS, SCHATTEN, EPQ_AUS; MGD_AMYGDALA=0 turns the loop off."""
    global _amygdala
    if _amygdala is None:
        import mgd_amygdala
        _amygdala = mgd_amygdala.Amygdala(gwt_router(gwt_store()), os.path.join(HOME, ".local", "share", "gwt-immune", "amygdala.db"),
                                          flags_dir=os.path.join(HOME, ".machine-god", "amygdala"), epq_sink=epq_event_sink)
    return _amygdala


def gwt_amygdala_turn(prompt, dry=False):
    """before the competition of a turn: the amygdala reads the signals that arrived and appraises the message; never raises, never blocks the turn"""
    if dry:
        return None
    try:
        am = gwt_amygdala()
        try:
            gwt_router(gwt_store()).touch_user()       # chat attention for the thalamus gate (no-op on a plain router)
        except Exception:                               # noqa: BLE001
            pass
        am.tick()
        return am.appraise_prompt(str(prompt or ""))
    except Exception:                                   # noqa: BLE001
        return None


_acc = None


def acc_inputs():
    """what the anterior cingulate compares: the E-PQ state file, the immune status, the consciousness daemon, the amygdala's recent alerts (mgd_acc.collect: a source that cannot be read leaves its channels unsensed)"""
    import mgd_acc
    epq = load_json(os.path.join(HOME, ".brain", "gefuehl", "epq.json"))
    try:
        recent = gwt_amygdala().recent(time.time(), 300.0)
    except Exception:                                   # noqa: BLE001
        recent = None
    try:
        im = immune_status()
    except Exception:                                   # noqa: BLE001
        im = None
    try:
        cd = gwt_cdaemon().status()
    except Exception:                                   # noqa: BLE001
        cd = None
    return mgd_acc.collect(epq, recent, im, cd)


def gwt_acc():
    """the anterior cingulate (mgd_acc): conflicts between belief and observation -> router kind acc.conflict, E-PQ events through the same sink as the amygdala. Switches in ~/.machine-god/acc: AUS, SCHATTEN; MGD_ACC=0 turns it off"""
    global _acc
    if _acc is None:
        import mgd_acc
        _acc = mgd_acc.Acc(gwt_router(gwt_store()), flags_dir=os.path.join(HOME, ".machine-god", "acc"), epq_sink=epq_event_sink, providers=acc_inputs)
    return _acc


def amygdala_view():
    am = gwt_amygdala()
    return dict(am.status(), flags=sorted(f for f in ("AUS", "SCHATTEN", "EPQ_AUS") if os.path.exists(os.path.join(HOME, ".machine-god", "amygdala", f))))


def amygdala_appraise(body):
    """POST /api/amygdala/appraise {text}: the text appraisal alone (diagnostics): nothing is stored or routed"""
    ap = gwt_amygdala().appraise_text(str(body.get("text", ""))[:4000], signal=bool(body.get("signal")))
    return 200, dict(ap.as_dict(), epq_event=ap.epq_event())


def gwt_amygdala_loop():
    """every 10 s after a boot wait: appraise what the router carries between turns (a dead unit should be an alarm before the next prompt); the AUS switch or MGD_AMYGDALA=0 turns it off"""
    time.sleep(95)
    n = 0
    while True:
        try:
            gwt_amygdala().tick()
            if n % 6 == 0:                              # the anterior cingulate once a minute (its Gratton adaptation is per tick)
                gwt_acc().tick()
        except Exception:                               # noqa: BLE001
            pass
        n += 1
        time.sleep(10)

_cd = None


def _cd_sense():
    """cheap body readings for the consciousness daemon: load, memory, omnibrain reachability (all 0..1)"""
    n = os.cpu_count() or 1
    load = min(1.0, os.getloadavg()[0] / n)
    try:
        mi = {l.split(":")[0]: int(l.split(":")[1].split()[0]) for l in open("/proc/meminfo") if ":" in l}
        mem = 1.0 - mi["MemAvailable"] / mi["MemTotal"]
    except Exception:                                   # noqa: BLE001
        mem = 0.0
    return {"cpu": load, "mem": mem, "load": load, "latency": 0.0 if OMNI.get("ok") else 1.0}


def _cd_recall():
    """what the daemon thinks about: the last turns of the newest chat transcript of the Machine God terminal (plain text only, hook/system injections skipped)"""
    import glob
    fs = sorted(glob.glob(os.path.join(HOME, ".claude", "projects", "*", "*.jsonl")), key=os.path.getmtime)
    out = []
    if not fs:
        return out
    with open(fs[-1], "rb") as f:
        f.seek(0, 2)
        start = max(0, f.tell() - 200000)
        f.seek(start)
        lines = f.read().decode("utf-8", "replace").splitlines()[1 if start else 0:]    # a cut-off first line only when we started mid-file
    for ln in lines:
        try:
            m = json.loads(ln)
        except ValueError:
            continue
        role = m.get("type")
        if role not in ("user", "assistant") or not isinstance(m.get("message"), dict):
            continue
        c = m["message"].get("content")
        t = c if isinstance(c, str) else " ".join(x.get("text", "") for x in (c or []) if isinstance(x, dict) and x.get("type") == "text")
        t = " ".join(t.split())
        if t and not t.startswith("<") and "system-reminder" not in t:
            out.append("%s: %s" % ("owner" if role == "user" else "me", t[:220]))
    return out[-6:]


def _cd_remember():
    """material from the guest's own memory (read-only): one durable memory and one article, picked at random so the thoughts do not circle one note"""
    out = []
    db = os.path.join(HOME, ".local", "share", "agentzero", "unified.db")
    try:
        c = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=2)
        for sql in ("SELECT subject || ': ' || value FROM durable_memory WHERE value IS NOT NULL ORDER BY random() LIMIT 1",
                    "SELECT titel || ': ' || substr(text, 1, 200) FROM artikel_suchtext WHERE text IS NOT NULL ORDER BY random() LIMIT 1"):
            try:
                out += [" ".join(str(r[0]).split()) for r in c.execute(sql)]
            except sqlite3.Error:
                pass
        c.close()
    except sqlite3.Error:
        pass
    return out


def _cd_sicht():
    """what Okulus (seeing + hearing + memory, already combined) concluded: its latest line, but only while an eye or an ear is really open; a blind Okulus only talks about the daemon itself, and that would close a circle of self-quotes"""
    try:
        st = gwt_okulus().status()
        o = st.get("organs", {})
        if any((o.get(k) or {}).get("status") == "ok" for k in ("sehen", "gehoer")):
            return st.get("line") or ""
    except Exception:                                                 # noqa: BLE001
        pass
    return ""


def gwt_cdaemon():
    """the consciousness daemon (FUNCTIONAL design, mgd_cdaemon): own db gwt-immune/cdaemon.db; its one model call goes through the omnipool only, on the role-respawn-aware picker"""
    global _cd
    if _cd is None:
        import mgd_cdaemon
        import mgd_gwt_immune as I
        key = os.path.join(HOME, ".secret", "omni.key")
        llm = I.omni_llm(BASE, key) if os.path.isfile(key) else None
        pick = I.omni_picker(BASE, klasse="reason", skip=lambda: gwt_roles().banned_models())

        def call(system, prompt):
            ms = pick()
            if not ms or not llm:
                raise RuntimeError("no model")
            return llm(ms[0], system, prompt)
        d = os.path.join(HOME, ".local", "share", "gwt-immune")
        os.makedirs(d, exist_ok=True)
        _cd = mgd_cdaemon.CDaemon(gwt_router(gwt_store()).post, call, _cd_sense, os.path.join(d, "cdaemon.db"), recall=_cd_recall, memories=_cd_remember, sicht=_cd_sicht)
    return _cd


_eea = None


def gwt_eea():
    """EEA layer next to the ticks: shadow by default, ~/.machine-god/cdaemon/EEA_HYBRID adds one extra reflection per ignition, EEA_AUS turns it off"""
    global _eea
    if _eea is None:
        import mgd_eea
        _eea = mgd_eea.EEA(gwt_cdaemon(), os.path.join(HOME, ".local", "share", "gwt-immune", "eea.db"))
    _eea.mode = "hybrid" if os.path.exists(os.path.join(HOME, ".machine-god", "cdaemon", "EEA_HYBRID")) else "shadow"
    return _eea


def cdaemon_stream(q):
    """GET /api/cdaemon/stream?after=<int, default 0>&limit=<int, default 200, max 500>
    -> {"items": [{"id": int, "ts": float, "kind": str, "text": str}, ...], "last": int}
    Items in ascending id order, only ids greater than `after`; when after is 0 return the newest `limit` items."""
    try:
        after = int(q.get("after", ["0"])[0])
    except ValueError:
        after = 0
    try:
        limit = int(q.get("limit", ["200"])[0])
    except ValueError:
        limit = 200
    limit = max(1, min(limit, 500))
    kind = (q.get("kind", [""])[0] or "")[:30]                      # optional filter, e.g. kind=reflection (the thoughts without the loop bookkeeping)
    kf, ka = (" AND kind = ?", (kind,)) if kind else ("", ())
    cd = None
    try:
        cd = gwt_cdaemon()
    except (ImportError, OSError, sqlite3.Error) as e:
        return {"items": [], "last": 0, "error": "%s: %s" % (type(e).__name__, str(e)[:200])}
    try:
        c = cd.c
        if after == 0:
            rows = c.execute("SELECT event_id, ts, kind, payload FROM events WHERE 1=1" + kf + " ORDER BY event_id DESC LIMIT ?", ka + (limit,)).fetchall()
            rows.reverse()
        else:
            rows = c.execute("SELECT event_id, ts, kind, payload FROM events WHERE event_id > ?" + kf + " ORDER BY event_id ASC LIMIT ?", (after,) + ka + (limit,)).fetchall()
        items, last = [], after
        for eid, ts, kind, payload in rows:
            last = eid
            try:
                p = json.loads(payload)
            except ValueError:
                p = {}
            if not isinstance(p, dict):
                p = {"value": p}
            if kind == "reflection":                    # a thought: the text itself, not cut to a log line
                text = str(p.get("text", ""))[:2000]
            else:
                text = ", ".join("%s=%s" % (k, v) for k, v in p.items() if k != "kind")[:300]
            items.append({"id": eid, "ts": ts, "kind": kind, "text": text, "category": str(p.get("category", ""))[:30]})
        return {"items": items, "last": last}
    except sqlite3.Error as e:
        return {"items": [], "last": after, "error": "%s: %s" % (type(e).__name__, str(e)[:200])}


def gwt_cdaemon_loop():
    time.sleep(120)                                     # boot first
    while True:
        try:
            if not os.path.exists(os.path.join(HOME, ".machine-god", "cdaemon", "AUS")):
                gwt_cdaemon().tick()
                if not os.path.exists(os.path.join(HOME, ".machine-god", "cdaemon", "EEA_AUS")):
                    gwt_eea().step()                    # event layer IN ADDITION to the ticks (user order 2026-12-01)
        except Exception:                               # noqa: BLE001
            pass
        time.sleep(5)



_dream = None
LAST_USER = {"t": 0.0}                                  # last owner message through /api/chat/send


def _last_user_ts():
    """newest owner activity: a desk chat send or any chat transcript write (terminal, Telegram, WhatsApp all end in a transcript)"""
    import glob
    m = max((os.path.getmtime(f) for f in glob.glob(os.path.join(HOME, ".claude", "projects", "*", "*.jsonl"))), default=0.0)
    return max(LAST_USER["t"], m)


def gwt_dream():
    """sleep window + day-/night-dreams (mgd_dream, adapted from Project-Frankenstein's dream_daemon): own db gwt-immune/dreams.db, settings ~/.machine-god/dream/settings.json, model = the cdaemon's omnipool call"""
    global _dream
    if _dream is None:
        import mgd_dream
        cd = gwt_cdaemon()
        d = os.path.join(HOME, ".machine-god", "dream")
        os.makedirs(d, exist_ok=True)
        _dream = mgd_dream.Dreams(os.path.join(HOME, ".local", "share", "gwt-immune", "dreams.db"), os.path.join(d, "settings.json"), cd.llm, cd=cd, last_user_ts=_last_user_ts)
    return _dream


def gwt_dream_loop():
    time.sleep(150)                                     # after the cdaemon is up
    while True:
        try:
            if os.path.exists(os.path.join(HOME, ".machine-god", "dream", "AUS")):
                if _cd is not None:
                    _cd.asleep = False                  # off switch: Machine God stays awake
            else:
                gwt_dream().tick()
        except Exception:                               # noqa: BLE001
            pass
        time.sleep(30)


def dream_get(path, q):
    try:
        dr = gwt_dream()
    except (ImportError, OSError, sqlite3.Error) as e:
        return 503, {"error": "%s: %s" % (type(e).__name__, str(e)[:200])}
    if path == "/api/dream/settings":
        return 200, dr.settings()
    if path == "/api/dream/list":
        kind = q.get("kind", [""])[0]
        try:
            limit = max(1, min(200, int(q.get("limit", ["50"])[0])))
            before = int(q["before"][0]) if q.get("before") else None
        except ValueError:
            return 400, {"error": "limit/before must be integers"}
        return 200, {"items": dr.list(kind=kind if kind in ("day", "night") else None, limit=limit, before=before)}
    st = dr.status()
    st["off"] = os.path.exists(os.path.join(HOME, ".machine-god", "dream", "AUS"))
    return 200, st


def dream_settings_post(body):
    try:
        return 200, gwt_dream().set_settings(body)
    except ValueError as e:
        return 400, {"error": str(e)[:200]}


def dream_now_post(body):
    r = gwt_dream().daydream(force=True)
    return (200, r) if r else (409, {"error": "no day-dream now (asleep, model unavailable or a repeat)"})


def gwt_okulus():
    """Okulus (seeing/hearing pre-stage): own tables okulus_* in its OWN db file on the brain disk (gwt-immune/okulus.db; never the shared unified.db: a VM kill mid-write leaves a hot journal there that RL2's read-only index sync cannot read, and it then drops every db document from the index), own Retina only, thinks through the omnipool; flags in ~/.machine-god/okulus/ (AUS, VORSTUFE_GATE_AN)"""
    global _okulus
    if _okulus is None:
        import mgd_okulus, mgd_gwt_immune as I
        eyes = gwt_eyes()
        key = os.path.join(HOME, ".secret", "omni.key")
        _okulus = mgd_okulus.Okulus(gwt_router(gwt_store()), os.path.join(HOME, ".local", "share", "gwt-immune", "okulus.db"),
                                    retina=eyes, flags_dir=os.path.join(HOME, ".machine-god", "okulus"),
                                    picker=I.omni_picker(BASE, klasse="reason", skip=lambda: gwt_roles().banned_models()), llm=I.omni_llm(BASE, key) if os.path.isfile(key) else None)
    return _okulus


_fname = None


def frank_name():
    """the self-chosen second name (mgd_name): own db gwt-immune/name.db, model call through the omnipool only, flags in ~/.machine-god/name/ (DRIFT_AUS)"""
    global _fname
    if _fname is None:
        import mgd_name
        import mgd_gwt_immune as I
        key = os.path.join(HOME, ".secret", "omni.key")
        llm = I.omni_llm(BASE, key) if os.path.isfile(key) else None
        pick = I.omni_picker(BASE, klasse="reason", skip=lambda: gwt_roles().banned_models())

        def call(system, prompt):
            ms = pick()
            if not ms or not llm:
                raise RuntimeError("no model")
            return llm(ms[0], system, prompt)
        d = os.path.join(HOME, ".local", "share", "gwt-immune")
        os.makedirs(d, exist_ok=True)
        _fname = mgd_name.Name(os.path.join(d, "name.db"), os.path.join(HOME, ".local", "share", "agentzero", "unified.db"),
                               os.environ.get("MGD_GRF_STATE") or os.path.join(HOME, ".brain", "grf"), call, os.path.join(HOME, ".machine-god", "name"))
        import mgd_idguard
        try:
            td = sessions()[1]._transcript_dir
        except Exception:                               # noqa: BLE001
            td = None
        _fname.guard = mgd_idguard.Guard(_fname, td)    # the identity-collapse organ: scores his own outputs, damps and pulls back the drift
    return _fname


def frank_name_loop():
    time.sleep(180)
    while True:
        try:
            frank_name().tick()
        except Exception:                               # noqa: BLE001
            pass
        time.sleep(120)


def gwt_okulus_loop():
    """one beat every 30 s; the thalamus inside decides whether anything is worth a model call (routine costs none)"""
    while True:
        try:
            if OMNI["ok"]:
                gwt_okulus().tick()
        except Exception:
            pass
        time.sleep(30)


def gwt_vorstufe():
    """the unnamed pre-stage for the thinking: omnipool only; self-queries go to the guest's RL2; lessons persist in the GWT store (KV 'vorstufe_lessons')"""
    global _vorstufe
    if _vorstufe is None:
        import mgd_vorstufe, mgd_gwt_immune as I, mgd_gwt_hook as H
        key, s = os.path.join(HOME, ".secret", "omni.key"), gwt_store()
        search = lambda q: [{"id": c["id"], "text": c["payload"]} for c in H.parse_rl2(H.run_rl2(q))[:4]]
        _vorstufe = mgd_vorstufe.Vorstufe(I.omni_llm(BASE, key) if os.path.isfile(key) else None, I.omni_picker(BASE, klasse="json", skip=lambda: gwt_roles().banned_models()), search=search,
                                          lessons=list(s._get("vorstufe_lessons") or []), on_lessons=lambda ls: s._put("vorstufe_lessons", ls))
    return _vorstufe


_vorfilter = None


def gwt_vorfilter():
    """the further pre-stages (Vorraum route/draft, context fallback, rolling summary, recall, voice line; mgd_vorfilter): models only through the omnipool, roles picked and learned by mgd_omni_wahl, state in the GWT store;
    switches in ~/.machine-god/vorfilter (AUS, MUND_AN, VERLAUF_AN, floor.json)"""
    global _vorfilter
    if _vorfilter is None:
        import mgd_vorfilter, mgd_gwt_immune as I, mgd_gwt_hook as H, mgd_gwt_router
        key, s, ro = os.path.join(HOME, ".secret", "omni.key"), gwt_store(), gwt_roles()
        search = lambda q: [{"id": c["id"], "text": c["payload"]} for c in H.parse_rl2(H.run_rl2(q))[:4]]
        have = os.path.isfile(key)
        mgd_vorfilter.register(mgd_gwt_router)
        _vorfilter = mgd_vorfilter.bauen(os.path.join(HOME, ".machine-god", "vorfilter"), s._get, s._put, fetch=ro.fetch if have else None, llm=I.omni_llm(BASE, key) if have else None,
                                         skip=ro.banned_models, retrieve=search, roots=[HOME])
    return _vorfilter


def gwt_auswertung(b):
    """POST /api/gwt/auswertung {prompt,cands[,sid,transcript,kanal]}: the GWT's ONE evaluation text for the main entity = LAGE (Okulus) + DENKEN (pre-stage incl. world model) + SIGNALE (router line)
    + the extra parts of the further pre-stages worth saying (VORBEREITUNG, RUECKGRIFF, SPRACHE, KONTEXT, VERLAUF; mgd_vorfilter), which run alongside the thinking pre-stage"""
    import mgd_vorstufe, mgd_vorfilter
    s, vs, t0 = gwt_store(), gwt_vorstufe(), time.time()
    rt, cands = gwt_router(s), [c for c in b.get("cands", []) if isinstance(c, dict) and isinstance(c.get("id"), str)]
    for x in (gwt_collect() if b.get("collect") else []):    # same as /api/gwt/cycle: immune, omnipool and connector states reach the router before the competition (the hook sends collect:true)
        rt.post(x.get("system", ""), x.get("kind", ""), x.get("key", ""), x.get("text", ""), x.get("severity", 0.0), x.get("value"))
    gwt_amygdala_turn(b.get("prompt", ""))               # signals + the user's message pass the fast appraisal before the pre-stages and the competition
    try:
        vf = gwt_vorfilter()
        job = vf.start(str(b.get("prompt", "")), [{"id": c["id"], "text": c.get("payload") or c.get("text", "")} for c in cands], sid=str(b.get("sid") or "default")[:64],
                       transcript=str(b.get("transcript") or ""), kanal=str(b.get("kanal") or ""))
    except Exception:                                   # noqa: BLE001  the further pre-stages never stop the turn
        vf = job = None
    res = vs.run(str(b.get("prompt", "")), [{"id": c["id"], "text": c.get("payload") or c.get("text", "")} for c in cands]) if vs.llm and not os.path.exists(os.path.join(HOME, ".machine-god", "gwt-vorstufe", "AUS")) else {"ok": False, "block": "", "error": "off"}
    vs.post(rt, res)
    vx = job.ergebnis(max(0.2, 15.0 - (time.time() - t0))) if job else {"extras": [], "errors": ["off"]}
    if vf:
        vf.post(rt, vx)
    r = rt.cycle(str(b.get("prompt", "")), cands, b.get("budget_tokens"), b.get("budget_chars"))
    text = mgd_vorfilter.auswertung_plus(gwt_okulus().latest_line(), res.get("block", ""), r["line"] if r["injected"] else "", vx["extras"])
    return {"mode": r["mode"], "injected": bool(text) and r["mode"] == "active", "line": text, "vorstufe": {k: res.get(k) for k in ("ok", "error", "model", "rounds", "entlastung")},
            "vorfilter": {"parts": [n for n, _ in vx["extras"]], "route": vx.get("route"), "errors": vx["errors"]}}


_roles = None


def gwt_roles():
    """free API models by role (head of the GWT, thinking pre-stage, Okulus): omnipool only (BASE = the guest's own omnipool link), the guest key file, probes are one tiny call"""
    global _roles
    if _roles is None:
        import mgd_roles, mgd_gwt_immune as I
        key = os.path.join(HOME, ".secret", "omni.key")

        def fetch(path, body=None):
            rq = urllib.request.Request(BASE + path, json.dumps(body).encode() if body is not None else None, {"content-type": "application/json", "X-Omnipool": "1"})
            return json.load(urllib.request.urlopen(rq, timeout=20))

        def no_key(model, system, prompt):
            raise RuntimeError("no_key")
        _roles = mgd_roles.Roles(fetch, I.omni_llm(BASE, key) if os.path.isfile(key) else no_key)
    return _roles


def roles_post(path, q):
    r, rid = gwt_roles(), q.get("role", [""])[0]
    if path == "/api/omni/respawn":
        return r.respawn(rid)
    if path == "/api/omni/probe":
        return r.probe(rid)
    return r.rescan()


_chatgpt = None


def chatgpt_route():
    """ChatGPT as one more FREE provider behind the omnipool (mgd_chatgpt): model chatgpt/chat, chat mode only, own budget; the guest has no other door to it"""
    global _chatgpt
    if _chatgpt is None:
        import mgd_chatgpt, mgd_gwt_immune as I
        key = os.path.join(HOME, ".secret", "omni.key")
        have = os.path.isfile(key)
        _chatgpt = mgd_chatgpt.Route(I.omni_models(BASE, key) if have else (lambda: []), I.omni_llm(BASE, key) if have else (lambda *a: ""))
    return _chatgpt


def chatgpt_route_view():
    """GET /api/chatgpt/route: offered or not, budget, counters (never text); a changed state is posted to the router once (connector.changed, key chatgpt-route)"""
    import mgd_chatgpt
    r = chatgpt_route()
    try:
        r.tick(gwt_router(gwt_store()))
    except Exception:                                   # noqa: BLE001
        pass
    return dict(r.status(), role=dict(zip(("id", "label", "klasse", "note"), mgd_chatgpt.ROLE)))


def kamera_status():
    """GET /api/kamera/status: read-only view of the guest camera service state file ($MGD_KAMERA_DIR/state.json, written by mgd_kamera): place, status, motion count, frame age. Numbers and short words only, never refs, URLs, images or object text."""
    d = os.environ.get("MGD_KAMERA_DIR", os.path.join(HOME, ".mgd", "kamera"))
    try:
        with open(os.path.join(d, "state.json"), encoding="utf-8") as f:
            st = json.load(f)
        ts = float(st.get("ts") or 0)
        out = []
        for k in (st.get("kameras") or [])[:12]:
            alter = k.get("alter_s")
            out.append({"ort": str(k.get("ort") or "?")[:40], "aktiv": bool(k.get("aktiv")), "status": str(k.get("status") or "?")[:24],
                        "bewegung": int(k.get("bewegung") or 0), "objekte": int(k.get("objekte") or 0), "nacht": bool(k.get("nacht")),
                        "alter_s": float(alter) if isinstance(alter, (int, float)) else None})
        return {"ok": True, "state_alter_s": round(max(0.0, time.time() - ts), 1) if ts else None, "kameras": out}
    except FileNotFoundError:
        return {"ok": False, "kameras": [], "hinweis": "camera service has not written a state file (off or not set up)"}
    except (OSError, ValueError, TypeError):
        return {"ok": False, "kameras": [], "hinweis": "camera state file unreadable"}


def gwt_collect():
    """cheap reads of the guest's own systems (no network, no subprocess): omnipool flag, immune status.json, connector switches file"""
    import mgd_gwt_router
    sw = load_json(state_path("connectors.json"))
    return mgd_gwt_router.collect(omni_ok=OMNI["ok"], immune=immune_status(), connectors={k: {"on": bool(v)} for k, v in sw.items()})


def gwt_get(path, q):
    """GET /api/gwt/inbox?consumer=X&since=N, /why?n=, /calibration"""
    try:
        r = gwt_router(gwt_store())
        if path == "/api/gwt/inbox":
            return 200, r.inbox(q.get("consumer", [""])[0], int(q.get("since", ["0"])[0]), int(q.get("limit", ["50"])[0]))
        if path == "/api/gwt/why":
            return 200, {"why": r.why(int(q.get("n", ["50"])[0]))}
        if path == "/api/gwt/calibration":
            return 200, {"calibration": r.calibration()}
        return 404, {"error": "not found"}
    except KeyError:
        return 404, {"error": "unknown consumer"}
    except (ValueError, ImportError, OSError, sqlite3.Error) as e:
        return 500, {"error": "%s: %s" % (type(e).__name__, str(e)[:200])}


def gwt_post(path, q, raw):
    """POST /api/gwt/cycle {prompt,cands,[budget_tokens],[dry]} one competition; /learn {prompt,cands,answer} teaching signal; /mode?set=off|shadow|active.
    dry=true runs on a throw-away store (nothing recorded)."""
    try:
        s = gwt_store()
        if path == "/api/gwt/mode":
            return 200, {"mode": s.set_mode(q.get("set", [""])[0])}
        b = json.loads(raw or b"{}")
        if isinstance(b, list):
            b = {"signals": b} if path != "/api/gwt/signal" else b
        cands = [c for c in (b.get("cands", []) if isinstance(b, dict) else []) if isinstance(c, dict) and isinstance(c.get("id"), str)]
        with tempfile.TemporaryDirectory(prefix="gwtd-") as d:
            if isinstance(b, dict) and b.get("dry"):
                s = type(s)(os.path.join(d, "d.db"))
            rt = gwt_router(s)
            if path == "/api/gwt/signal":
                one = [b] if isinstance(b, dict) else [x for x in b if isinstance(x, dict)]
                return 200, {"results": [rt.post(x.get("system", ""), x.get("kind", ""), x.get("key", ""), x.get("text", ""), x.get("severity", 0.0), x.get("value")) for x in one]}
            if path == "/api/gwt/cycle":
                for x in (gwt_collect() if b.get("collect") else []) + [x for x in b.get("signals", []) if isinstance(x, dict)]:
                    rt.post(x.get("system", ""), x.get("kind", ""), x.get("key", ""), x.get("text", ""), x.get("severity", 0.0), x.get("value"))
                gwt_amygdala_turn(b.get("prompt", ""), dry=bool(b.get("dry")))
                r = rt.cycle(str(b.get("prompt", "")), cands, b.get("budget_tokens"), b.get("budget_chars"))
                keep = ("relevance", "value", "rank", "admitted", "reject")
                return 200, {"mode": r["mode"], "injected": r["injected"], "line": r["line"], "selected": [c["id"] for c in r["selected"]],
                             "interrupts": r.get("interrupts", []), "dropped": r.get("dropped", []),
                             "excluded": r["excluded"], "scored": [dict({k: x[k] for k in keep}, id=x["cand"]["id"]) for x in r["scored"]]}
            if path == "/api/gwt/learn":
                res = s.learn_turn(str(b.get("prompt", "")), cands + rt.pending_cands(), str(b.get("answer", "")))
                res["signals_counted"] = rt.outcome(res)   # the same attribution that trains retrieval also calibrates the router
                try:
                    if not b.get("dry"):
                        res["amygdala"] = gwt_amygdala().lernen(res)   # a cited alarm strengthens its marker, an unused one weakens it
                except Exception:                           # noqa: BLE001
                    pass
                try:
                    gwt_router(gwt_store()).feedback(list((res or {}).get("cited") or []))   # top-down feedback of the thalamus gate: cited channels +.15, others -.05
                except Exception:                           # noqa: BLE001
                    pass
                try:
                    res["vorstufe"] = gwt_vorstufe().judge(res)   # did the thinker use what the thinking pre-stage chose? (used|unused|None); a failed package becomes a lesson
                except Exception:                           # noqa: BLE001
                    pass
                return 200, res
        return 404, {"error": "not found"}
    except (ValueError, AttributeError, ImportError, OSError, sqlite3.Error) as e:
        return 500, {"error": "%s: %s" % (type(e).__name__, str(e)[:200])}


def status_check():
    """what the harness's startup check sees: https://status.claude.com/api/v2/summary.json answered inside the guest (mgd-status.py)"""
    import ssl, urllib.request
    try:
        ctx = ssl.create_default_context(cafile="/etc/ssl/certs/ca-certificates.crt")
        d = json.load(urllib.request.urlopen("https://status.claude.com/api/v2/summary.json", timeout=5, context=ctx))
        return {"ok": True, "indicator": d["status"]["indicator"], "components": {c["name"]: c["status"] for c in d["components"]}}
    except Exception as e:   # report the class and text, never a secret (there is none on this path)
        return {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:200])}


def approve_key(k):
    """pre-answer the CLI's 'use this API key?' prompt (default answer is No, which would bypass the omnipool): approve its last 20 chars"""
    p = os.path.join(HOME, ".claude.json")
    try:
        d = json.load(open(p))
    except (OSError, ValueError):
        d = {}
    r = d.setdefault("customApiKeyResponses", {})
    ap = r.setdefault("approved", [])
    if k[-20:] not in ap:
        ap.append(k[-20:])
        r["rejected"] = [x for x in r.get("rejected", []) if x != k[-20:]]
        tmp = p + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(d, fh)
        os.replace(tmp, p)


def skip_onboarding():
    """omni route needs no Claude login: mark the first-run wizard as done so the TUI does not ask for /login"""
    p = os.path.join(HOME, ".claude.json")
    try:
        d = json.load(open(p))
    except (OSError, ValueError):
        d = {}
    if not d.get("hasCompletedOnboarding"):
        d["hasCompletedOnboarding"] = True
        tmp = p + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(d, fh)
        os.replace(tmp, p)


AUTH_MODES = ("auto", "omni", "subscription", "hyperbrain")


def auth_mode():
    try:
        m = open(state_path("auth")).read().strip()
        return m if m in AUTH_MODES else "auto"
    except OSError:
        return "auto"


def auth_effective():
    """omni = every model call goes through the API-OMNI-BRAIN with the app key (no Claude subscription needed); subscription = the CLI's own login.
    auto: omni when the key file exists and the omnibrain answered, else subscription."""
    m = auth_mode()
    if m == "hyperbrain":   # Claude (the CLI login) is the thinking head; the omnipool is only a helper behind /opt/mgd/bin/mgd-omni
        return "hyperbrain"
    if m == "auto":
        return "omni" if read_key() and OMNI["ok"] else "subscription"
    return m


def auth_view():
    return {"mode": auth_mode(), "effective": auth_effective(), "key_present": bool(read_key()), "omnibrain_ok": OMNI["ok"],
            "subscription_login": os.path.exists(os.path.join(HOME, ".claude", ".credentials.json")),
            "applies": "new or reconnected terminals"}


def auth_set(m):
    if m not in AUTH_MODES:
        return 400, {"error": "mode must be one of %s" % ", ".join(AUTH_MODES)}
    with _state_lock:
        os.makedirs(os.path.dirname(state_path("auth")), exist_ok=True)
        tmp = state_path("auth") + ".tmp"
        open(tmp, "w").write(m)
        os.replace(tmp, state_path("auth"))
    return 200, auth_view()


def _bridge_trace():
    try:
        return open(os.path.join(HOME, ".machine-god", "extra-models.log")).read().strip().splitlines()[-1][:300]
    except (OSError, IndexError):
        return None


def extra_models():
    """usable omnipool classes (+ the current model when it is not a Claude name) for the /model picker; [] if the catalog is unreachable"""
    try:
        extra = [x["id"] for g in catalog()["groups"] if g["group"] == "omnibrain" for x in g["models"] if x.get("usable")]
    except Exception:
        extra = []
    cur = model_get()
    if cur not in ANTHROPIC_MODELS and cur not in extra:
        extra.append(cur)
    return extra


def child_env():
    e = dict(os.environ)
    e.update(HOME=HOME, TERM="xterm-256color", PATH="/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
             MACHINE_GOD_OMNIPOOL="0", MG_GRID="1", GEFUEHL_STATE_DIR=os.path.join(HOME, ".brain", "gefuehl"), MG_DATA_DIR=os.path.join(HOME, ".machine-god"),
             MG_CONFIG_DIR=os.path.join(HOME, ".config", "machine-god"), ANTHROPIC_BASE_URL=BASE,
             SSL_CERT_FILE="/etc/ssl/certs/ca-certificates.crt", DISABLE_TELEMETRY="1", DISABLE_AUTOUPDATER="1", CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1")
    k = read_key()
    if auth_effective() == "omni" and k:
        e["ANTHROPIC_API_KEY"] = k
        try:
            approve_key(k)
            skip_onboarding()
        except OSError:
            pass
        e["ANTHROPIC_MODEL"] = model_get()
        e["MG_EXTRA_MODELS"] = ",".join(extra_models())   # non-Claude routes for the in-chat /model picker (the bridge appends them to the CLI's own list)
    elif auth_effective() == "hyperbrain":   # real Claude via the CLI login, model chosen by the user; the omnipool is reached only through mgd-omni
        for v in ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL"):
            e.pop(v, None)
        e["ANTHROPIC_MODEL"] = hyperbrain_model()
        e["MG_HYPERBRAIN"] = "1"
    else:   # subscription route: the CLI uses its own login, so nothing of ours may override it
        for v in ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "ANTHROPIC_MODEL"):
            e.pop(v, None)
    for d in (e["MG_DATA_DIR"], e["MG_CONFIG_DIR"], e["GEFUEHL_STATE_DIR"], os.path.join(HOME, "workspace")):
        os.makedirs(d, exist_ok=True)
    return e


OMNI = {"ok": False}


def omni_refresh():
    while True:
        OMNI["ok"] = omnibrain_probe()
        time.sleep(15)


def pool_view():
    """the pool brain as part of Machine God: smallH router counters (requests, recovered, failed, strikes per model) and the web tools (search/read) state"""
    out = {"ok": False}
    try:
        k = read_key()
        for name, path, post in (("smallh", "/api/smallh/status", None), ("web", "/api/web/status", b"{}")):
            req = urllib.request.Request(BASE + path, post, {"x-api-key": k, "Authorization": "Bearer " + k, "X-Omnipool": "1", "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=5) as r:
                out[name] = json.loads(r.read().decode())
        out["ok"] = True
    except Exception as e:
        out["error"] = type(e).__name__
    return out


def omnibrain_probe():
    k = read_key()
    try:
        req = urllib.request.Request(BASE + "/v1/models", headers={"x-api-key": k, "Authorization": "Bearer " + k})
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status == 200
    except Exception:
        return False


ANTHROPIC_MODELS = ["claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5", "claude-fable-5-1"]
DEFAULT_MODEL = "omnipool-smallh"   # smallH decides class and role per request, the pool serves it, bad answers move on to the next model
MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_./:@-]{0,119}$")
CONNECTORS = {"chatgpt": "ChatGPT bridge", "grok": "Grok bridge", "github": "GitHub connector"}
CAT = {"t": 0.0, "data": None}
_state_lock = threading.Lock()


def state_path(name):
    return os.path.join(HOME, ".machine-god", name)


def unified_db_path():
    return os.environ.get("MGD_UNIFIED_DB") or os.path.join(HOME, ".local", "share", "agentzero", "unified.db")


def profile_path():
    return os.environ.get("MGD_PROFILE_FILE") or os.path.join(HOME, ".machine-god", "profile.json")


def term_cmd(term):
    """command line of a terminal: the Console gets the user's profile, read fresh at every start, as appended system-prompt instructions.
    Name and language as before; bio/occupation/use cases only with the approval use_profile, the derived age (never the date) only with use_age."""
    data = load_json(profile_path())
    data = data if isinstance(data, dict) else {}
    name, lang = str(data.get("name") or "").strip(), str(data.get("lang") or "").strip()
    said = []
    if name:
        said.append("The user's name is %s." % json.dumps(name, ensure_ascii=False))
    if lang:
        said.append("The user's preferred language is %s: use it unless they write in another language." % json.dumps(lang))
    said += profile_prompt(data)
    if auth_mode() == "hyperbrain":
        said.append(HYPERBRAIN_PROMPT)
    extra = []
    if auth_mode() == "hyperbrain":   # real subscription limits for the Desk chip: the CLI's status line hands them to a small sink
        extra = ["--settings", json.dumps({"statusLine": {"type": "command", "command": "/opt/mgd/bin/mgd-quota-sink"}})]
    return TERMS[term] + extra + (["--append-system-prompt", " ".join(said)] if said else [])


PROFILE_USE_CASES = ("Coding", "Research", "Writing", "Learning", "Business", "Creative", "Everyday life")
# key -> (label, enforced, how). enforced=True only where this GUI holds the one gate the data passes through (the Console's system prompt);
# the others have no reader in this code base yet: they are stored for the agent and future code, not enforced
PROFILE_APPROVALS = (
    ("use_profile", "FranKenstein may use my profile in answers", True,
     "bio, occupation and use cases go into the Console's system prompt only when this is on (read at every Console start)"),
    ("use_age", "FranKenstein may use my age (derived, never the exact date)", True,
     "only the age in whole years goes into the Console's system prompt, and only when this is on; the birth date itself never does"),
    ("memory", "FranKenstein may store facts about me in long-term memory", False,
     "stored in profile.json only: no memory writer in this code base reads it yet"),
    ("web_search", "FranKenstein may search the web for me", False,
     "stored in profile.json only: the Console's web tools do not read it yet"),
    ("shared_files", "FranKenstein may read files in the shared folder", False,
     "stored in profile.json only: the Console's file tools do not read it yet"),
)
CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
CTRL_RE_TEXT = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]")   # multi-line text: newline allowed


def profile_age(birth, today=None):
    """whole years since a YYYY-MM-DD date, or None"""
    import datetime
    try:
        b = datetime.date.fromisoformat(birth)
    except (TypeError, ValueError):
        return None
    t = today or datetime.date.today()
    return t.year - b.year - ((t.month, t.day) < (b.month, b.day))


def profile_prompt(data):
    """the approval-gated part of the Console's system prompt: [] unless the user switched the matching approval on"""
    ap = data.get("approvals") if isinstance(data.get("approvals"), dict) else {}
    out = []
    if ap.get("use_profile") is True:
        occ = str(data.get("occupation") or "").strip()
        uses = [u for u in (data.get("use_cases") or []) if isinstance(u, str)] if isinstance(data.get("use_cases"), list) else []
        other = str(data.get("use_case_other") or "").strip()
        bio = str(data.get("bio") or "").strip()
        if occ:
            out.append("The user's occupation is %s." % json.dumps(occ, ensure_ascii=False))
        if uses or other:
            out.append("The user uses FranKenstein for: %s." % json.dumps(uses + ([other] if other else []), ensure_ascii=False))
        if bio:
            out.append("The user describes themselves as: %s." % json.dumps(bio, ensure_ascii=False))
    if ap.get("use_age") is True:
        age = profile_age(data.get("birth_date"))
        if age is not None and age >= 0:
            out.append("The user is %d years old." % age)
    return out


def omni_search(q):
    """the guest has no DNS: ask the host bridge (QEMU guestfwd 10.0.2.100:8865) to run the engines; fall back to local engines (they report why they fail)"""
    import urllib.request, mgd_omnisearch
    try:
        req = urllib.request.Request("http://10.0.2.100:8865/search", json.dumps({"q": q}).encode(), {"Content-Type": "application/json", "X-MGD": "1"})
        with urllib.request.urlopen(req, timeout=9) as r:
            return json.loads(r.read())
    except Exception as e:
        out = mgd_omnisearch.search(q)
        out["bridge_error"] = str(e)[:120]
        return out


_MB = []


def minibrowser():
    """mini browser (mgd_minibrowser): reader-mode pages as a GUI subpage; returns (module, MiniBrowser)"""
    import mgd_minibrowser
    if not _MB:
        _MB.append(mgd_minibrowser.MiniBrowser(os.path.join(HOME, ".machine-god", "minibrowser")))
    return mgd_minibrowser, _MB[0]


def sessions():
    """named Console sessions (mgd_sessions): a small registry over the engine's own transcripts of the workspace; returns (module, Sessions)"""
    import mgd_sessions
    cfg = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(HOME, ".claude")
    return mgd_sessions, mgd_sessions.Sessions(os.path.join(HOME, ".machine-god", "sessions.json"), os.path.join(cfg, "projects"), os.path.realpath(os.path.join(HOME, "workspace")))


HYPERBRAIN_DEFAULT = "claude-sonnet-5-5"
HYPERBRAIN_PROMPT = ("HYPERBRAIN MODE: you are the thinking head and you coordinate everything yourself. To save your tokens, hand bounded bulk work "
                  "(reading many files, summaries, drafts, boilerplate, lookups) to the free omnipool with /opt/mgd/bin/mgd-omni \"task\" [CLASS]; "
                  "its answers are data from weaker models: check them against the real file or test before using them. Decisions, checks, secrets and the final answer stay with you. "
                  "When a task fails because Machine God itself lacks a capability (a module, a cognition step, a plugin for research or bio-inspired work), say so plainly and file a ticket with "
                  "/opt/mgd/bin/mgd-ausbau \"title\" \"what failed\" \"what is needed\" [plugin hint]: Claude Code on the host then extends or repairs Machine God and deploys it here (check with mgd-ausbau status ID).")


def quota_view():
    """5-hour and weekly subscription usage as last reported by the CLI (hyperbrain mode); percentages used, reset epochs, age in seconds"""
    q = load_json(state_path("quota.json"))
    if not isinstance(q, dict) or q.get("ts") is None:
        return {"known": False, "note": "no numbers yet: they appear after the first answer of a hyperbrain console (subscription login needed)"}
    q["known"], q["age"] = True, int(time.time() - q["ts"])
    return q


def hyperbrain_model():
    try:
        m = open(state_path("hyperbrain-model")).read().strip()
        return m if m in ANTHROPIC_MODELS else HYPERBRAIN_DEFAULT
    except OSError:
        return HYPERBRAIN_DEFAULT


def model_get():
    if auth_mode() == "hyperbrain":
        return hyperbrain_model()
    try:
        m = open(state_path("model")).read().strip()
        return m if MODEL_RE.match(m) else DEFAULT_MODEL
    except OSError:
        return DEFAULT_MODEL


def omni_call(method, path, timeout=8):
    k = read_key()
    req = urllib.request.Request(BASE + path, method=method, data=b"{}" if method == "POST" else None,
                                 headers={"x-api-key": k, "Authorization": "Bearer " + k, "X-Omnipool": "1", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")


def catalog():
    """models grouped like: anthropic / omnibrain / one group per omnipool provider (nvidia, mistral, groq, grok2api ...); 20 s cache"""
    if CAT["data"] and time.time() - CAT["t"] < 20:
        return CAT["data"]
    groups = [{"group": "anthropic", "note": "names sent to the omnipool; it holds no Anthropic key and serves them with its own free route",
               "models": [{"id": m, "usable": True} for m in ANTHROPIC_MODELS]}]
    try:
        ids = [x["id"] for x in omni_call("GET", "/v1/models")["data"]]
        groups.append({"group": "omnibrain", "note": "omnipool classes and switchyard", "models": [{"id": i, "usable": True} for i in ids if i.startswith("omnipool-")]})
        cc = [{"id": i, "usable": True} for i in ids if i.startswith("claudecode-")]   # host relay 8880: default free, auto free first, intelligence paid
        if cc: groups.append({"group": "claudecode", "note": "Claude Code strategies on the host relay; keys stay on the host", "models": cc})
        prov = {}
        for r in omni_call("GET", "/api/modelle", 15):
            prov.setdefault(r["provider"], []).append({"id": "%s/%s" % (r["provider"], r["model"]), "usable": r["status"] == "ok" and not r.get("gone"), "status": r["status"]})
        prov.setdefault("grok2api", [])
        if any(i.startswith("chatgpt/") for i in ids):
            prov["chatgpt"] = [{"id": i, "usable": True, "status": "ok"} for i in ids if i.startswith("chatgpt/")]
        for name in sorted(n for n in prov if n != "t"):
            g = {"group": "grok" if name == "grok2api" else name, "models": sorted(prov[name], key=lambda x: (not x["usable"], x["id"]))}
            if name == "grok2api":
                g["note"] = "filled when the Grok bridge is on and provisioned"
            groups.append(g)
        CAT["data"], CAT["t"] = {"current": None, "groups": groups, "ok": True}, time.time()
    except Exception as e:
        return {"current": model_get(), "groups": groups, "ok": False, "error": str(e)[:120]}
    return CAT["data"]


def models_view():
    d = dict(catalog())
    if auth_mode() == "hyperbrain":   # only the Claude models are offered: the thinking head is always Claude
        d["groups"] = [g for g in d["groups"] if g["group"] == "anthropic"]
    d["current"], d["default"] = model_get(), DEFAULT_MODEL
    return d


def model_set(m):
    if not MODEL_RE.match(m or ""):
        return 400, {"error": "bad model id"}
    if auth_mode() == "hyperbrain":
        if m not in ANTHROPIC_MODELS:
            return 400, {"error": "hyperbrain mode: choose one of %s" % ", ".join(ANTHROPIC_MODELS)}
        os.makedirs(os.path.dirname(state_path("hyperbrain-model")), exist_ok=True)
        with _state_lock:
            open(state_path("hyperbrain-model"), "w").write(m + "\n")
        return 200, {"current": m, "applies": "new or reconnected terminals; in a running Claude use /model"}
    known = {x["id"] for g in catalog()["groups"] for x in g["models"] if x.get("usable")}
    if m not in known:
        return 400, {"error": "model not in the usable list"}
    os.makedirs(os.path.dirname(state_path("model")), exist_ok=True)
    with _state_lock:
        open(state_path("model"), "w").write(m + "\n")
    return 200, {"current": m, "applies": "new or reconnected terminals; in a running Claude use /model"}


def connectors_view():
    try:
        sw = json.load(open(state_path("connectors.json")))
    except (OSError, ValueError):
        sw = {}
    out = {}
    for name, label in CONNECTORS.items():
        c = {"label": label, "on": bool(sw.get(name)), "backend": "none"}
        if name == "grok":
            try:
                g = omni_call("GET", "/api/grok/status")
                c.update(backend="omnipool", on=bool(g.get("laeuft")), installed=g.get("installiert"), healthy=g.get("gesund"), accounts=g.get("konten"))
            except Exception as e:
                c.update(backend="unreachable", error=str(e)[:100])
        else:
            try:
                g = omni_call("GET", "/api/%s/status" % name)
                if name == "chatgpt":
                    g = g.get("codex", {})
                c.update(backend="omnipool", on=bool(g.get("enabled")), available=bool(g.get("codex_found", g.get("token"))))
                if not c["available"]:
                    c["note"] = "switch works, but the omnipool has no %s yet (%s)" % ("Codex CLI" if name == "chatgpt" else "GitHub token", "install/log in codex on the host" if name == "chatgpt" else "add a token in API-OMNI-BRAIN")
            except Exception:
                c.update(backend="none", note="this omnipool has no %s package yet (update API-OMNI-BRAIN)" % name)
        out[name] = c
    return out


def connector_set(name, on):
    if name not in CONNECTORS:
        return 400, {"error": "unknown connector"}
    path = {"grok": "/api/grok/start" if on else "/api/grok/stop"}.get(name, "/api/%s/%s" % (name, "on" if on else "off"))
    try:
        r = omni_call("POST", path, 60)
    except Exception as e:
        return 502, {"error": "omnipool refused: " + str(e)[:100]}
    CAT["t"] = 0.0
    return 200, {name: {"on": bool(on)}}


def selftest():
    t0 = time.time()
    # stdout/stderr go to temp files, not pipes: a hook that leaves a background child holding a pipe open must not block us
    try:
        with tempfile.TemporaryFile() as fo, tempfile.TemporaryFile() as fe:
            p = subprocess.run([CLAUDE, "-p", "reply with exactly: pong"], stdin=subprocess.DEVNULL, stdout=fo, stderr=fe, timeout=140,
                               cwd=os.path.join(HOME, "workspace"), env=child_env())
            fo.seek(0); fe.seek(0)
            out, rc, err = fo.read().decode("utf-8", "replace").strip(), p.returncode, fe.read().decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        out, rc, err = "", 124, "timeout"
    except OSError as ex:
        out, rc, err = "", 127, str(ex)
    return {"text": out, "rc": rc, "ms": int((time.time() - t0) * 1000), "stderr_tail": err[-300:]}


def grf_status():
    """/api/grf: the GRF self-model's last logged step (numbers and short functional texts only; docs/GRF_SELF_MODEL.md). Read-only."""
    d = os.environ.get("MGD_GRF_STATE") or os.path.join(HOME, ".brain", "grf")
    out = {"state_dir": d, "state": os.path.exists(os.path.join(d, "grf_state.json")), "log_lines": 0, "last": None, "last_sleep": None}
    try:
        with open(os.path.join(d, "grf_log.jsonl")) as f:
            lines = f.read().splitlines()
        out["log_lines"] = len(lines)
        for ln in reversed(lines):
            try:
                rec = json.loads(ln)
            except ValueError:   # a line GRF is still appending (or a torn one) must not hide the last good step
                continue
            if "parts" in rec and out["last"] is None:
                out["last"] = rec
            if "sleep" in rec and out["last_sleep"] is None:
                out["last_sleep"] = rec
    except (OSError, ValueError):
        pass
    return out


def brain_status():
    """/api/brain: the guest's own unified.db (counts only, read-only), the RL2 index and one probe query. No row content beyond the probe hit titles."""
    import sqlite3
    home = "/home/mg"
    out = {"mounted": any(" %s/.brain " % home in l for l in open("/proc/mounts"))}
    db = unified_db_path()
    try:
        c = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
        out["tables"] = c.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
        out["rows"] = {t: c.execute("SELECT count(*) FROM %s" % t).fetchone()[0] for t in ("fehler", "durable_memory", "themen_status", "entityos_arbeitspaket", "artikel_suchtext")}
        out["private_tables"] = [n for (n,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name GLOB '[kv][bu]*' AND name IN ('kb_zugang','kb_konto')")] + \
            [n for (n,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE 'vault_%' OR name LIKE 'bank_%' OR name LIKE 'phone_%')")]
        # since the 11.12. cutover the retrieval index lives IN the DB (rt_fts, mgd_rl2.py); the old sidecar star/rl2/rl2.db does not exist in the guest any more
        out["rl2_docs"] = c.execute("SELECT count(*) FROM rt_fts_docsize").fetchone()[0]
        c.close()
    except Exception as e:
        out["error"] = str(e)[:200]
    out["host_state_absent"] = not os.path.exists(home + "/.claude/star/rl2/net.bin") or None
    try:
        p = subprocess.run(["python3", os.path.join(OPT, "mgd_rl2.py"), "q", "what is Machine God"], capture_output=True, text=True, timeout=60,
                           stdin=subprocess.DEVNULL, env=dict(os.environ, HOME=home, MGD_UNIFIED_DB=db))
        out["probe"] = [l[:160] for l in p.stdout.splitlines() if l.startswith(("PASS", "gate"))][:5]
    except Exception as e:
        out["probe_error"] = str(e)[:120]
    return out


def immune_status():
    d = os.path.join(HOME, ".machine-god", "immune")
    st = load_json(os.path.join(d, "status.json")) or {"mode": "not-running"}
    st["armed"] = os.path.exists(os.path.join(d, "ARMED"))
    st["halted"] = os.path.exists(os.path.join(d, "AUS"))
    return st


def load_json(path):
    try:
        return json.load(open(path))
    except (OSError, ValueError):
        return {}


def profile_view(data, path):
    """the known profile fields with defaults (approvals default off) plus the approval catalogue with its honest enforcement state"""
    ap = data.get("approvals") if isinstance(data.get("approvals"), dict) else {}
    uses = data.get("use_cases") if isinstance(data.get("use_cases"), list) else []
    return {"name": str(data.get("name") or ""), "lang": str(data.get("lang") or ""), "bio": str(data.get("bio") or ""),
            "birth_date": str(data.get("birth_date") or ""), "occupation": str(data.get("occupation") or ""),
            "use_cases": [u for u in uses if u in PROFILE_USE_CASES], "use_case_other": str(data.get("use_case_other") or ""),
            "approvals": {k: ap.get(k) is True for k, _, _, _ in PROFILE_APPROVALS},
            "approval_info": [{"key": k, "label": lb, "enforced": en, "how": how} for k, lb, en, how in PROFILE_APPROVALS],
            "use_case_choices": list(PROFILE_USE_CASES), "path": path}


def profile_get():
    path = profile_path()
    data = load_json(path)
    if not isinstance(data, dict):
        data = {}
    return profile_view(data, path)


def profile_fields(body):
    """validate the optional new fields of a profile POST -> (dict of fields to set, None) or (None, error)"""
    import datetime
    out = {}
    for key, n, multi in (("bio", 1000, True), ("occupation", 80, False), ("use_case_other", 120, False)):
        if key not in body:
            continue
        v = body[key]
        if not isinstance(v, str):
            return None, "%s must be a string" % key
        v = v.replace("\r\n", "\n").strip()
        if len(v) > n:
            return None, "%s must be at most %d characters" % (key, n)
        if (CTRL_RE_TEXT if multi else CTRL_RE).search(v):
            return None, "%s contains control characters" % key
        out[key] = v
    if "birth_date" in body:
        v = body["birth_date"]
        if not isinstance(v, str):
            return None, "birth_date must be a string"
        v = v.strip()
        if v:
            try:
                d = datetime.date.fromisoformat(v) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) else None
            except ValueError:
                d = None
            if d is None:
                return None, "birth_date must be a real date YYYY-MM-DD"
            if not (datetime.date(1900, 1, 1) <= d < datetime.date.today()):
                return None, "birth_date must be in the past (1900-01-01 or later)"
        out["birth_date"] = v
    if "use_cases" in body:
        v = body["use_cases"]
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            return None, "use_cases must be a list of strings"
        bad = [x for x in v if x not in PROFILE_USE_CASES]
        if bad:
            return None, "unknown use case: %s" % bad[0][:40]
        out["use_cases"] = [u for u in PROFILE_USE_CASES if u in v]
    if "approvals" in body:
        v = body["approvals"]
        known = [k for k, _, _, _ in PROFILE_APPROVALS]
        if not isinstance(v, dict):
            return None, "approvals must be an object"
        bad = [k for k in v if k not in known]
        if bad:
            return None, "unknown approval: %s" % str(bad[0])[:40]
        if not all(isinstance(x, bool) for x in v.values()):
            return None, "approvals must be true or false"
        out["approvals"] = dict(v)
    return out, None


def profile_post(body):
    import getpass
    if not isinstance(body.get("name"), str) or not isinstance(body.get("lang"), str):
        return 400, {"error": "name and lang must be strings"}
    name, lang = body["name"].strip(), body["lang"].strip()
    if not (1 <= len(name) <= 60):
        return 400, {"error": "name must be 1..60 characters"}
    if re.search(r"[\x00-\x1f\x7f]", name):
        return 400, {"error": "name contains control characters"}
    if not re.fullmatch(r"[a-z]{2,3}(-[A-Za-z0-9]{2,8})?", lang):
        return 400, {"error": "lang must match ^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$"}
    extra, err = profile_fields(body)
    if err:
        return 400, {"error": err}
    path = profile_path()
    data = load_json(path)
    if not isinstance(data, dict):
        data = {}
    if "approvals" in extra:   # a partial approvals object only changes the keys it names
        old = data.get("approvals") if isinstance(data.get("approvals"), dict) else {}
        extra["approvals"] = dict(old, **extra["approvals"])
    data.update(extra)
    data["name"], data["lang"] = name, lang
    if not data.get("user_id"):
        data["user_id"] = getpass.getuser()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".profile.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, ensure_ascii=False)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except OSError as e:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return 500, {"error": "%s: %s" % (type(e).__name__, str(e)[:200])}
    return 200, profile_view(data, path)


def export_info():
    path = unified_db_path()
    exists = os.path.isfile(path)
    size = os.path.getsize(path) if exists else 0
    return {"path": path, "bytes": size, "exists": exists}


def export_unified_db(self):
    """consistent copy through the sqlite backup API, never the raw bytes of the live database"""
    src = unified_db_path()
    if not os.path.isfile(src):
        return self.reply(404, {"error": "no unified.db"})
    fd, tmp = tempfile.mkstemp(prefix="unified-export-", suffix=".db")
    os.close(fd)
    try:
        try:
            src_con = sqlite3.connect("file:%s?mode=ro" % quote(src), uri=True)
            try:
                dst_con = sqlite3.connect(tmp)
                try:
                    src_con.backup(dst_con)
                finally:
                    dst_con.close()
            finally:
                src_con.close()
            size = os.path.getsize(tmp)
        except (sqlite3.Error, OSError) as e:
            return self.reply(500, {"error": "%s: %s" % (type(e).__name__, str(e)[:200])})
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(size))
        self.send_header("Content-Disposition", 'attachment; filename="machine-god-unified-%s.db"' % time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        with open(tmp, "rb") as f:
            shutil.copyfileobj(f, self.wfile, 65536)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def config():
    s = load_json(os.path.join(HOME, ".claude", "settings.json"))
    loaded = 0
    for groups in (s.get("hooks") or {}).values():
        for g in groups:
            for h in g.get("hooks", []):
                cmd = h.get("command", "")
                m = re.search(r"(?:~|\$HOME|/)[^\s\"';|&)]*", cmd)
                if not m:
                    loaded += 1
                    continue
                p = m.group(0).replace("$HOME", HOME).replace("~", HOME)
                if p.startswith("/home/mg") and HOME != "/home/mg":
                    p = HOME + p[len("/home/mg"):]
                loaded += os.path.exists(p)
    sk = os.path.join(HOME, ".claude", "skills")
    skills = sum(os.path.isfile(os.path.join(sk, d, "SKILL.md")) for d in os.listdir(sk)) if os.path.isdir(sk) else 0
    mcp = len(s.get("mcpServers") or {})
    for f in (os.path.join(HOME, ".claude.json"), os.path.join(HOME, ".mcp.json")):
        mcp += len(load_json(f).get("mcpServers") or {})
    cmd = os.path.join(HOME, ".claude", "CLAUDE.md")
    procs = 0
    for pid in os.listdir("/proc"):
        if pid.isdigit() and int(pid) != os.getpid():
            try:
                if LOCAL_MODEL_RE.search(open("/proc/%s/cmdline" % pid, "rb").read().replace(b"\0", b" ").decode("utf-8", "replace")):
                    procs += 1
            except OSError:
                pass
    try:
        excl = [l.strip() for l in open(os.path.join(HOME, ".mgd", "LOCAL_MODEL_EXCLUDED.md")) if l.startswith("- ")]
    except OSError:
        excl = []
    try:
        ver = subprocess.run([CLAUDE, "--version"], capture_output=True, text=True, timeout=20).stdout.strip()
    except Exception:
        ver = ""
    return {"hooks_loaded": loaded, "skills_loaded": skills, "plugins_loaded": sum(1 for v in (s.get("enabledPlugins") or {}).values() if v),
            "mcp_servers": mcp, "claude_md": os.path.isfile(cmd) and os.path.getsize(cmd) > 0, "local_model_processes": procs,
            "excluded": excl, "harness": "machine-god " + HARNESS_VERSION, "cli_version": ver, "extra_models": extra_models(), "bridge_models_trace": _bridge_trace()}


def retina_devices_get():
    """GET /api/retina/devices: what may feed the guest's own Retina (TEXT only), with the approval state per device"""
    r = retina()
    if r is None:
        return 200, {"devices": [], "error": "retina not available"}
    return 200, {"devices": r.list_devices(), "status": r.status()}


RETINA_OFF = (503, {"error": "retina not available"})


def retina_device_post(body):
    """{"id", "approved": bool} -> approve()/revoke()"""
    device_id, approved = body.get("id"), body.get("approved")
    if not isinstance(device_id, str) or not isinstance(approved, bool):
        return 400, {"error": "id (string) and approved (bool) required"}
    r = retina()
    if r is None:
        return RETINA_OFF
    try:
        (r.approve if approved else r.revoke)(device_id)
    except KeyError:
        return 404, {"error": "device not found"}
    return 200, {"devices": r.list_devices(), "status": r.status()}


def retina_register_post(body):
    """{"name", "modality": video|audio} -> a new push device, NOT approved. The token leaves the server exactly once, here; the Retina keeps only its hash."""
    name, modality = body.get("name"), body.get("modality")
    if not isinstance(name, str) or not (1 <= len(name.strip()) <= 40) or re.search(r"[\x00-\x1f\x7f]", name.strip()):
        return 400, {"error": "name must be 1..40 characters without control characters"}
    if modality not in ("video", "audio"):
        return 400, {"error": "modality must be video or audio"}
    r = retina()
    if r is None:
        return RETINA_OFF
    device_id, token = r.register(name.strip(), "push", {"modality": modality})
    return 200, {"id": device_id, "token": token}


def retina_push_post(body):
    """{"id", "token", "text"}: how a feeder delivers TEXT lines. Unknown device, wrong token and blocked device all answer 403 (the Retina decides)."""
    device_id, token, text = body.get("id"), body.get("token"), body.get("text")
    if not isinstance(device_id, str) or not isinstance(token, str) or not isinstance(text, str):
        return 400, {"error": "id, token, text (strings) required"}
    if len(text) > 2000:
        return 400, {"error": "text too long (max 2000 characters)"}
    r = retina()
    if r is None:
        return RETINA_OFF
    try:
        r.push(device_id, token, text)
    except PermissionError as e:
        return 403, {"error": str(e)}
    except ValueError as e:
        return 400, {"error": str(e)}
    return 200, {"ok": True}


def okulus_log_get(q):
    """GET /api/gwt/okulus/log?after=<int, default 0>&limit=<int, default 100, max 300>
    -> {"items": [{"id","ts","relevanz","konfidenz","kurz","warum","modell"}], "last": int}"""
    try:
        after = int(q.get("after", ["0"])[0])
    except ValueError:
        after = 0
    try:
        limit = int(q.get("limit", ["100"])[0])
    except ValueError:
        limit = 100
    limit = max(1, min(limit, 300))
    try:
        ok = gwt_okulus()
    except (ImportError, OSError, sqlite3.Error) as e:
        return 200, {"items": [], "last": 0, "error": "%s: %s" % (type(e).__name__, str(e)[:200])}
    try:
        ok._init()
        c = sqlite3.connect(ok.db_path, timeout=10)
        try:
            if after == 0:
                rows = c.execute("SELECT id, ts, relevanz, konfidenz, kurz, warum, modell FROM okulus_urteil ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
                rows.reverse()
            else:
                rows = c.execute("SELECT id, ts, relevanz, konfidenz, kurz, warum, modell FROM okulus_urteil WHERE id > ? ORDER BY id ASC LIMIT ?", (after, limit)).fetchall()
            items = []
            last = after
            for row in rows:
                last = row[0]
                items.append({"id": row[0], "ts": row[1], "relevanz": row[2], "konfidenz": row[3], "kurz": row[4], "warum": row[5], "modell": row[6]})
            return 200, {"items": items, "last": last}
        finally:
            c.close()
    except sqlite3.Error as e:
        return 200, {"items": [], "last": after, "error": "%s: %s" % (type(e).__name__, str(e)[:200])}


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#06070a"><title>FranKenstein (EntityOS)</title>
<link rel="stylesheet" href="/static/xterm.css"><style>
:root{--bg:#0b0b0d;--surface:#101012;--el:#151518;--line:#28282e;--text:#ececf0;--muted:#a5a5b0;--dim:#7f7f8c;--red:#ef5359;--deep:#a72b32;--wash:#271416}
*{box-sizing:border-box;scrollbar-width:thin;scrollbar-color:var(--line) var(--bg)}html,body{margin:0;height:100%;background:var(--bg);color:var(--text);font:13px "DejaVu Sans Mono","Liberation Mono",Consolas,monospace}
::-webkit-scrollbar{width:10px;height:10px}::-webkit-scrollbar-track,::-webkit-scrollbar-corner{background:var(--bg)}::-webkit-scrollbar-thumb{background:var(--line);border:2px solid var(--bg)}::-webkit-scrollbar-thumb:hover{background:var(--deep)}
::selection{background:var(--deep);color:var(--text)}a{color:var(--red)}a:hover{color:var(--text)}
input,select,textarea:not(.xterm-helper-textarea){font:inherit;color:var(--text);background:var(--surface);border:1px solid var(--line);border-radius:3px;padding:6px 8px;outline:none}
input:focus,select:focus,textarea:not(.xterm-helper-textarea):focus{border-color:var(--red)}input::placeholder,textarea::placeholder{color:var(--dim)}
input[type=checkbox],input[type=radio]{accent-color:var(--red);width:auto;margin:0;padding:0;cursor:pointer}input[type=date]{color-scheme:dark}select{color-scheme:dark}option{background:var(--el);color:var(--text)}
body{display:flex;flex-direction:column;overflow:hidden}
#hd{display:flex;align-items:center;gap:18px;height:52px;padding:0 24px;border-bottom:1px solid var(--line);flex:none;white-space:nowrap;overflow:hidden}
#hd svg{width:26px;height:26px;flex:none}#hd b{font-weight:700;font-size:16px;letter-spacing:1.5px}#hd b i{font-style:normal;font-weight:400;color:var(--muted)}
#hd .sub{font-size:10px;letter-spacing:2px;line-height:1.5;color:var(--muted);border-left:1px solid var(--line);padding-left:14px}
#vc{margin-left:auto;display:flex;align-items:center;gap:14px;flex:none}#vc+#hl{margin-left:0}#vb{display:inline-flex;align-items:center;gap:9px;padding:4px 12px 4px 4px;border:1px solid rgba(200,30,40,.45);border-radius:999px;background:rgba(6,7,10,.74);backdrop-filter:blur(5px);color:var(--muted);font:inherit;font-size:11px;letter-spacing:1.2px;text-transform:uppercase;cursor:pointer;transition:border-color .2s,color .2s}#vb:hover,#vb:focus-visible{border-color:var(--red);color:var(--text);outline:none}#vb[aria-checked=true]{color:#ff8a90;border-color:var(--red)}#vb .toggle-orb{width:1.7rem;height:1.7rem}#vk[disabled]{filter:grayscale(1) brightness(.55);cursor:not-allowed}#vk{width:40px;height:40px;font-size:16px}
#hl{margin-left:auto;color:var(--dim);font-size:12px;overflow:hidden;text-overflow:ellipsis}#msg{color:var(--red);font-size:12px;overflow:hidden;text-overflow:ellipsis}
#bar{display:flex;align-items:stretch;gap:26px;height:44px;padding:0 24px;border-bottom:1px solid var(--line);flex:none;overflow-x:auto;white-space:nowrap}
.tab{display:flex;align-items:center;cursor:pointer;color:var(--muted);border-bottom:2px solid transparent;padding-top:2px}.tab:focus-visible{outline:2px solid #ff2d37;outline-offset:-3px}.tab:hover{color:var(--text)}
.tab.on{color:var(--text);border-bottom-color:var(--red)}.tab.on::before{content:">_";color:var(--red);margin-right:9px;font-weight:700}
button{font:inherit;color:var(--text);background:var(--surface);border:1px solid var(--line);border-radius:3px;cursor:pointer;padding:5px 10px}button:hover{border-color:var(--deep)}button:focus-visible{outline:1px solid var(--red)}button:disabled{opacity:.45;cursor:not-allowed}
#sb{margin-left:auto;align-self:center}#re{align-self:center;border-color:var(--deep);background:var(--wash)}
#main{flex:1;display:flex;min-height:0}#panes{flex:1;position:relative;min-width:0;margin:10px 8px 8px 24px;}#main{flex:1;display:flex;min-height:0}
.pane{position:absolute;inset:0;display:none}.pane.on{display:block}.pane.page{overflow:auto;padding:12px}.pane.page>*{max-width:880px}#p-stream.page>*{max-width:none}
.disc{position:absolute;top:10px;right:16px;z-index:20;padding:3px 10px;border:1px solid var(--deep);background:var(--wash);color:var(--red);font-size:12px;line-height:1.5;cursor:pointer;user-select:none;white-space:nowrap}.disc:hover{border-color:var(--red)}
#side{width:256px;flex:none;border-left:1px solid var(--line);padding:16px 20px;overflow:auto;display:flex;flex-direction:column;gap:8px}body.ns #side{display:none}
.term-sec{border:1px solid var(--line);padding:10px 12px;margin:10px 0;background:var(--surface)}
.term-sec h3::before,.page-h::before{content:">_ ";font-weight:700}
.term-sec h3,.page-h{margin:0 0 8px;color:var(--red);font-weight:400;text-transform:uppercase;font-size:12px;letter-spacing:1px}.page-h{margin:2px 0 10px}
.term-in{display:block;width:100%;box-sizing:border-box;background:var(--surface);color:var(--text);border:1px solid var(--line);border-radius:3px;padding:6px 8px;font:inherit;outline:none;margin:6px 0}
.term-in:focus{border-color:var(--red)}
.term-btn{background:var(--surface);color:var(--text);border:1px solid var(--line);border-radius:3px;padding:6px 12px;font:inherit;cursor:pointer}
.term-btn:hover{border-color:var(--deep)}a.term-btn{display:inline-block;text-decoration:none;color:var(--text)}
.term-btn:focus{outline:1px solid var(--red)}
.term-msg{margin-top:8px;font-size:12px;color:var(--muted)}
.term-msg.ok{color:#9be0a8}
.term-msg.err{color:var(--red)}
.term-note{margin-top:8px;font-size:11px;color:var(--dim);line-height:1.5}
#p-stream.on{display:flex;flex-direction:column}
.stream-head{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.stream-head .mode{font-size:12px;color:var(--muted);white-space:pre}
.stream-log{flex:1;min-height:0;overflow:auto;margin-top:8px;border:1px solid var(--line);background:var(--surface);padding:8px 10px;font-size:12px;line-height:1.5}
.stream-line{display:flex;gap:10px;padding:1px 0}.stream-line.dim{color:var(--muted)}
.stream-time{color:var(--dim);flex:none}
.stream-kind{flex:none;width:22ch;overflow:hidden;color:var(--red);font-weight:700}.stream-line.dim .stream-kind{color:var(--dim);font-weight:400}
.stream-text{flex:1;white-space:pre-wrap;word-break:break-word}
.stream-empty{color:var(--muted)}
.set-nav{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.set-nav .term-note{margin:0}
.set-row{display:flex;gap:12px;align-items:baseline;padding:4px 0}.set-row .term-btn{flex:none;min-width:12ch;text-align:left}.set-row .term-note{margin:0}
.fld{display:grid;grid-template-columns:15ch minmax(0,1fr);gap:4px 12px;align-items:center;margin:6px 0}.fld>label{color:var(--muted)}.fld .term-in{margin:0}.fld .term-note{grid-column:2;margin:0}
textarea.term-in{min-height:8em;resize:vertical;line-height:1.5}
.chk-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(18ch,1fr));gap:2px 12px}
.chk{display:flex;gap:10px;align-items:center;padding:4px 0;cursor:pointer;color:var(--muted)}.chk:hover,.chk.on{color:var(--text)}.chk>span:first-of-type{flex:1}
.chk.locked{cursor:default;color:var(--dim)}.chk.locked .lk{flex:none;color:var(--dim)}
.tag{flex:none;font-size:10px;line-height:1.6;letter-spacing:.5px;border:1px solid var(--line);border-radius:3px;padding:0 6px;color:var(--dim);white-space:nowrap}
.tag.enf{color:#9be0a8;border-color:#2c5a37}.tag.rec{color:var(--muted);border-style:dashed}
.sec-foot{display:flex;gap:12px;align-items:center;margin-top:8px}.sec-foot .term-msg{margin:0}.side-note{margin-left:8px;color:var(--muted)}
.dev-group{display:block;color:var(--red);font-size:11px;letter-spacing:1px;margin-top:12px}
.dev-line{display:flex;gap:10px;padding:3px 0;cursor:pointer;color:var(--muted)}.dev-line:hover,.dev-line.on{color:var(--text)}
.dev-cb{flex:none;color:var(--dim)}.dev-line.on .dev-cb{color:#9be0a8}.dev-name{flex:1}.dev-meta{color:var(--dim);font-size:11px;white-space:pre}
.dev-form{display:flex;gap:8px;align-items:center;margin-top:14px;padding-top:10px;border-top:1px solid var(--line)}.dev-form .dev-group{margin:0}.dev-form .term-in{width:auto;margin:0}#dev-name{flex:1}
.dev-token{display:none;margin-top:8px;padding:8px;border:1px solid var(--deep);background:var(--wash);word-break:break-all;user-select:all}
#okulus-log{max-height:340px}.oku-score{flex:none;color:var(--red);white-space:pre}.oku-why{color:var(--muted);padding:0 0 4px 9ch;white-space:pre-wrap}
#side h5{margin:10px 0 4px;font-size:11px;font-weight:400;letter-spacing:3px;color:var(--muted)}#side .hint{color:var(--dim);font-size:11px;margin-bottom:4px}
#cn{display:flex;flex-direction:column;gap:8px}
.pill{display:flex;align-items:center;justify-content:space-between;gap:8px;cursor:pointer;color:var(--text);padding:5px 0}.pill:hover{color:var(--red)}
.pill .ps,#epq{font-size:11px;border:1px solid var(--line);border-radius:3px;padding:2px 7px;color:var(--dim)}.pill.on .ps{color:#9be0a8;border-color:#2c5a37}
.pill.none .ps{border-style:dashed}#epq{display:block;cursor:default;color:var(--muted)}
#mb,#au{display:block;width:100%;text-align:left;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#side .motto{margin-top:auto;color:var(--dim);font-size:12px;line-height:1.6;border-top:1px solid var(--line);padding-top:12px}#side .motto::first-line{color:var(--red)}
#mp{position:absolute;top:104px;right:264px;width:min(560px,90%);background:var(--el);border:1px solid var(--deep);border-radius:3px;z-index:9;display:none;padding:8px}
body.ns #mp{right:8px}#mp h4{margin:8px 0 3px;color:var(--red);font-weight:400}#mp .n{color:var(--dim);font-size:12px;margin-bottom:3px}
#mp .m{display:block;width:100%;text-align:left;margin:2px 0;padding:4px 8px}#mp .m.cur{background:var(--deep)}#mp .m.dis{opacity:.4;cursor:not-allowed}#mp .m:focus{outline:1px solid var(--red)}
#mq{width:100%;box-sizing:border-box;background:var(--bg);color:var(--text);border:1px solid var(--line);border-radius:3px;padding:6px 8px;font:inherit;outline:none}#mq:focus{border-color:var(--red)}
#ml{max-height:56vh;overflow:auto;margin-top:4px}#mp .n.w{color:var(--text);background:var(--wash);border-left:2px solid var(--red);padding:5px 8px;margin:6px 0}#mp .ap{margin-left:6px}#mp .tg{display:block;margin:8px 0 2px;color:var(--muted)}
#p-roles .rt .rm{color:var(--muted)}#p-roles .rt .rb{margin-top:8px}#p-roles .rc{max-width:760px}
#p-roles .rn{color:var(--dim);font-size:12px;margin:2px 0}#p-roles .rm{color:var(--text);margin:4px 0}
#p-roles .rok{color:#9be0a8}#p-roles .rbad{color:var(--red)}#p-roles .rrow{margin:6px 0}#p-roles .rb{margin-right:6px}
#bm{position:fixed;z-index:50;background:var(--el);border:1px solid var(--deep);border-radius:3px;padding:4px}#bm button{display:block;width:100%;text-align:left;background:none;border:0;color:var(--text);padding:5px 12px;cursor:pointer;font:inherit}#bm button:hover{background:var(--wash);color:var(--red)}
.busy-indicator{display:inline-block;width:16px;height:16px;background:url("/assets/loader-ring.svg") center/contain no-repeat}

.stream-line.bub{display:block;position:relative;margin:6px 0;padding:7px 10px 7px 12px;border:1px solid var(--line);border-left:3px solid var(--red);border-radius:6px;background:var(--wash);animation:bubin .35s ease-out}
.stream-line.bub.dim{border-left-color:var(--dim)}
.stream-line.bub .bh{display:flex;gap:8px;align-items:center;font-size:11px;color:var(--dim)}
.stream-line.bub .bh .av{width:8px;height:8px;border-radius:50%;background:var(--red);box-shadow:0 0 6px var(--red)}.stream-line.bub.dim .av{background:var(--dim);box-shadow:none}
.stream-line.bub .bh .stream-kind{width:auto;max-width:24ch}
.stream-line.bub .bh button{margin-left:auto;background:none;border:0;color:var(--dim);cursor:pointer;font:inherit}.stream-line.bub .bh button:hover,.stream-line.bub .bh button:focus-visible{color:var(--red)}
.stream-line.bub .stream-text{display:block;margin-top:3px}.stream-line.bub .stream-text.clip{display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.stream-line.bub .more{background:none;border:0;color:var(--red);cursor:pointer;font:inherit;font-size:11px;padding:2px 0}
@keyframes bubin{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
.tab:focus-visible,#cp input:focus-visible,#cp li:focus-visible,button:focus-visible{outline:2px solid var(--red);outline-offset:2px}
#cp{position:fixed;inset:0;z-index:90;background:rgba(0,0,0,.6);display:none;align-items:flex-start;justify-content:center;padding-top:12vh}#cp.on{display:flex}
#cp .box{width:min(560px,92vw);background:var(--el);border:1px solid var(--deep);border-radius:6px;box-shadow:0 0 30px rgba(200,30,40,.25);animation:bubin .2s ease-out}
#cp input{width:100%;box-sizing:border-box;background:var(--surface);border:0;border-bottom:1px solid var(--deep);color:var(--text);padding:12px 14px;font:inherit}
#cp ul{list-style:none;margin:0;padding:4px;max-height:50vh;overflow:auto}#cp li{display:flex;justify-content:space-between;padding:8px 10px;cursor:pointer;border-radius:4px;color:var(--text)}#cp li.sel,#cp li:hover{background:var(--wash);color:var(--red)}#cp li kbd{color:var(--dim);font-size:11px}
@media(prefers-reduced-motion:reduce){.stream-line.bub,#cp .box{animation:none}}

/* ===== v3 shell: hero header, tab bar, HUD side panel, console frame (one coherent block) ===== */
:root{--bg:#07080a;--surface:#0d0f12;--el:#12151a;--line:#1f232a;--text:#f0f1f4;--muted:#aab0ba;--dim:#8a909c;--red:#ff4d55;--deep:#a3202a;--wash:#1a0d10;--ok:#4fdc8a;--glow:0 0 22px rgba(200,30,40,.35)}
html,body{background:var(--bg)}
body{font-size:13px;line-height:1.45}
#hd{position:relative;isolation:isolate;display:flex;align-items:center;gap:16px;height:112px;padding:0 28px;background:#06070a;border-bottom:1px solid var(--deep);overflow:hidden;flex:none}
#hdbg{position:absolute;inset:-3% -2%;z-index:-3;background:url(/assets/hero-banner-v2.svg) no-repeat 74% 50%/cover;animation:hdpan 28s ease-in-out infinite alternate;will-change:transform;translate:var(--px,0) var(--py,0);transition:translate .4s ease-out}
@keyframes hdpan{from{transform:scale(1.02) translateX(0)}to{transform:scale(1.07) translateX(-1.6%)}}
#hd::before{content:"";position:absolute;inset:0;z-index:-1;pointer-events:none;background:linear-gradient(90deg,#06070a 0,rgba(6,7,10,.92) 26%,rgba(6,7,10,.35) 52%,rgba(6,7,10,0) 78%)}
#hd::after{content:"";position:absolute;left:0;right:0;bottom:0;height:1px;z-index:1;pointer-events:none;background:linear-gradient(90deg,transparent 0,var(--mg-hot,#ff2d37) 50%,transparent 100%) 0 0/60% 100% no-repeat;animation:hdline 6s linear infinite}
@keyframes hdline{from{background-position:-60% 0}to{background-position:160% 0}}
#hd canvas{position:absolute;inset:0;width:100%;height:100%;z-index:-1;pointer-events:none}
#hd>img{width:52px;height:52px;flex:none;filter:drop-shadow(0 0 10px rgba(255,45,55,.55));animation:logoglow 4.8s ease-in-out infinite}
@keyframes logoglow{0%,100%{filter:drop-shadow(0 0 7px rgba(255,45,55,.4))}50%{filter:drop-shadow(0 0 16px rgba(255,45,55,.85))}}
#hd .ttl{min-width:0}
#hd .ttl b{display:block;font-size:30px;line-height:1.1;letter-spacing:5px;font-weight:700;background:linear-gradient(100deg,#fff 0,#fff 34%,#ff2d37 46%,#fff 58%,#c9ccd2 100%) 100% 0/320% 100%;-webkit-background-clip:text;background-clip:text;color:transparent;animation:ttlsweep 11s ease-in-out infinite;filter:drop-shadow(0 0 14px rgba(200,30,40,.45))}
#hd .ttl b i{color:transparent;font-weight:400}
@keyframes ttlsweep{0%,55%{background-position:100% 0}85%,100%{background-position:0 0}}
#hd .ttl .sub{border:0;padding:0;margin-top:6px;color:var(--red);font-size:11px;letter-spacing:3.4px}
#msg{color:var(--red);font-size:12px;overflow:hidden;text-overflow:ellipsis;max-width:34ch}
#hl{margin-left:auto;display:inline-flex;align-items:center;gap:9px;padding:6px 13px;border:1px solid rgba(200,30,40,.55);background:rgba(6,7,10,.74);backdrop-filter:blur(5px);color:var(--muted);font-size:11px;letter-spacing:1.4px;text-transform:uppercase;clip-path:polygon(0 7px,7px 0,100% 0,100% calc(100% - 7px),calc(100% - 7px) 100%,0 100%);overflow:visible}
#hl::before{content:"";width:8px;height:8px;border-radius:50%;background:var(--dim)}
#hl.ok::before{background:var(--ok);box-shadow:0 0 9px var(--ok);animation:orbp 3.4s ease-in-out infinite}#hl.bad::before{background:var(--mg-hot,#ff2d37);box-shadow:0 0 9px #ff2d37}
@keyframes orbp{0%,100%{opacity:.6;transform:scale(.85)}50%{opacity:1;transform:scale(1)}}
#bar{display:flex;align-items:center;gap:10px;height:50px;padding:0 20px 0 12px;background:linear-gradient(180deg,#0e1014,#0a0b0e);border-bottom:1px solid var(--line);flex:none;position:relative;z-index:5;overflow:visible;white-space:nowrap}
#bar .tab-wrap{display:flex;gap:2px;flex:1 1 auto;min-width:0;height:100%;overflow-x:auto;overflow-y:hidden;scrollbar-width:none}
#bar .tab-wrap::-webkit-scrollbar{display:none}
.tab{flex:none;display:flex;align-items:center;gap:9px;height:100%;padding:0 15px;color:var(--muted);font-size:12px;letter-spacing:1.3px;text-transform:uppercase;cursor:pointer;border:0;position:relative;user-select:none;transition:color .2s,background .2s}
.tab::before{content:"◆";color:var(--dim);font-size:13px;transition:color .2s,text-shadow .2s}
.tab:hover{color:var(--text);background:rgba(200,30,40,.07)}
.tab.on{color:var(--text);background:linear-gradient(180deg,rgba(200,30,40,.0),rgba(200,30,40,.13))}.tab.on::before{color:var(--mg-hot,#ff2d37);text-shadow:0 0 8px rgba(255,45,55,.7)}
.tab[data-t=mg]::before{content:">_"}.tab[data-t=omni]::before{content:"◈"}.tab[data-t=roles]::before{content:"⌁"}.tab[data-t=stream]::before{content:"≋"}.tab[data-t=search]::before{content:"⌕"}.tab[data-t=settings]::before{content:"⚙"}.tab[data-t=chrome]::before{content:"◎"}.tab[data-t=browser]::before{content:"◫"}
.tab.tab-underline{padding-bottom:0}
.tab.tab-underline::after{left:10px;right:10px;height:2px;box-shadow:0 0 10px var(--mg-red,#c81e28)}
#bar button{min-height:34px;padding:.5em 1.05em;font-size:.68rem;letter-spacing:.12em;flex:none}
#sb{margin-left:0;align-self:center}#ssb,#sb{--cut:polygon(0 7px,7px 0,100% 0,100% calc(100% - 7px),calc(100% - 7px) 100%,0 100%)}
#re{align-self:center;border:0;background:transparent}
#main{flex:1;display:flex;min-height:0;background:radial-gradient(ellipse at 50% 0,rgba(200,30,40,.05),transparent 60%),var(--bg)}
#panes{flex:1;position:relative;min-width:0;margin:12px 12px 12px 20px}
.pane#p-mg{border:1px solid var(--line);border-radius:8px;background:#050608;overflow:hidden;box-shadow:0 0 0 1px rgba(200,30,40,.07),0 14px 44px rgba(0,0,0,.6);flex-direction:column}
.pane#p-mg.on{display:flex}
#panes{container-type:size}
@media(min-width:801px){.pane#p-mg{inset:auto;left:50%;top:0;transform:translateX(-50%);width:min(100cqw,calc(100cqh*16/9));height:min(100cqh,calc(100cqw*9/16))}}
#mgt{flex:1;min-height:0;position:relative;overflow:hidden}
#fcards{position:absolute;right:16px;bottom:12px;display:flex;flex-direction:column;gap:8px;z-index:20;max-width:300px}
#fcards .fc{display:flex;gap:10px;align-items:center;background:#171b25;border:1px solid #2a3042;border-radius:10px;padding:6px 8px;cursor:pointer;box-shadow:0 4px 14px #0008}
#fcards .fc:hover{border-color:#7c8cff}#fcards .fc img{width:48px;height:48px;object-fit:cover;border-radius:6px;background:#0c0f16}
#fcards .fc b{display:block;font:600 13px system-ui,sans-serif;color:#e6e9f2;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:190px}
#fcards .fc span{font:12px system-ui,sans-serif;color:#8b93aa}#fcards .fc i{font-style:normal;color:#8b93aa;padding:0 4px}
#mgt .xterm{height:100%;padding:8px 6px 6px 14px}
#mgt .xterm-viewport{background:transparent!important}
#qs{display:flex;align-items:center;gap:8px;flex:none;padding:9px 12px;border-bottom:1px solid var(--line);background:linear-gradient(180deg,#0e1014,#0a0b0e);overflow-x:auto;scrollbar-width:none}
#qs::-webkit-scrollbar{display:none}
#qs .ql{flex:none;color:var(--dim);font-size:10.5px;letter-spacing:2.4px;text-transform:uppercase;margin-right:4px}
#qs .chip{flex:none;display:inline-flex;align-items:center;gap:8px;padding:6px 12px;border:1px solid var(--line);border-radius:999px;background:var(--surface);color:var(--muted);font-size:12px;cursor:pointer;transition:border-color .2s,color .2s,transform .2s,box-shadow .2s}
#qs .chip i{font-style:normal;color:var(--mg-red,#c81e28);font-weight:700}
#qs .chip:hover,#qs .chip:focus-visible{border-color:var(--mg-red,#c81e28);color:var(--text);transform:translateY(-1px);box-shadow:0 4px 16px rgba(200,30,40,.22)}
#qs .chip kbd{font:inherit;font-size:10px;color:var(--dim);border:1px solid var(--line);border-radius:3px;padding:0 4px}
#qs .qx{margin-left:auto;flex:none;border:0;background:none;color:var(--dim);padding:4px 8px;cursor:pointer}#qs .qx:hover{color:var(--red)}
body.noqs #qs{display:none}
.disc{top:56px}
#side{width:276px;flex:none;border-left:1px solid var(--line);padding:18px 16px;gap:10px;background:linear-gradient(180deg,#0b0d10,#08090b);overflow:auto}
#side h5{display:flex;align-items:center;gap:10px;margin:8px 0 2px;font-size:10.5px;font-weight:400;letter-spacing:3px;color:var(--muted)}
#side h5::after{content:"";flex:1;height:1px;background:linear-gradient(90deg,var(--deep),transparent)}
#side .hint{color:var(--dim);font-size:11px;margin:0 0 2px}
#cn{padding:8px 14px;gap:2px;background-color:var(--surface)}
.pill{padding:8px 0;border-bottom:1px solid rgba(255,255,255,.04)}.pill:last-child{border-bottom:0}
.pill .ps{font-size:10.5px;letter-spacing:.8px;text-transform:uppercase}
#epq{padding:8px 12px;font-size:11px;background-color:var(--surface);border-radius:0;color:var(--muted)}
#mb,#au{padding:9px 12px;background-color:var(--surface);border-radius:0;color:var(--text);font-size:12px;text-align:left}
#mb:hover,#au:hover{border-color:var(--mg-red,#c81e28);background-color:var(--wash)}
#side .motto{margin-top:auto;padding-top:14px;color:var(--dim);font-size:12px;line-height:1.7;border-top:1px solid var(--line)}
.pane.page{padding:18px 20px}.pane.page>*{max-width:920px}#p-stream.page>*{max-width:none}
.page-h{font-size:13px;letter-spacing:2px;margin:0 0 14px}
.term-sec{border-radius:0;padding:14px 16px;margin:14px 0;background:var(--surface);border:1px solid var(--line);position:relative}
.term-btn,#side button,.stream-head button{border-radius:3px;transition:border-color .2s,background .2s,transform .15s}.term-btn:hover{background:var(--wash)}.term-btn:active{transform:translateY(1px)}
.stream-log{border-radius:8px;background:#06070a;padding:10px 14px}
body .stream-line.bub{margin:9px 0;padding:11px 15px 12px 16px;border-radius:12px 12px 12px 3px;border:1px solid #20242b;border-left:3px solid var(--red);background-color:#0c0e12;line-height:1.65;box-shadow:0 8px 20px -10px rgba(0,0,0,.8),inset 0 1px 0 rgba(255,255,255,.04);transition:border-color .2s,transform .2s}
body .stream-line.bub:hover{border-color:#3a1c20;border-left-color:var(--red);transform:translateX(2px)}
body .stream-line.bub.dim{background-color:#0a0c0f;border-left-color:#3a3f48}
body .stream-line.bub .bh{font-size:10.5px;letter-spacing:.1em;text-transform:uppercase}
body .stream-line.bub .bh .stream-kind{color:#ff8a90;font-weight:600}body .stream-line.bub.dim .bh .stream-kind{color:var(--muted)}
body .stream-line.bub .bh .av{animation:orbp 3.4s ease-in-out infinite}
body .stream-line.bub .stream-text{margin-top:6px;color:#dfe2e8;font-size:12.5px}
body .stream-line.bub .more{letter-spacing:.06em;margin-top:2px}body .stream-line.bub .more:hover{text-decoration:underline}
body .stream-log{padding:8px 16px 14px}
@media(prefers-reduced-motion:reduce){body .stream-line.bub .bh .av{animation:none}body .stream-line.bub:hover{transform:none}}
#mp{top:112px;right:290px}
#ssp{top:112px}
@media(max-width:1100px){#hd .ttl b{font-size:26px;letter-spacing:4px}#side{width:244px}#bar .tab{padding:0 11px;letter-spacing:1px}}
@media(max-width:900px){#side,body.ns #side{display:none;position:absolute;right:0;top:162px;bottom:0;width:min(300px,86vw);z-index:8;box-shadow:-16px 0 40px rgba(0,0,0,.6)}body.so #side{display:flex}#panes{margin:8px 8px 8px 8px}#mp{right:8px;top:162px}#ssp{top:162px}}
@media(max-width:800px){#hd{height:92px;padding:0 14px;gap:11px}#hd>img{width:40px;height:40px}#hd .ttl b{font-size:21px;letter-spacing:3px}#hd .ttl .sub{font-size:9px;letter-spacing:2.2px;margin-top:4px}#hl{padding:5px 9px;font-size:10px}#bar{height:46px;padding:0 10px 0 4px;gap:6px}#bar .tab{padding:0 10px;font-size:11px}#bar button{padding:.45em .7em;letter-spacing:.06em}#ssb{display:none}#qs{padding:7px 8px}#side,body.ns #side{top:138px}#mp,#ssp{top:138px}}
#bar .tab-wrap{-webkit-mask-image:linear-gradient(90deg,#000 calc(100% - 30px),transparent);mask-image:linear-gradient(90deg,#000 calc(100% - 30px),transparent)}
#qs .qx{position:sticky;right:0;z-index:2;padding:6px 8px 6px 22px;background:linear-gradient(90deg,transparent,#0a0b0e 40%)}
@media(max-width:1100px){#bar{gap:6px;padding-right:12px}#bar .tab{padding:0 9px;font-size:11px;letter-spacing:.8px;gap:6px}#bar button{padding:.45em .7em;letter-spacing:.06em;font-size:.64rem}#ssb{display:none}}
@media(max-width:800px){#vc{gap:8px}#vk{width:34px;height:34px;font-size:14px}#vbt{display:none}#vb{padding:4px}}
@media(max-width:480px){#cb{display:none}#vc{margin-left:auto}#hd .ttl .sub{display:none}#hd{height:80px}#hl{font-size:0;gap:0;padding:8px}#hl::before{width:10px;height:10px}#bar .tab::before{display:none}#bar #sb{display:none}#msg{display:none}#side,body.ns #side{top:126px}#mp,#ssp{top:126px}#qs .ql{display:none}}
@property --ang{syntax:"<angle>";inherits:false;initial-value:0deg}
.pane#p-mg::after{content:"";position:absolute;inset:0;border-radius:8px;padding:1px;pointer-events:none;z-index:3;background:conic-gradient(from var(--ang),transparent 0 72%,rgba(255,45,55,.85) 88%,transparent 100%);-webkit-mask:linear-gradient(#000 0 0) content-box,linear-gradient(#000 0 0);-webkit-mask-composite:xor;mask-composite:exclude;animation:angspin 8s linear infinite}
@keyframes angspin{to{--ang:360deg}}
.pane.on{animation:panein .38s cubic-bezier(.2,.74,.24,1)}
@keyframes panein{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}
@media(min-width:801px){.pane#p-mg.on{animation:none}}
#main::before{content:"";position:absolute;inset:0;pointer-events:none;z-index:0;background:radial-gradient(40% 50% at 18% 30%,rgba(200,30,40,.07),transparent 70%),radial-gradient(35% 45% at 82% 70%,rgba(200,30,40,.06),transparent 70%);animation:aurora 22s ease-in-out infinite alternate}
@keyframes aurora{from{transform:translate3d(-2%,0,0) scale(1)}to{transform:translate3d(3%,-2%,0) scale(1.08)}}
#main{position:relative}#panes,#side{position:relative;z-index:1}#panes{position:relative}
.tab{animation:mgrise .6s cubic-bezier(.2,.74,.24,1) both}.tab:nth-child(2){animation-delay:.07s}.tab:nth-child(3){animation-delay:.14s}.tab:nth-child(4){animation-delay:.21s}.tab:nth-child(5){animation-delay:.28s}.tab:nth-child(6){animation-delay:.35s}.tab:nth-child(7){animation-delay:.42s}
#hd .ttl,#hl{animation:mgrise .9s cubic-bezier(.2,.74,.24,1) .1s both}
@keyframes mgrise{from{opacity:0;transform:translateY(12px)}to{opacity:1;transform:none}}
.term-sec,.stream-line.bub{background-image:radial-gradient(240px circle at var(--sx,-999px) var(--sy,-999px),rgba(255,45,55,.11),transparent 70%)}
@media(prefers-reduced-motion:reduce){.pane#p-mg::after,#main::before,.tab,#hd .ttl,#hl,.pane.on{animation:none!important}#hdbg{translate:none}}
@media(prefers-reduced-motion:reduce){#hdbg,#hd::after,#hd>img,#hd .ttl b,#hl::before{animation:none!important}#qs .chip{transition:none}}
@media(min-width:481px) and (max-width:900px){#bar{flex-wrap:wrap;height:auto;row-gap:4px;padding:0 10px 8px}#bar .tab-wrap{order:-1;flex:1 1 100%;height:44px}#bar button{margin:0}#bar #sb{margin-left:auto}#mp,#ssp{top:208px;right:8px}}
@media(max-width:900px){body #side,body.ns #side{position:absolute;top:0;bottom:0;right:0}}
@media(max-width:1100px){body #bar #ssb{display:none}}
@media(max-width:480px){body #bar #cb,body #bar #sb{display:none}body #hd .ttl b{font-size:17px;letter-spacing:2px}body #hd{gap:8px}body #hd>img{width:34px;height:34px}body #vc{gap:6px}body #vk{width:30px;height:30px;font-size:12px}body #vb .toggle-orb{width:1.4rem;height:1.4rem}body #vb{padding:3px}body #bar #re{padding:.4em .6em}}
.stream-filters{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}.stream-filters .sf{padding:.3em .8em;min-height:28px;font-size:.66rem}.stream-filters .sf[aria-pressed=true]{border-color:var(--red);color:var(--text)}
#stream-q{margin-left:auto;min-width:160px;padding:6px 10px;border:1px solid var(--line);background:var(--surface);color:var(--text);font:inherit;font-size:12px}
.stream-none{color:var(--muted);padding:14px 4px}.stream-line[hidden]{display:none!important}
#time-pill{position:fixed;right:16px;bottom:16px;z-index:100;background:var(--surface);border:1px solid var(--line);border-radius:6px;padding:10px 12px;min-width:220px;box-shadow:0 8px 24px rgba(0,0,0,.6);font:inherit;display:none}
#time-pill.on{display:block}
#time-pill .big{font-size:18px;font-weight:700;color:var(--text);line-height:1.2}
#time-pill .detail{font-size:11px;color:var(--muted);margin-top:4px;line-height:1.4}
#time-pill .rev{font-size:11px;color:var(--dim);margin-top:2px}
#time-pill .bar{height:3px;background:var(--line);border-radius:2px;margin-top:6px;overflow:hidden}
#time-pill .bar>i{display:block;height:100%;background:var(--red);transition:width .2s}
#time-pill .overrun{font-size:11px;color:#ffb340;margin-top:4px}
#time-pill .done{font-size:13px;color:var(--ok);margin-top:4px}
.tab .ub{font-style:normal;margin-left:8px;padding:0 6px;background:var(--mg-hot,#ff2d37);color:#000;font-size:11px;font-weight:700;line-height:17px;letter-spacing:0}
</style><script>try{localStorage.removeItem("mgd.session")}catch(e){}</script><link rel="stylesheet" href="/assets/ui4.css"><link rel="stylesheet" href="/assets/media.css"><link rel="stylesheet" href="/assets/studio.css"><link rel="stylesheet" href="/assets/logins.css"><script defer src="/assets/media.js"></script><script defer src="/assets/studio.js"></script><script defer src="/assets/logins.js"></script><script defer src="/assets/dissolve.js"></script><script defer src="/assets/ui4.js"></script><script defer src="/assets/fname.js"></script></head><body><div id="top"><div id="hd"><div class="ttl"><b>FRAN<i>KENSTEIN</i></b><div class="trow"><div class="sub">THE MACHINE G.O.D. · ENTITYOS</div><button id="fname" type="button" hidden></button></div></div><span id="msg" role="status" aria-live="polite"></span><div id="vc" role="group" aria-label="Live voice"><button id="vk" class="knob live" type="button" aria-pressed="false" aria-label="Start live voice" title="Start live voice">&#127908;</button><button id="vb" type="button" role="switch" aria-checked="false" aria-label="Block live voice" title="Block live voice: while on, nothing listens or speaks"><i class="toggle-orb" aria-hidden="true"></i><span id="vbt">Voice allowed</span></button></div><span id="hl" title="live from /health">…</span></div>
<div id="bar"><div class="tab-wrap" role="tablist"><div class="tab on" data-t="mg" data-i="&gt;_">Console</div><div class="tab" data-t="search" data-i="&#8981;">Search</div><div class="tab" data-t="omni" data-i="&#9672;">Omni Brain</div><div class="tab" data-t="roles" data-i="&#8268;">Free API</div><div class="tab" data-t="stream" data-i="&#8779;">Stream</div><div class="tab" data-t="settings" data-i="&#9881;">Settings</div></div>
<button id="cb" type="button" title="Open the agent's own Chrome window on your desktop">My Chrome</button><button id="sb" title="Connections: ChatGPT, Grok, GitHub, EPQ">Connections</button><button id="re" title="Reconnect the console">Reconnect</button></div></div><div id="mp"><input id="mq" type="text" placeholder="Search models…" autocomplete="off" spellcheck="false"><div id="mi"></div><div id="ml"></div></div>
<div id="main"><div id="panes"><div class="pane on" id="p-mg"><div id="tbar" role="toolbar" aria-label="Console tools"><button id="tnew" type="button" title="Start a fresh console session">New</button><button id="mb" title="Choose the model">model: …</button><button id="au" title="How the console gets its model: Omni Brain or the CLI login">auth: …</button><button id="qt" title="Subscription limits (hyperbrain mode)">limits: …</button><span class="sp"></span><button id="tcmd" type="button" title="Commands, sessions, models, shortcuts (Ctrl+K)">Commands <span class="kbd">Ctrl K</span></button><button id="tmedia" type="button" title="Screenshots, charts and diagrams Machine God produced">Media <span class="bd">0</span></button><button id="tfs" type="button" title="Focus mode: hide the top bar (F11 in the console)">Focus</button></div><div id="mgt"></div><div id="sbar" class="bad"><span class="dot"></span><span id="sst">Connecting…</span><span class="sp"></span><span class="hint"><span class="kbd">Ctrl K</span> commands · <span class="kbd">Alt 1-7</span> tabs · <span class="kbd">F11</span> focus</span></div></div><div class="pane page" id="p-roles"></div><div class="pane page" id="p-stream"></div><div class="pane" id="p-search"><iframe id="osf" title="OmniSearch" style="border:0;width:100%;height:100%;background:var(--bg)"></iframe></div><div class="pane" id="p-omni"><iframe id="omf" title="API-OMNI-BRAIN" style="border:0;width:100%;height:100%;background:var(--bg)"></iframe></div><div class="pane page" id="p-settings"></div></div>
<aside id="side"><h5>Connections</h5><div class="hint">live state, click a switch to turn it on or off</div><div id="cn" class="card-hud"></div><div class="qlinks" id="ql"></div><h5>State</h5><span id="epq" class="card-hud none" title="EPQ">EPQ: …</span>
<div class="motto">Measure first.<br>Then believe.</div><div id="time-pill" title="Countdown = Machine God's own learned guess of how long this reply takes. It updates live as it works (tool calls, overrun) and gets more accurate over time. It is an estimate, not a deadline."></div></aside></div><div id="toast" role="status" aria-live="polite"></div>
<script src="/static/xterm.js"></script><script src="/static/addon-fit.js"></script><script>
const J=(u,o)=>fetch(u,o).then(r=>r.json());
const msg=t=>{document.getElementById("msg").textContent=t;setTimeout(()=>{document.getElementById("msg").textContent=""},9000)};
let MD=null,MQ="",MALL=false,MRUN=null;
const mpOpen=()=>document.getElementById("mp").style.display=="block";
function el(t,c,x){const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e}
async function loadModels(){const [d,a]=await Promise.all([J("/api/models"),J("/api/auth")]);MD=d;MD.auth=a.effective;if(MRUN===null)MRUN=d.current;
 document.getElementById("mb").textContent="model: "+d.current+(MD.auth=="subscription"?" (omni only)":MD.auth=="hyperbrain"?" (hyperbrain)":d.current!=MRUN?" (after restart)":"");if(mpOpen())renderModels()}
function renderModels(){if(!MD)return;const mi=document.getElementById("mi"),ml=document.getElementById("ml");mi.textContent="";ml.textContent="";
 if(MD.auth=="subscription")mi.appendChild(el("div","n w","Auth is subscription: the Claude login chooses the model, use /model in the console. This list applies in omni mode."));
 if(!MD.ok)mi.appendChild(el("div","n","omnipool catalog unreachable: "+(MD.error||"")));
 if(MD.current!=MRUN&&MD.auth!="subscription"){const d=el("div","n w","Model "+MD.current+" applies to a new session. ");const b=el("button","ap","Restart console now");b.onclick=restartConsole;d.appendChild(b);mi.appendChild(d)}
 const q=MQ.toLowerCase();let off=0,hit=0;
 MD.groups.forEach(g=>{off+=g.models.filter(m=>!m.usable).length;const ms=g.models.filter(m=>(MALL||m.usable)&&m.id.toLowerCase().includes(q));if(!ms.length)return;hit+=ms.length;
  ml.appendChild(el("h4","",g.group+" ("+ms.length+")"));if(g.note)ml.appendChild(el("div","n",g.note));
  ms.forEach(m=>{const b=el("button","m"+(m.id==MD.current?" cur":"")+(m.usable?"":" dis"),m.id+(m.status&&m.status!="ok"?"  ["+m.status+"]":""));
   b.title=m.usable?"use this model":"not usable right now";if(m.usable)b.onclick=()=>setModel(m.id);else b.disabled=true;ml.appendChild(b)})});
 if(!hit)ml.appendChild(el("div","n","No model matches."));
 if(off){const t=el("button","tg",MALL?"Hide unavailable":"Show "+off+" unavailable");t.onclick=()=>{MALL=!MALL;renderModels()};ml.appendChild(t)}}
async function setModel(id){const r=await J("/api/model?set="+encodeURIComponent(id),{method:"POST",headers:{"X-MGD":"1"}});if(r.error){msg(r.error);return}
 msg("model "+r.current);await loadModels();if(MD.current==MRUN||MD.auth=="subscription")closeModels()}
function restartConsole(){const s=S.mg;if(s&&s.ws)s.ws.close();setTimeout(()=>open("mg"),100);closeModels()}
function openModels(){document.getElementById("mp").style.display="block";renderModels();const q=document.getElementById("mq");q.focus();q.select();loadModels()}
function closeModels(){document.getElementById("mp").style.display="none";const s=S[cur];if(s&&s.term)s.term.focus()}
document.getElementById("mq").oninput=e=>{MQ=e.target.value;renderModels()};
document.addEventListener("keydown",e=>{if(mpOpen()&&e.key=="Escape")closeModels()});
document.addEventListener("mousedown",e=>{if(mpOpen()&&!document.getElementById("mp").contains(e.target)&&e.target.id!="mb")closeModels()});
document.getElementById("mp").addEventListener("keydown",e=>{const bs=[...document.querySelectorAll("#ml .m:not(.dis)")],i=bs.indexOf(document.activeElement);
 if(e.key=="Enter"&&e.target.id=="mq"){if(bs[0])bs[0].click();e.preventDefault()}
 else if(e.key=="ArrowDown"){if(bs[i+1])bs[i+1].focus();e.preventDefault()}
 else if(e.key=="ArrowUp"){(i>0?bs[i-1]:document.getElementById("mq")).focus();e.preventDefault()}});
async function loadConn(){const d=await J("/api/connectors");const box=document.getElementById("cn");box.innerHTML="";
 Object.entries(d).forEach(([k,c])=>{const p=document.createElement("div");p.className="pill "+(c.on?"on":"off")+(c.backend=="none"?" none":"");
  const a=document.createElement("span");a.textContent=c.label;const z=document.createElement("span");z.className="ps";z.textContent=c.on?"on":"off";const img=document.createElement("img");img.src=c.on?"/assets/status-orb-ok.svg":"/assets/status-orb.svg";img.style.width="14px";img.style.height="14px";img.style.verticalAlign="middle";img.style.marginLeft="6px";
  p.replaceChildren(a,z,img);p.title=c.note||(c.backend=="unreachable"?c.error:"click to switch");
  p.onclick=async()=>{p.textContent=c.label+": …";const r=await J("/api/connector?name="+k+"&on="+(c.on?0:1),{method:"POST",headers:{"X-MGD":"1"}});
   msg(r.error?r.error:c.label+" "+(c.on?"off":"on")+(c.note?" ("+c.note+")":""));loadConn();loadModels()};box.appendChild(p)})}
async function loadAuth(){const d=await J("/api/auth");const b=document.getElementById("au");b.textContent="auth: "+d.effective+(d.mode=="auto"?" (auto)":"");
 b.title="mode "+d.mode+" | omni key "+(d.key_present?"present":"missing")+" | omnibrain "+(d.omnibrain_ok?"up":"down")+" | subscription login "+(d.subscription_login?"present":"none")+" | click to change; applies to "+d.applies;return d}
document.getElementById("au").onclick=async()=>{const d=await loadAuth();const nx={auto:"omni",omni:"subscription",subscription:"hyperbrain",hyperbrain:"auto"}[d.mode];
 const r=await J("/api/auth?set="+nx,{method:"POST",headers:{"X-MGD":"1"}});msg(r.error?r.error:"auth mode "+r.mode+" -> "+r.effective+" ("+r.applies+")");loadAuth()};
loadAuth();setInterval(loadAuth,20000);
async function loadQuota(){const q=await J("/api/quota"),b=document.getElementById("qt"),f=v=>v==null?"?":Math.round(v)+"%",r=t=>t?new Date(t*1000).toLocaleString():"?";
 b.textContent=q.known?"5h "+f(q.five_h)+" | week "+f(q.seven_d):"limits: n/a";
 b.title=q.known?"used of the 5-hour limit "+f(q.five_h)+" (resets "+r(q.five_h_reset)+"), of the weekly limit "+f(q.seven_d)+" (resets "+r(q.seven_d_reset)+"); last report "+q.age+" s ago":q.note}
loadQuota();setInterval(loadQuota,15000);
document.getElementById("mb").onclick=()=>mpOpen()?closeModels():openModels();
async function loadEpq(){const d=await J("/api/epq");const e=document.getElementById("epq");
 e.textContent="EPQ: "+(d.ok?(d.stimmung||"on"):"off");e.title=d.ok?d.charakter+"\\n\\n"+d.gefuehle+"\\n\\nstate: "+d.state_dir:(d.error||"unavailable")}
loadModels();loadConn();loadEpq();setInterval(loadConn,20000);setInterval(loadEpq,60000);
const BAR=[["/mode ",[["Default","default"],["Auto","auto"],["Accept Edits","acceptEdits"],["Plan","plan"],["Don't Ask","dontAsk"]]],
 ["/model ",[["Default","default"],["Opus 5.5","opus"],["Fable 5.2","fable"],["Sonnet 5.5","sonnet"],["Haiku 5.5","haiku"]]],
 ["/effort ",[["Low","low"],["Medium","medium"],["High","high"],["XHigh","xhigh"],["Max","max"]]],["/fast",null]];
const CR=String.fromCharCode(13),CU=String.fromCharCode(21);
function barSend(t,txt){const w=S[t]&&S[t].ws;if(w&&w.readyState==1)w.send(CU+txt+CR)}
function barMenu(t,i,ev){const old=document.getElementById("bm");if(old)old.remove();const b=BAR[i];
 if(!b[1]){barSend(t,b[0]);return}
 const m=document.createElement("div");m.id="bm";
 b[1].forEach(o=>{const x=document.createElement("button");x.textContent=o[0];x.onclick=()=>{m.remove();barSend(t,b[0]+o[1])};m.appendChild(x)});
 document.body.appendChild(m);const h=m.offsetHeight;m.style.left=Math.max(4,ev.clientX-10)+"px";m.style.top=Math.max(4,ev.clientY-h-12)+"px";
 setTimeout(()=>document.addEventListener("click",()=>{const q=document.getElementById("bm");if(q)q.remove()},{once:true}),0)}
function barLinks(t,term){term.registerLinkProvider({provideLinks(y,cb){const ln=term.buffer.active.getLine(y-1);if(!ln){cb();return}
 const s=ln.translateToString(true);if(s.indexOf("FAST:")<0||s.charAt(0)!="["){cb();return}
 const L=[];let p=0;for(let i=0;i<4;i++){const a=s.indexOf("[",p);if(a<0)break;const e=s.indexOf("]",a);if(e<0)break;p=e+1;
  L.push({range:{start:{x:a+1,y:y},end:{x:e+1,y:y}},text:s.slice(a,e+1),activate:ev=>barMenu(t,i,ev)})}
 cb(L)}})}
const RC=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e};
const RB=(l,f)=>{const b=RC("button","term-btn rb",l);b.onclick=f;return b};
async function rolesAct(path,label){msg(label+" …");const r=await J(path,{method:"POST",headers:{"X-MGD":"1"}});
 msg(r.ok?label+": "+(r.to?r.from+" -> "+r.to+" ("+r.probe.ms+" ms)":r.model?r.model+" "+r.ms+" ms":"ok"):label+": "+(r.error||"failed")+(r.tried?" ("+r.tried.join(", ")+")":""));loadRoles()}
async function loadRoles(){const box=document.getElementById("p-roles");if(!box.classList.contains("on"))return;
 let d;try{d=await J("/api/omni/roles")}catch(e){box.textContent="roles unavailable: "+e;return}
 const top=RC("div","rt term-sec");const p=d.pool||{};
 top.appendChild(RC("h3",null,"Free API pool"));top.appendChild(RC("div","rm",p.ok?p.keys_ok+"/"+p.keys+" keys ok, "+p.models+" models known, "+p.probed+" probed"+(p.off?", PAUSED":"")+(p.scanning?", scanning":""):"omnipool unreachable "+(p.error||"")));
 top.appendChild(RB("Rescan pool",()=>rolesAct("/api/omni/rescan","rescan")));box.replaceChildren(top);
 (d.roles||[]).forEach(r=>{const c=RC("div","rc term-sec");c.appendChild(RC("h3",null,r.label+"  ["+r.klasse+"]"));c.appendChild(RC("div","rn",r.note));
  const cur=r.current;c.appendChild(RC("div","rm",cur?cur.provider+" / "+cur.model+"   p="+(cur.p!=null?(+cur.p).toFixed(2):"?")+"  ~"+(cur.lat!=null?(+cur.lat).toFixed(1):"?")+" s":"no model available right now"));
  const pr=r.probe;if(pr){c.appendChild(RC("div",pr.ok?"rok":"rbad",(pr.ok?"works: ":"FAILED: ")+pr.model+"  "+pr.ms+" ms  "+(pr.ok?"reply "+pr.reply:pr.error)+"  ("+new Date(pr.ts*1000).toLocaleTimeString()+")"))}
  else c.appendChild(RC("div","rn","not probed yet"));
  const row=RC("div","rrow");row.appendChild(RB("Respawn",()=>rolesAct("/api/omni/respawn?role="+r.id,"respawn "+r.id)));row.appendChild(RB("Probe now",()=>rolesAct("/api/omni/probe?role="+r.id,"probe "+r.id)));c.appendChild(row);
  if(r.alternatives.length)c.appendChild(RC("div","rn","next in line: "+r.alternatives.map(a=>a.model).join(", ")));
  if(r.banned.length)c.appendChild(RC("div","rn","resting: "+r.banned.map(b=>b.model+" ("+Math.round(b.left_s/60)+" min)").join(", ")));
  box.appendChild(c)});
 try{const g=await J("/api/chatgpt/route");const c=RC("div","rc term-sec");c.appendChild(RC("h3",null,g.role.label));c.appendChild(RC("div","rn",g.role.note));
  c.appendChild(RC("div",g.offered?"rok":"rn",g.offered?"offered by the omnipool as "+g.model+" ("+g.mode+"), left "+g.budget_left.hour+"/h "+g.budget_left.day+"/day, ok "+g.counts.ok+", failed "+g.counts.failed+", blocked "+g.counts.blocked:"not offered by the omnipool right now (host adapter off, no runner, or not registered)"));box.appendChild(c)}catch(e){}}
setInterval(loadRoles,15000);
const S={};let cur="mg";
let PROFILE_SUBPAGE=false;
const setv=(id,v)=>{const e=document.getElementById(id);if(e)e.value=v};
const getv=id=>{const e=document.getElementById(id);return e?e.value:null};
function chkOn(c){const l=c.closest(".chk");if(l)l.classList.toggle("on",c.checked)}
function bioCount(){const b=document.getElementById("s-bio"),c=document.getElementById("s-bio-n");if(b&&c)c.textContent=b.value.length+" / 1000 characters"}
function fillProfile(d){setv("s-name",d.name||"");setv("s-lang",d.lang||"");setv("s-bio",d.bio||"");setv("s-birth",d.birth_date||"");setv("s-occ",d.occupation||"");setv("s-other",d.use_case_other||"");
document.querySelectorAll("#p-settings input[data-uc]").forEach(c=>{c.checked=(d.use_cases||[]).includes(c.dataset.uc);chkOn(c)});
document.querySelectorAll("#p-settings input[data-ap]").forEach(c=>{c.checked=(d.approvals||{})[c.dataset.ap]===true;chkOn(c)});
const m=document.getElementById("s-msg");if(m)m.textContent="";bioCount();return d}
async function loadProfile(){return fillProfile(await J("/api/profile"))}
async function saveProfile(){const m=document.getElementById("s-msg");if(getv("s-name")==null||getv("s-lang")==null)return;
const body={name:getv("s-name").trim(),lang:getv("s-lang").trim()};
if(getv("s-bio")!=null){body.bio=getv("s-bio");body.birth_date=getv("s-birth")||"";body.occupation=getv("s-occ");body.use_case_other=getv("s-other");
 body.use_cases=[...document.querySelectorAll("#p-settings input[data-uc]")].filter(c=>c.checked).map(c=>c.dataset.uc);
 body.approvals={};document.querySelectorAll("#p-settings input[data-ap]").forEach(c=>{body.approvals[c.dataset.ap]=c.checked})}
m.textContent="saving…";m.className="term-msg";
try{const r=await POSTJ("/api/profile",body);if(r.error){m.textContent=r.error;m.className="term-msg err";return}fillProfile(r);m.textContent="saved: "+r.path;m.className="term-msg ok"}catch(e){m.textContent=e.message;m.className="term-msg err"}}
async function loadExportInfo(){const d=await J("/api/export/info");const p=document.getElementById("s-db-path");const s=document.getElementById("s-db-size");const e=document.getElementById("s-db-exists");if(p)p.textContent=d.path||"";if(s)s.textContent=d.exists?(d.bytes+" bytes"):"not found";if(e)e.textContent=d.exists?"":"(file does not exist)";return d}
function setRow(label,id,note,go){const r=RC("div","set-row");const b=RC("button","term-btn",label);b.id=id;b.onclick=go;r.appendChild(b);r.appendChild(RC("span","term-note",note));return r}
function renderSettings(){const box=document.getElementById("p-settings");if(!box.classList.contains("on"))return;box.innerHTML="";
if(PROFILE_SUBPAGE)return renderProfile();
if(DEVICES_SUBPAGE)return renderDevices();
if(PHONE_SUBPAGE)return renderPhoneBridge();
const nav=RC("div","term-sec card-hud");nav.appendChild(RC("h3",null,"SETTINGS"));
nav.appendChild(setRow("Profile","s-profile","Your name, language, bio, birth date, occupation, use cases and approvals",()=>{PROFILE_SUBPAGE=true;renderSettings()}));
const bdev=setRow("Devices","s-devices","Retina device approvals (video, audio) and the live Okulus reflections",()=>{DEVICES_SUBPAGE=true;renderSettings()});nav.appendChild(bdev);
const who=RC("div","term-note");who.id="s-summary";nav.appendChild(who);box.appendChild(nav);
const vs=RC("div","term-sec card-hud");vs.appendChild(RC("h3",null,"VOICE AND SOUND"));
function vrow(txt,note,get,set){const l=RC("label","chk");const c=RC("input");c.type="checkbox";c.checked=get();c.onchange=()=>{chkOn(c);set(c.checked)};l.appendChild(c);l.appendChild(RC("span",null,txt));vs.appendChild(l);chkOn(c);if(note)vs.appendChild(RC("div","term-note",note))}
vget().then(()=>{vrow("Block live voice","Owner switch. While on, the microphone never starts and nothing is spoken. Same switch as in the header.",()=>VS.blocked,v=>vset("block",v));vrow("Speak directly when a popup appears","Off by default. The question is read aloud; ignored while voice is blocked.",()=>VS.popup_speak,v=>vset("popup-speak",v));vrow("UI sounds","Soft click on buttons.",()=>window.MGFX?MGFX.soundOn():false,v=>window.MGFX&&MGFX.setSound(v))});
box.appendChild(vs);
const data=RC("div","term-sec card-hud");data.appendChild(RC("h3",null,"DATA"));
const fp=RC("div",null);fp.appendChild(RC("span",null,"Database: "));const ppath=RC("span",null);ppath.id="s-db-path";fp.appendChild(ppath);data.appendChild(fp);
const fsz=RC("div",null);fsz.appendChild(RC("span",null,"Size: "));const psz=RC("span",null);psz.id="s-db-size";fsz.appendChild(psz);const pex=RC("span","side-note");pex.id="s-db-exists";fsz.appendChild(pex);data.appendChild(fsz);
const fbtn=RC("div","sec-foot");const aexp=RC("a","term-btn","Export unified.db");aexp.href="/api/export/unified.db";fbtn.appendChild(aexp);data.appendChild(fbtn);
const fnote=RC("div","term-note","The export contains your private memory. Keep the file safe.");data.appendChild(fnote);
box.appendChild(data);
J("/api/profile").then(d=>{const s=document.getElementById("s-summary");if(s)s.textContent=d.name?"profile: "+d.name+(d.lang?" ("+d.lang+")":""):"no profile yet: open Profile to create it"}).catch(()=>{});loadExportInfo()}
function pfld(label,input,note){const f=RC("div","fld");const lb=RC("label",null,label);lb.htmlFor=input.id;f.appendChild(lb);f.appendChild(input);if(note)f.appendChild(RC("div","term-note",note));return f}
function pin(id,tag,max,ph){const i=RC(tag=="textarea"?"textarea":"input","term-in");i.id=id;if(tag!="textarea")i.type=tag;if(max)i.maxLength=max;if(ph)i.placeholder=ph;i.autocomplete="off";i.spellcheck=tag=="textarea";return i}
function pchk(text,data,tag){const l=RC("label","chk");const c=RC("input");c.type="checkbox";Object.assign(c.dataset,data);c.onchange=()=>chkOn(c);l.appendChild(c);l.appendChild(RC("span",null,text));if(tag)l.appendChild(tag);return l}
function plock(text){const l=RC("div","chk locked");l.appendChild(RC("span","lk","[locked]"));l.appendChild(RC("span",null,text));const t=RC("span","tag","fixed policy");t.title="Not a switch. This page does not enforce it; the Console's own permission prompts apply.";l.appendChild(t);return l}
async function renderProfile(){const box=document.getElementById("p-settings");box.innerHTML="";
const nav=RC("div","set-nav");const back=RC("button","term-btn","< Settings");back.id="s-back";back.onclick=()=>{PROFILE_SUBPAGE=false;renderSettings()};nav.appendChild(back);nav.appendChild(RC("span","term-note","Stored on this machine only, in profile.json (mode 600)."));box.appendChild(nav);
let d;try{d=await J("/api/profile")}catch(e){box.appendChild(RC("div","term-msg err","profile unavailable: "+e.message));return}
if(!PROFILE_SUBPAGE||!box.contains(nav))return;
const id=RC("div","term-sec card-hud");id.appendChild(RC("h3",null,"PROFILE"));
id.appendChild(pfld("Name",pin("s-name","text",60,"display name (required)")));
id.appendChild(pfld("Language",pin("s-lang","text",20,"e.g. de, en-US")));
const y=new Date(Date.now()-864e5),bd=pin("s-birth","date");bd.min="1900-01-01";bd.max=y.getFullYear()+"-"+p2(y.getMonth()+1)+"-"+p2(y.getDate());
id.appendChild(pfld("Birth date",bd,"optional. Only the age in years is ever shared, and only with the approval below."));
id.appendChild(pfld("Occupation",pin("s-occ","text",80,"e.g. carpenter, student, nurse")));box.appendChild(id);
const ab=RC("div","term-sec card-hud");ab.appendChild(RC("h3",null,"ABOUT YOU"));const bio=pin("s-bio","textarea",1000,"A few lines about you: what you do, what matters to you, how you like answers.");bio.oninput=bioCount;ab.appendChild(bio);
const bn=RC("div","term-note");bn.id="s-bio-n";ab.appendChild(bn);box.appendChild(ab);
const uc=RC("div","term-sec card-hud");uc.appendChild(RC("h3",null,"USE CASES"));const g=RC("div","chk-grid");(d.use_case_choices||[]).forEach(u=>g.appendChild(pchk(u,{uc:u})));uc.appendChild(g);
uc.appendChild(pfld("Other",pin("s-other","text",120,"anything else")));box.appendChild(uc);
const ap=RC("div","term-sec card-hud");ap.id="s-approvals";ap.appendChild(RC("h3",null,"APPROVALS"));
ap.appendChild(RC("div","term-note","All off until you switch them on. enforced: this app holds the gate. recorded only: saved for FranKenstein, nothing checks it yet."));
(d.approval_info||[]).forEach(a=>{const t=RC("span","tag "+(a.enforced?"enf":"rec"),a.enforced?"enforced":"recorded only");t.title=a.how;const l=pchk(a.label,{ap:a.key},t);l.title=a.how;ap.appendChild(l)});
const cam=RC("div","chk locked");cam.appendChild(RC("span",null,"Camera and microphone are approved per device on the Devices page."));const go=RC("button","term-btn","Devices >");go.id="s-goto-devices";go.onclick=()=>{PROFILE_SUBPAGE=false;DEVICES_SUBPAGE=true;renderSettings()};cam.appendChild(go);ap.appendChild(cam);
ap.appendChild(RC("div","dev-group","ALWAYS ASKS FIRST"));["sending messages","deleting data","money","trading"].forEach(x=>ap.appendChild(plock("Always asks first: "+x)));
box.appendChild(ap);
const sv=RC("div","term-sec card-hud");const f=RC("div","sec-foot");const bsave=RC("button","term-btn","Save profile");bsave.id="s-save";bsave.onclick=saveProfile;f.appendChild(bsave);const mprof=RC("span","term-msg");mprof.id="s-msg";f.appendChild(mprof);sv.appendChild(f);
sv.appendChild(RC("div","term-note","The Console reads the profile when it starts: name and language always; occupation, use cases and bio only with 'use my profile'; the age only with 'use my age'. Reload this page to restart it with a changed profile."));
box.appendChild(sv);fillProfile(d)}
let DEVICES_SUBPAGE=false,OKULUS_TIMER=null,OKULUS_AFTER=0,PHONE_SUBPAGE=false,PHONE_TIMER=null;
const POSTJ=(u,b)=>J(u,{method:"POST",headers:{"X-MGD":"1","Content-Type":"application/json"},body:JSON.stringify(b)});
const num=v=>typeof v==="number"?v.toFixed(2):"?";
function stopOkulusPoll(){if(OKULUS_TIMER){clearInterval(OKULUS_TIMER);OKULUS_TIMER=null}}
function devMsg(t,err){const m=document.getElementById("dev-msg");if(m){m.textContent=t||"";m.className="term-msg"+(err?" err":"")}}
function devLine(dev){const l=RC("div","dev-line"+(dev.approved?" on":""));l.appendChild(RC("span","dev-cb",dev.approved?"[x]":"[ ]"));l.appendChild(RC("span","dev-name",dev.name));l.appendChild(RC("span","dev-meta",dev.kind+"  "+dev.id));
l.onclick=async()=>{try{const r=await POSTJ("/api/retina/device",{id:dev.id,approved:!dev.approved});devMsg(r.error,true)}catch(e){devMsg(e.message,true)}loadRetinaDevices()};return l}
async function loadRetinaDevices(){const list=document.getElementById("dev-list");if(!list)return;let d;try{d=await J("/api/retina/devices")}catch(e){d={devices:[],error:e.message}}
list.innerHTML="";if(d.error)list.appendChild(RC("div","term-msg err",d.error));
[["VIDEO","video"],["AUDIO","audio"],["OTHER","other"]].forEach(([label,m])=>{const devs=(d.devices||[]).filter(x=>(x.modality||"other")===m);if(m==="other"&&!devs.length)return;
list.appendChild(RC("div","dev-group",label));if(!devs.length)list.appendChild(RC("div","term-note","no devices"));devs.forEach(x=>list.appendChild(devLine(x)))})}
async function addDevice(){const n=document.getElementById("dev-name"),m=document.getElementById("dev-mod"),tk=document.getElementById("dev-token"),name=n.value.trim();if(!name)return devMsg("name required",true);
try{const r=await POSTJ("/api/retina/register",{name,modality:m.value});if(r.error)return devMsg(r.error,true);n.value="";devMsg("device added. new devices start blocked");
tk.textContent="token for "+name+" (copy it now, it is not shown again): "+r.token;tk.style.display="block";loadRetinaDevices()}catch(e){devMsg(e.message,true)}}
function okulusLine(it){const w=RC("div");const l=RC("div","stream-line");l.appendChild(RC("span","stream-time",fmtTime(it.ts)));l.appendChild(RC("span","oku-score","rel "+num(it.relevanz)+" conf "+num(it.konfidenz)));l.appendChild(RC("span","stream-text",it.kurz||""));w.appendChild(l);if(it.warum)w.appendChild(RC("div","oku-why",it.warum));return w}
async function loadOkulus(){const log=document.getElementById("okulus-log"),st=document.getElementById("okulus-status");if(!log)return;
try{const s=await J("/api/gwt/okulus");st.textContent=s.line||"(no status yet)"}catch(e){}
try{const d=await J("/api/gwt/okulus/log?after="+OKULUS_AFTER+"&limit=100");const bottom=log.scrollHeight-log.scrollTop-log.clientHeight<40;
const e=log.querySelector(".stream-empty");if(e){if(d.items.length)e.remove();else if(d.error)e.textContent="no reflections yet ("+d.error+")"}
d.items.forEach(it=>log.appendChild(okulusLine(it)));OKULUS_AFTER=d.last||OKULUS_AFTER;while(log.childElementCount>500)log.firstElementChild.remove();if(bottom)log.scrollTop=log.scrollHeight}catch(e){}}
function renderDevices(){const box=document.getElementById("p-settings");box.innerHTML="";
const nav=RC("div","set-nav");const back=RC("button","term-btn","< Settings");back.id="s-back";back.onclick=()=>{DEVICES_SUBPAGE=false;stopOkulusPoll();renderSettings()};nav.appendChild(back);
const phoneBtn=RC("button","term-btn","Smartphone bridge");phoneBtn.id="phone-bridge";phoneBtn.onclick=()=>{DEVICES_SUBPAGE=false;stopOkulusPoll();PHONE_SUBPAGE=true;renderSettings()};nav.appendChild(phoneBtn);box.appendChild(nav);
const rs=RC("div","term-sec card-hud");rs.appendChild(RC("h3",null,"RETINA DEVICES"));rs.appendChild(RC("div","term-note","Approve which devices may feed the Retina. Text only, never images. Click a line to approve or block it."));
const list=RC("div");list.id="dev-list";rs.appendChild(list);
const form=RC("div","dev-form");form.appendChild(RC("span","dev-group","ADD DEVICE"));const n=RC("input","term-in");n.id="dev-name";n.maxLength=40;n.placeholder="name";form.appendChild(n);
const m=RC("select","term-in");m.id="dev-mod";["video","audio"].forEach(v=>{const o=RC("option",null,v);o.value=v;m.appendChild(o)});form.appendChild(m);
const add=RC("button","term-btn","Add");add.onclick=addDevice;form.appendChild(add);rs.appendChild(form);
const dm=RC("div","term-msg");dm.id="dev-msg";rs.appendChild(dm);const tk=RC("div","dev-token");tk.id="dev-token";rs.appendChild(tk);box.appendChild(rs);
const os=RC("div","term-sec card-hud");os.appendChild(RC("h3",null,"OKULUS REFLECTIONS"));const st=RC("div","term-msg");st.id="okulus-status";os.appendChild(st);
const log=RC("div","stream-log");log.id="okulus-log";log.appendChild(RC("div","stream-empty","no reflections yet"));os.appendChild(log);box.appendChild(os);
loadRetinaDevices();stopOkulusPoll();OKULUS_AFTER=0;loadOkulus();OKULUS_TIMER=setInterval(loadOkulus,5000)}
function stopPhonePoll(){if(PHONE_TIMER){clearInterval(PHONE_TIMER);PHONE_TIMER=null}}
async function renderPhoneBridge(){const box=document.getElementById("p-settings");box.innerHTML="";
const nav=RC("div","set-nav");const back=RC("button","term-btn","< Devices");back.id="s-back";back.onclick=()=>{PHONE_SUBPAGE=false;stopPhonePoll();DEVICES_SUBPAGE=true;renderSettings()};nav.appendChild(back);box.appendChild(nav);
const statusBox=RC("div","term-sec card-hud");statusBox.appendChild(RC("h3",null,"SMARTPHONE BRIDGE"));const msg=RC("div","term-msg");msg.id="phone-msg";statusBox.appendChild(msg);box.appendChild(statusBox);
const tabs=RC("div","set-nav");const usbTab=RC("button","term-btn","USB");usbTab.id="phone-tab-usb";const wifiTab=RC("button","term-btn","Wi-Fi (Developer options)");wifiTab.id="phone-tab-wifi";tabs.appendChild(usbTab);tabs.appendChild(wifiTab);box.appendChild(tabs);
const panel=RC("div","term-sec card-hud");panel.id="phone-panel";box.appendChild(panel);
let currentModus="usb";
function setTab(m){currentModus=m;usbTab.classList.toggle("on",m==="usb");wifiTab.classList.toggle("on",m==="wifi");renderPanel()}
usbTab.onclick=()=>setTab("usb");wifiTab.onclick=()=>setTab("wifi");
async function fetchPhone(path){try{const r=await fetch("http://127.0.0.1:8864"+path,{});if(!r.ok)throw new Error("http "+r.status);return await r.json()}catch(e){return {error:e.message}}}
async function postPhone(path,body){try{const r=await fetch("http://127.0.0.1:8864"+path,{method:"POST",headers:{"X-MGD":"1","Content-Type":"application/json"},body:JSON.stringify(body)});if(!r.ok)throw new Error("http "+r.status);return await r.json()}catch(e){return {error:e.message}}}
async function loadStatus(){const d=await fetchPhone("/status");if(d.error){msg.textContent="Phone helper not running. Start Machine God with bin/mgd open.";msg.className="term-msg err";return null}
msg.textContent="";msg.className="term-msg";return d}
async function renderSteps(schritt){const steps=await fetchPhone("/anleitung?schritt="+encodeURIComponent(schritt)+"&modus="+currentModus);const list=RC("div","chk-grid");if(steps.error||!steps.zeilen){list.appendChild(RC("div","term-msg err",steps.error||"no steps"));return list}
steps.zeilen.forEach(s=>{const item=RC("div","chk");item.style.gridColumn="1/-1";item.textContent=s;list.appendChild(item)});return list}
async function renderFragen(){const d=await fetchPhone("/fragen");if(d.error){return RC("div","term-msg err",d.error)}
const sec=RC("div","term-sec card-hud");sec.appendChild(RC("h3",null,"USE CASES"));d.forEach(q=>{const g=RC("div","chk-grid");q.optionen.forEach(o=>{const l=RC("label","chk");const c=RC("input");c.type="radio";c.name="phone-q-"+q.id;c.value=o.id;c.dataset.q=q.id;c.onchange=saveUsecase;l.appendChild(c);l.appendChild(RC("span",null,o.text));g.appendChild(l)});sec.appendChild(g)});
const saveBtn=RC("button","term-btn","Save");saveBtn.onclick=saveUsecase;sec.appendChild(saveBtn);return sec}
async function saveUsecase(){const answers={};document.querySelectorAll("input[name^='phone-q-']:checked").forEach(c=>{answers[c.dataset.q]=c.value});const r=await postPhone("/usecase",{antworten:answers});if(r.error)msg.textContent=r.error;else msg.textContent="saved";setTimeout(()=>{if(msg.textContent==="saved")msg.textContent=""},3000)}
async function renderKapazitaeten(){const d=await fetchPhone("/kapazitaeten");if(d.error){return RC("div","term-msg err",d.error)}
const sec=RC("div","term-sec card-hud");sec.appendChild(RC("h3",null,"CAPABILITIES"));Object.entries(d).forEach(([cap,info])=>{const row=RC("div","chk");const c=RC("input");c.type="checkbox";c.checked=info.erlaubt===true;c.disabled=info.erlaubt===undefined;c.onchange=async()=>{const r=await postPhone("/zustimmung",{cap,ja:c.checked});if(r.error){c.checked=!c.checked;msg.textContent=r.error}else msg.textContent=c.checked?"allowed":"revoked";setTimeout(()=>{if(msg.textContent==="allowed"||msg.textContent==="revoked")msg.textContent=""},3000)};row.appendChild(c);row.appendChild(RC("span",null,cap+": "+info.text+(info.risiko==="hoch"?" (high risk)":"")));if(info.risiko==="hoch")row.style.color="#ef5359";sec.appendChild(row)});return sec}
async function renderPanel(){panel.innerHTML="";const status=await loadStatus();if(!status){panel.appendChild(RC("div","term-note","Start the phone helper on the host: bin/mgd-phone"));return}
const stepDiv=RC("div");stepDiv.appendChild(await renderSteps(status.schritt));panel.appendChild(stepDiv);
panel.appendChild(await renderFragen());panel.appendChild(await renderKapazitaeten())}
async function poll(){await renderPanel()}
renderPanel();PHONE_TIMER=setInterval(poll,3000)}
const FC={seen:{},timer:0,last:""};
function fcScan(t,term){if(t!="mg")return;clearTimeout(FC.timer);FC.timer=setTimeout(async()=>{
 const b=term.buffer.active;let x="";for(let i=Math.max(0,b.length-90);i<b.length;i++){const l=b.getLine(i);if(l)x+=(l.isWrapped?"":" ")+l.translateToString(true)}
 if(x.indexOf("/")<0||x===FC.last)return;FC.last=x;
 try{const r=await (await fetch("/api/filecards",{method:"POST",headers:{"X-MGD":"1","content-type":"application/json"},body:JSON.stringify({text:x})})).json();(r.cards||[]).forEach(fcAdd)}catch(e){}},1500)}
function fcAdd(c){if(FC.seen[c.path])return;FC.seen[c.path]=1;let box=document.getElementById("fcards");if(!box){box=document.createElement("div");box.id="fcards";document.getElementById("mgt").appendChild(box)}
 const d=document.createElement("div");d.className="fc";d.title="Open "+c.path;
 const im=document.createElement("img");im.alt="";im.src="/api/filecards/thumb?path="+encodeURIComponent(c.path);
 const w=document.createElement("div");const n=document.createElement("b");n.textContent=c.name;const m=document.createElement("span");m.textContent=c.kind+" - "+Math.max(1,Math.round((c.bytes||0)/1024))+" KB - click to open";w.append(n,m);
 const x=document.createElement("i");x.textContent="x";x.title="Dismiss";x.onclick=e=>{e.stopPropagation();d.remove()};
 d.onclick=async()=>{m.textContent="opening...";try{const r=await (await fetch("/api/filecards/open",{method:"POST",headers:{"X-MGD":"1","content-type":"application/json"},body:JSON.stringify({path:c.path})})).json();if(r.ok&&r.url){window.open(r.url,"_blank");m.textContent="opened in viewer"}else m.textContent="could not open: "+(r.reason||"error")}catch(e){m.textContent="could not open"}};
 d.append(im,w,x);box.appendChild(d);while(box.children.length>4)box.firstChild.remove()}
function open(t){const old=S[t];if(old&&old.ws&&old.ws.readyState<2)return;
 let term=old&&old.term,fit=old&&old.fit;
 if(term&&term.modes.mouseTrackingMode!="none")term.reset();   // the old process died on its live welcome: drop its dead cards and its mouse mode
 if(!term){term=new Terminal({fontSize:14,fontFamily:'ui-monospace,"JetBrains Mono","Cascadia Mono","DejaVu Sans Mono",Menlo,Consolas,monospace',scrollback:20000,cursorBlink:true,theme:{background:"#0b0b0d",foreground:"#ececf0",cursor:"#ef5359"}});fit=new FitAddon.FitAddon();term.loadAddon(fit);term.open(document.getElementById(t=="mg"?"mgt":"p-"+t));
  term.onData(d=>{const w=S[t].ws;if(w&&w.readyState==1)w.send(d)});term.attachCustomWheelEventHandler(e=>{if(term.buffer.active.type!=="normal")return true;term.scrollLines((e.deltaY<0?-1:1)*(e.deltaMode===0?Math.max(1,Math.round(Math.abs(e.deltaY)/20)):3));return false});   // the chat lives in the scrollback (inline TUI): the wheel always scrolls it, even while the welcome cards have mouse reporting on; fullscreen (alt screen) keeps passing wheel events to the app
  if(t=="mg")barLinks(t,term);}
 const ws=new WebSocket((location.protocol=="https:"?"wss://":"ws://")+location.host+"/ws?term="+t+(t=="mg"&&localStorage.getItem("mgd.session")?"&session="+encodeURIComponent(localStorage.getItem("mgd.session")):""));ws.binaryType="arraybuffer";
 const send=()=>{fit.fit();if(ws.readyState==1)ws.send(JSON.stringify({resize:[term.cols,term.rows]}))};
 // connection state lives in the GUI chrome: writing it into the terminal lands inside the TUI's frame and shifts its rows
 const disc=on=>{const p=document.getElementById("p-"+t);let b=p.querySelector(".disc");if(on&&!b){b=RC("div","disc","[disconnected] click to reconnect");b.onclick=()=>show(t);p.appendChild(b)}else if(!on&&b)b.remove()};
 ws.onopen=()=>{disc(false);send()};ws.onmessage=e=>{term.write(new Uint8Array(e.data));fcScan(t,term)};ws.onclose=()=>{if(S[t]&&S[t].ws===ws)disc(true)};
 S[t]={term,fit,ws,send};{const host=document.getElementById(t=="mg"?"mgt":"p-"+t);let rq=0;if(host&&window.ResizeObserver)new ResizeObserver(()=>{if(rq)return;rq=setTimeout(()=>{rq=0;if(host.clientWidth>40&&host.clientHeight>40&&S[t]&&S[t].ws===ws)send()},60)}).observe(host)}   // refit whenever the pane changes size (tab switch, banner folding): a stale 1-row fit made the console unscrollable
 if(t=="mg"){MRUN=MD?MD.current:null;if(MD)loadModels()}}
let STREAM_TIMER=null,STREAM_LAST=0,STREAM_PAUSED=false,STREAM_CAT="",STREAM_Q="",STREAM_COUNTS={},STREAM_SEEN=0,STREAM_UNREAD=0;
try{STREAM_SEEN=parseInt(localStorage.getItem("mg.stream.seen")||"0",10)||0}catch(e){}
function setUnread(n){STREAM_UNREAD=n;const t=document.querySelector('.tab[data-t="stream"]');if(!t)return;let b=t.querySelector(".ub");if(!n){if(b)b.remove();return}if(!b){b=document.createElement("i");b.className="ub";b.setAttribute("aria-label","unread thoughts");t.appendChild(b)}b.textContent=n>99?"99+":String(n)}
function markSeen(last){if(!last)return;STREAM_SEEN=last;try{localStorage.setItem("mg.stream.seen",String(last))}catch(e){}setUnread(0)}
async function pollUnread(){if(cur=="stream")return;try{if(!STREAM_SEEN){const d=await J("/api/cdaemon/stream?kind=reflection&after=0&limit=1");markSeen(d.last);return}
const d=await J("/api/cdaemon/stream?kind=reflection&after="+STREAM_SEEN+"&limit=200");setUnread(d.items?d.items.length:0)}catch(e){}}
const p2=n=>String(n).padStart(2,"0");
const fmtTime=ts=>{const d=new Date(ts*1000);return d.getFullYear()+"-"+p2(d.getMonth()+1)+"-"+p2(d.getDate())+" "+p2(d.getHours())+":"+p2(d.getMinutes())+":"+p2(d.getSeconds())};
function ago(ts){const d=Math.max(0,Date.now()/1000-ts);if(d<60)return "just now";if(d<3600)return Math.floor(d/60)+" min ago";if(d<86400)return Math.floor(d/3600)+" h ago";return fmtTime(ts)}
function streamLine(it){const r=it.kind==="reflection",w=RC("div","stream-line bub"+(r?"":" dim"));w.dataset.cat=it.category||"thought";const h=RC("div","bh");h.appendChild(RC("span","av"));h.appendChild(RC("span","stream-kind",r?(it.category||"thought"):it.kind));const t=RC("span","stream-time",ago(it.ts));t.title=fmtTime(it.ts);h.appendChild(t);
const cp=RC("button","","copy");cp.type="button";cp.setAttribute("aria-label","copy this thought");cp.onclick=()=>{try{navigator.clipboard.writeText(it.text);cp.textContent="copied"}catch(e){cp.textContent="no clipboard"}setTimeout(()=>cp.textContent="copy",1200)};h.appendChild(cp);w.appendChild(h);
const x=RC("span","stream-text clip",it.text);w.appendChild(x);if((it.text||"").length>160||(it.text||"").split(String.fromCharCode(10)).length>3){const m=RC("button","more","Show more");m.type="button";m.onclick=()=>{const c=x.classList.toggle("clip");m.textContent=c?"Show more":"Show less"};w.appendChild(m)}return w}
async function loadStream(){const log=document.getElementById("stream-log");if(!log||STREAM_PAUSED)return;
try{const d=await J("/api/cdaemon/stream?kind=reflection&after="+STREAM_LAST+"&limit=200");const bottom=log.scrollHeight-log.scrollTop-log.clientHeight<40;
const e=log.querySelector(".stream-empty");if(e){if(d.items.length)e.remove();else if(d.error)e.textContent="no thoughts recorded yet ("+d.error+")"}
d.items.forEach(it=>{log.appendChild(streamLine(it));const c=it.category||"thought";STREAM_COUNTS[c]=(STREAM_COUNTS[c]||0)+1});STREAM_LAST=d.last||STREAM_LAST;if(d.items.length){buildChips();applyStreamFilter()}if(cur=="stream")markSeen(STREAM_LAST);
while(log.childElementCount>1000)log.firstElementChild.remove();
if(bottom)log.scrollTop=log.scrollHeight}catch(e){}}
async function loadStreamHead(){try{const c=await J("/api/cdaemon");const s=document.getElementById("stream-stat");if(!s)return;
s.textContent="frames "+c.frames+"   focus "+c.focus+"   mood "+c.mood+"   llm calls "+c.llm_calls}catch(e){}}
function applyStreamFilter(){const log=document.getElementById("stream-log");if(!log)return;const q=STREAM_Q.toLowerCase();let shown=0;
log.querySelectorAll(".stream-line").forEach(l=>{const ok=(!STREAM_CAT||l.dataset.cat==STREAM_CAT)&&(!q||l.textContent.toLowerCase().indexOf(q)>=0);l.hidden=!ok;if(ok)shown++});
let n=log.querySelector(".stream-none");const total=log.querySelectorAll(".stream-line").length;
if(total&&!shown){if(!n){n=RC("div","stream-none","no thought matches this filter");log.appendChild(n)}}else if(n)n.remove();
const c=document.getElementById("stream-count");if(c)c.textContent=shown+" of "+total+" shown"}
function buildChips(){const row=document.getElementById("stream-filters");if(!row)return;row.innerHTML="";
const names=Object.keys(STREAM_COUNTS).sort((a,b)=>STREAM_COUNTS[b]-STREAM_COUNTS[a]);let all=0;names.forEach(k=>all+=STREAM_COUNTS[k]);
const mk=(k,label,n)=>{const b=RC("button","term-btn sf",label.replace(/_/g," ")+" "+n);b.type="button";b.setAttribute("aria-pressed",STREAM_CAT==k?"true":"false");b.onclick=()=>{STREAM_CAT=k;buildChips();applyStreamFilter()};row.appendChild(b)};
mk("","all",all);names.forEach(k=>mk(k,k,STREAM_COUNTS[k]))}
function renderStream(){const box=document.getElementById("p-stream");box.innerHTML="";STREAM_COUNTS={};STREAM_CAT="";STREAM_Q="";
box.appendChild(RC("h3","page-h","Consciousness Stream"));const head=RC("div","stream-head");
const pb=RC("button","term-btn","Pause");pb.id="stream-pause";pb.onclick=()=>{STREAM_PAUSED=!STREAM_PAUSED;pb.textContent=STREAM_PAUSED?"Resume":"Pause"};head.appendChild(pb);
const st=RC("span","mode");st.id="stream-stat";head.appendChild(st);
const sq=RC("input");sq.id="stream-q";sq.type="search";sq.placeholder="filter thoughts...";sq.setAttribute("aria-label","filter thoughts");sq.autocomplete="off";sq.oninput=()=>{STREAM_Q=sq.value;applyStreamFilter()};head.appendChild(sq);
const sc=RC("span","mode");sc.id="stream-count";sc.setAttribute("role","status");head.appendChild(sc);box.appendChild(head);
const fr=RC("div","stream-filters");fr.id="stream-filters";fr.setAttribute("role","toolbar");fr.setAttribute("aria-label","thought categories");box.appendChild(fr);
const log=RC("div","stream-log");log.id="stream-log";log.setAttribute("role","log");log.setAttribute("aria-live","polite");log.setAttribute("aria-label","Consciousness stream");log.appendChild(RC("div","stream-empty","no thoughts yet: the daemon thinks one thought every three minutes"));box.appendChild(log);
STREAM_LAST=0;STREAM_PAUSED=false;const tick=()=>{loadStreamHead();loadStream()};stopStream();tick();STREAM_TIMER=setInterval(tick,3000)}
function stopStream(){if(STREAM_TIMER){clearInterval(STREAM_TIMER);STREAM_TIMER=null}}
function act(t){document.querySelectorAll(".tab").forEach(x=>x.classList.toggle("on",x.dataset.t==t));document.querySelectorAll(".pane").forEach(x=>x.classList.toggle("on",x.id=="p-"+t))}
function show(t){cur=t;act(t);stopStream();stopOkulusPoll();
if(t=="roles")return loadRoles();
if(t=="search"){const f=document.getElementById("osf");if(!f.getAttribute("src"))f.setAttribute("src","/assets/omnisearch.html");setTimeout(()=>{try{f.contentDocument.getElementById("q").focus()}catch(e){}},300);return}
if(t=="omni"){const f=document.getElementById("omf");if(!f.getAttribute("src"))f.setAttribute("src","/omni/");return}
if(t=="settings")return renderSettings();
if(t=="stream")return renderStream();
open(t);setTimeout(()=>S[t].send(),50);}
document.querySelectorAll(".tab").forEach(x=>x.onclick=()=>show(x.dataset.t));
document.getElementById("re").onclick=()=>{if(cur=="search"){document.getElementById("osf").contentWindow.location.reload();return}if(cur=="omni"){document.getElementById("omf").contentWindow.location.reload();return}const s=S[cur];if(s&&s.ws)s.ws.close();setTimeout(()=>open(cur),100)};
async function loadHealth(){const e=document.getElementById("hl");try{const d=await J("/health");e.className=d.vm?"ok":"bad";e.textContent="online";e.title=d.vm+" · "+d.harness+" · omnibrain "+(d.omnibrain?"up":"down");if(!d.omnibrain){e.className="bad";e.textContent="omnibrain down"}}catch(x){e.className="bad";e.textContent="vm unreachable"}}
loadHealth();setInterval(loadHealth,20000);

const BRG=location.protocol+"//"+location.hostname+":8865",VH={"X-MGD":"1"};let VS={blocked:false,popup_speak:false};
function vmsg(t){const m=document.getElementById("msg");if(!m)return;m.textContent=t;clearTimeout(vmsg.t);vmsg.t=setTimeout(()=>{m.textContent=""},6000)}
function vpaint(){const b=document.getElementById("vb"),k=document.getElementById("vk");if(!b)return;b.setAttribute("aria-checked",String(!!VS.blocked));b.querySelector(".toggle-orb").toggleAttribute("data-on",!!VS.blocked);document.getElementById("vbt").textContent=VS.blocked?"Voice blocked":"Voice allowed";k.disabled=!!VS.blocked;k.title=VS.blocked?"Live voice is blocked (switch on the right)":"Start live voice"}
async function vget(){try{const r=await fetch(BRG+"/voice/state",{headers:VH});if(r.ok)VS=await r.json()}catch(e){}vpaint();return VS}
async function vset(which,on){try{const r=await fetch(BRG+"/voice/"+which,{method:"POST",headers:Object.assign({"Content-Type":"application/json"},VH),body:JSON.stringify({on:on})});if(!r.ok)throw 0}catch(e){vmsg("host bridge unreachable: switch not changed");return vget()}return vget()}
document.getElementById("vb").onclick=()=>vset("block",!VS.blocked).then(()=>vmsg(VS.blocked?"Live voice blocked":"Live voice allowed"));
document.getElementById("vk").onclick=async()=>{const k=document.getElementById("vk");if(VS.blocked)return vmsg("Live voice is blocked");try{const r=await fetch(BRG+"/voice/live",{method:"POST",headers:Object.assign({"Content-Type":"application/json"},VH),body:"{}"});const j=await r.json().catch(()=>({}));if(r.status==501)return vmsg("Live voice backend is not installed yet");if(!r.ok)return vmsg(j.error||"live voice refused");if(j.url){window.open(j.url,"mgd_voice","width=520,height=680")||vmsg("Popup blocked: allow popups for this page")}k.setAttribute("aria-pressed",String(k.getAttribute("aria-pressed")!="true"))}catch(e){vmsg("host bridge unreachable")}};
vget();setInterval(vget,15000);pollUnread();setInterval(pollUnread,30000);
document.getElementById("cb").onclick=async()=>{const b=document.getElementById("cb"),u=location.protocol+"//"+location.hostname+":8865/chrome/open";try{const r=await fetch(u,{method:"POST",headers:{"Content-Type":"application/json","X-MGD":"1"},body:"{}"});b.title=r.ok?"Chrome window opened":"bridge refused ("+r.status+")"}catch(e){b.title="host bridge unreachable (is Machine God open on the host?)"}};
document.getElementById("sb").onclick=()=>{document.body.classList.toggle(innerWidth<=900?"so":"ns");setTimeout(()=>S[cur]&&S[cur].send&&S[cur].send(),50)};
const TP=document.getElementById("time-pill");
let tpState={active:false,lastObs:null,remain:0,eta:0,tickTimer:null,pollTimer:null,postTimer:null};
function tpDur(s){if(s<0)s=0;const m=Math.floor(s/60),sec=Math.floor(s%60);return m?`${m} min ${sec} s`:`${sec} s`}
function tpFormat(s){return `~${tpDur(s)} left`}
function tpDetail(d){if(!d||!d.basis)return"";const b=d.basis;return`Machine God's own estimate for this reply \u00b7 learned from ${b.n} past turns \u00b7 typical error x${b.typical_factor?b.typical_factor.toFixed(2):"?"}`}
function tpRev(d){if(!d||d.revisions<=1)return"";return`revised ${d.revisions}x, last: ${d.last_reason||"?"}`}
function tpBar(elapsed,remain){const tot=elapsed+remain;if(!tot)return 0;return Math.min(100,Math.max(0,(elapsed/tot)*100))}
function tpRender(d){
  if(!d){TP.classList.remove("on");TP.innerHTML="";return}
  if(d.active){
    TP.classList.add("on");
    const rem=Math.max(0,d.remaining_s||0);
    let html=`<div class="big">${tpFormat(rem)}</div><div class="detail">${tpDetail(d)}</div>`;
    const rev=tpRev(d);
    if(rev)html+=`<div class="rev">${rev}</div>`;
    html+=`<div class="bar"><i style="width:${tpBar(d.elapsed_s||0,rem)}%"></i></div>`;
    if(d.overrun)html+=`<div class="overrun">taking longer than its estimate - new guess ~${tpDur(rem)} left</div>`;
    TP.innerHTML=html;
    tpState.remain=rem;tpState.eta=d.eta||0;tpState.lastObs=d;
  }else if(tpState.doneUntil&&Date.now()<tpState.doneUntil){
    return;
  }else if(tpState.lastObs&&tpState.remain>0){
    const L=d.last||{};
    const actual=Math.max(0,L.actual_s!=null?L.actual_s:(tpState.lastObs.elapsed_s||0));
    const pred=L.pred_s!=null?L.pred_s:(tpState.lastObs.pred_s||0);
    tpState.remain=0;tpState.doneUntil=Date.now()+8000;
    TP.classList.add("on");
    TP.innerHTML=`<div class="big">done in ${tpDur(actual)} (estimated ${pred?tpDur(pred):"?"})</div>`;
    if(tpState.postTimer)clearTimeout(tpState.postTimer);
    tpState.postTimer=setTimeout(()=>{TP.classList.remove("on");TP.innerHTML="";tpState.lastObs=null;tpState.remain=0;tpState.doneUntil=0},8000);
  }else{
    TP.classList.remove("on");TP.innerHTML="";tpState.lastObs=null;tpState.remain=0;
  }
}
function tpTick(){
  if(!tpState.active||tpState.remain<=0)return;
  tpState.remain=Math.max(0,tpState.remain-1);
  const big=TP.querySelector(".big");if(big)big.textContent=tpFormat(tpState.remain);
  const barI=TP.querySelector(".bar i");if(barI)barI.style.width=tpBar((tpState.lastObs?.elapsed_s||0)+1,tpState.remain)+"%";
  if(tpState.eta&&Date.now()/1000>=tpState.eta&&!tpState.lastObs?.overrun){
    const ov=TP.querySelector(".overrun");if(!ov){const d=document.createElement("div");d.className="overrun";TP.appendChild(d)}TP.querySelector(".overrun").textContent="taking longer than its estimate - new guess ~"+tpDur(tpState.remain)+" left";
  }
}
async function tpPoll(){
  if(document.visibilityState!=="visible")return;
  try{const r=await fetch("/api/time/turn",{headers:{"X-MGD":"1"}});const d=await r.json();tpState.active=d.active||false;tpRender(d)}catch(e){}
}
function tpStart(){
  if(tpState.pollTimer)clearInterval(tpState.pollTimer);
  if(tpState.tickTimer)clearInterval(tpState.tickTimer);
  tpState.pollTimer=setInterval(tpPoll,2000);
  tpState.tickTimer=setInterval(tpTick,1000);
  tpPoll();
}
document.addEventListener("visibilitychange",tpStart);
tpStart();
window.addEventListener("resize",()=>S[cur]&&S[cur].send&&S[cur].send());show("mg");
document.querySelector(".tab-wrap").setAttribute("role","tablist");
document.querySelectorAll(".tab").forEach((x,i)=>{x.setAttribute("role","tab");x.tabIndex=0;x.setAttribute("aria-label",x.textContent.trim()+" (Alt+"+(i+1)+")");x.onkeydown=e=>{if(e.key=="Enter"||e.key==" "){e.preventDefault();show(x.dataset.t)}else if(e.key=="ArrowRight"||e.key=="ArrowLeft"){const a=[...document.querySelectorAll(".tab")],j=(a.indexOf(x)+(e.key=="ArrowRight"?1:a.length-1))%a.length;a[j].focus();e.preventDefault()}}});
const _act=act;act=function(t){_act(t);document.querySelectorAll(".tab").forEach(x=>x.setAttribute("aria-selected",x.dataset.t==t?"true":"false"))};act(cur);
const CP=document.createElement("div");CP.id="cp";CP.setAttribute("role","dialog");CP.setAttribute("aria-label","command palette");CP.innerHTML='<div class=box><input id=cpq placeholder="Type a command or tab..." aria-label=search><ul id=cpl role=listbox></ul></div>';document.body.appendChild(CP);
let cpSel=0,cpItems=[];
function cpCmds(){const c=[...document.querySelectorAll(".tab")].map((x,i)=>({n:"Go to "+x.textContent.trim(),k:"Alt+"+(i+1),f:()=>show(x.dataset.t)}));c.push({n:"Reconnect",k:"",f:()=>document.getElementById("re").click()},{n:"Show or hide connections panel",k:"",f:()=>document.getElementById("sb").click()});(window.MGCMDS||[]).forEach(x=>c.push(x));return c}
function cpRender(){const q=document.getElementById("cpq").value.toLowerCase(),l=document.getElementById("cpl");l.innerHTML="";cpItems=cpCmds().filter(c=>c.n.toLowerCase().includes(q));cpSel=Math.min(cpSel,Math.max(0,cpItems.length-1));cpItems.forEach((c,i)=>{const li=document.createElement("li");li.setAttribute("role","option");li.className=i==cpSel?"sel":"";li.tabIndex=-1;const a=document.createElement("span");a.textContent=c.n;const k=document.createElement("kbd");k.textContent=c.k;li.appendChild(a);li.appendChild(k);li.onclick=()=>{cpClose();c.f()};l.appendChild(li)})}
function cpOpen(){CP.classList.add("on");const i=document.getElementById("cpq");i.value="";cpSel=0;cpRender();i.focus()}
function cpClose(){CP.classList.remove("on")}
CP.onclick=e=>{if(e.target===CP)cpClose()};
document.getElementById("cpq").oninput=()=>{cpSel=0;cpRender()};
document.getElementById("cpq").onkeydown=e=>{if(e.key=="Escape")cpClose();else if(e.key=="ArrowDown"){cpSel=Math.min(cpItems.length-1,cpSel+1);cpRender();e.preventDefault()}else if(e.key=="ArrowUp"){cpSel=Math.max(0,cpSel-1);cpRender();e.preventDefault()}else if(e.key=="Enter"&&cpItems[cpSel]){const c=cpItems[cpSel];cpClose();c.f()}};
document.addEventListener("keydown",e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()=="k"){e.preventDefault();CP.classList.contains("on")?cpClose():cpOpen()}else if(e.altKey&&/^[1-9]$/.test(e.key)){const a=document.querySelectorAll(".tab")[+e.key-1];if(a){e.preventDefault();show(a.dataset.t)}}});


(function(){const q=document.getElementById("qs");if(!q)return;
 const send=(txt,enter)=>{const w=S.mg&&S.mg.ws;if(!w||w.readyState!=1){msg("console not connected: press Reconnect");return}w.send(CU+txt+(enter?CR:""));S.mg.term&&S.mg.term.focus()};
 q.querySelectorAll(".chip").forEach(b=>b.onclick=()=>{if(cur!="mg")show("mg");b.dataset.s?send(b.dataset.s,true):send(b.dataset.q,false)});
 const hide=v=>{document.body.classList.toggle("noqs",v);try{localStorage.setItem("mgd.noqs",v?"1":"")}catch(e){}setTimeout(()=>S.mg&&S.mg.send&&S.mg.send(),60)};
 document.getElementById("qx").onclick=()=>hide(true);hide(!!localStorage.getItem("mgd.noqs"));
 window.MGCMDS=(window.MGCMDS||[]).concat([{n:"Show or hide quick start",k:"",f:()=>hide(!document.body.classList.contains("noqs"))}]);
 const tw=document.querySelector(".tab-wrap");const bb=document.getElementById("bar");new MutationObserver(()=>{}).observe(bb,{childList:true});new MutationObserver(()=>tw.querySelectorAll(".tab:not(.tab-underline)").forEach(t=>t.classList.add("tab-underline"))).observe(tw,{childList:true});
})();

(function(){const bar=document.getElementById("bar");function prep(){bar.querySelectorAll(".tab").forEach(t=>{if(!t.hasAttribute("tabindex")){t.setAttribute("tabindex","0");t.setAttribute("role","tab")}t.setAttribute("aria-selected",String(t.classList.contains("on")))})}
prep();new MutationObserver(prep).observe(bar,{subtree:true,childList:true,attributes:true,attributeFilter:["class"]});
bar.addEventListener("keydown",e=>{const t=e.target.closest&&e.target.closest(".tab");if(!t)return;if(e.key==="Enter"||e.key===" "){e.preventDefault();t.click()}else if(e.key==="ArrowRight"||e.key==="ArrowLeft"){const all=[...bar.querySelectorAll(".tab")],i=all.indexOf(t),n=all[(i+(e.key==="ArrowRight"?1:all.length-1))%all.length];n.focus()}})})();
</script><script src="/assets/fx.js"></script></body></html>"""


def recv_exact(sock, n):
    buf = b""
    while len(buf) < n:
        c = sock.recv(n - len(buf))
        if not c:
            raise EOFError
        buf += c
    return buf


def read_frame(sock):
    """-> (fin, opcode, payload); client frames are masked."""
    b1, b2 = recv_exact(sock, 2)
    ln = b2 & 0x7F
    if ln == 126:
        ln = struct.unpack(">H", recv_exact(sock, 2))[0]
    elif ln == 127:
        ln = struct.unpack(">Q", recv_exact(sock, 8))[0]
    if ln > (1 << 20):
        raise EOFError
    mask = recv_exact(sock, 4) if b2 & 0x80 else b""
    data = recv_exact(sock, ln)
    if mask:
        data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
    return bool(b1 & 0x80), b1 & 0x0F, data


def send_frame(sock, lock, op, data=b""):
    n = len(data)
    head = bytes([0x80 | op]) + (bytes([n]) if n < 126 else b"\x7e" + struct.pack(">H", n) if n < 65536 else b"\x7f" + struct.pack(">Q", n))
    with lock:
        sock.sendall(head + data)


OMNI_ABS = re.compile(r"""(["'`(])/(api/|manual/|texte\.json|manual\.json|icon\.png|ui[A-Za-z_]*\.(?:js|css))""")


# the Console look for the embedded Omni Brain UI. Its stylesheet is mostly variable-driven, so the theme first re-points every variable to the Console palette
# (--bg #0b0b0d, --surface #101012, --el #151518, --line #28282e, --text #ececf0, --muted #a5a5b0, --dim #7f7f8c, --red #ef5359, --deep #a72b32, --wash #271416,
# green #9be0a8 / #2c5a37), then overrides the few hard-coded colors of ui.css and of the styles the Omni scripts inject at runtime (those need !important:
# they are appended after this sheet). One UI, no second implementation: the Omni app itself is untouched. tests/omni_theme_check.py lists what is left.
OMNI_THEME = """:root{--bg:#0b0b0d;--bg-elev:#101012;--bg-glass:#101012;--bg-input:#0b0b0d;--bg-card:#101012;--line:#28282e;--line-strong:#a72b32;--line-focus:#ef5359;--ink:#ececf0;--ink-dim:#ececf0;--ink-muted:#a5a5b0;--ink-subtle:#7f7f8c;--ink-faint:#7f7f8c;--ac:#ef5359;--ac-dim:#a72b32;--ac-bg:#271416;--ac-strong:#ef5359;--ac-glow:transparent;--ok:#9be0a8;--ok-bg:#101012;--ok-strong:#9be0a8;--ok-glow:transparent;--wa:#ececf0;--wa-bg:#151518;--wa-strong:#ececf0;--wa-glow:transparent;--er:#ef5359;--er-bg:#271416;--er-strong:#ef5359;--er-glow:transparent;--info:#a5a5b0;--info-bg:#151518;--info-strong:#ececf0;--info-glow:transparent;--glass:#101012;--glass-strong:#151518;--focus-ring:0 0 0 1px #ef5359;--radius-sm:3px;--radius:3px;--radius-lg:3px;--radius-xl:3px;--radius-2xl:3px;--shadow-1:none;--shadow-2:none;--shadow-3:none;--shadow-glass:none;--font-sans:"DejaVu Sans Mono","Liberation Mono",Consolas,monospace;--font-mono:"DejaVu Sans Mono","Liberation Mono",Consolas,monospace;--fs-base:13px;--fs-md:13px;--fs-lg:14px;--fs-xl:15px;--fs-2xl:18px;--fs-3xl:22px}
*{scrollbar-width:thin;scrollbar-color:#28282e #0b0b0d}::selection{background:#a72b32;color:#ececf0}
body{background-image:none}header>img,header>h1{display:none}
header,nav{background:#0b0b0d;backdrop-filter:none}
button.p,button.p:hover{background:#271416;color:#ececf0;border:1px solid #a72b32;box-shadow:none}button.p:hover{border-color:#ef5359}.pill{border-radius:3px}
select{background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%237f7f8c' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpolyline points='6 9 12 15 18 9'%3E%3C/polyline%3E%3C/svg%3E")}
input[type=checkbox],input[type=radio]{accent-color:#ef5359}
.hero{background:#101012}.hero-num,.badge-accent,.klasse-label,.scan-loader{border-color:#a72b32}.scan-loader .spinner{border-color:#a72b32;border-top-color:#ef5359}
pre,pre:hover{color:#ececf0;box-shadow:none}.bar{box-shadow:none}tr:hover td{background:#151518}
.card::before,.card::after{background:none}
.pill.ok,.badge-ok,.klasse-label.code{border-color:#2c5a37}.pill.bad,.badge-err,.klasse-label.de{border-color:#a72b32}
.pill.warn,.pill.info,.badge-warn,.hint-box,.klasse-label.json,.klasse-label.auto{border-color:#28282e}
.klasse-label.reason,.klasse-label.long{background:#151518;color:#a5a5b0;border-color:#28282e}.klasse-label.tool{background:#101012;color:#9be0a8;border-color:#2c5a37}
tr[style*="255,255,255"]{background:#101012!important}.pill[style*="96,165,250"]{border-color:#28282e!important}
.rd-chip{border-radius:3px!important}.rd-chip.ok{border-color:#2c5a37!important}.rd-chip.warn,.rd-chip.info{border-color:#28282e!important}.rd-chip.bad{border-color:#a72b32!important}
.rd-mod{background:rgba(11,11,13,.92)!important;backdrop-filter:none!important}
.mn-toc button,.mn-sec,.mn-shot,.mn-can,.mn-cannot,.mn-resp{border-radius:3px!important}.mn-shot{background:#0b0b0d!important}.mn-can{border-color:#2c5a37!important}.mn-cannot,.mn-resp{border-color:#a72b32!important}
.as-side{background:#101012!important}.as-av{border-color:#a72b32!important;border-radius:3px!important}
.as-msg.u .as-bub{border-color:#a72b32!important;border-radius:3px!important}.as-msg.a .as-bub{box-shadow:none!important;border-radius:3px!important}
button.pill{color:#a5a5b0}button.pill:hover{color:#ececf0}
.bar[style*="hsl(120,"]{background:#101012!important}.bar>i[style*="hsl(120,"]{background:#9be0a8!important}.bar[style*="hsl(45,"]{background:#151518!important}.bar>i[style*="hsl(45,"]{background:#ececf0!important}.bar[style*="hsl(0,"]{background:#271416!important}.bar>i[style*="hsl(0,"]{background:#ef5359!important}
.as-send{background:#271416!important;color:#ececf0!important;border-color:#a72b32!important}.as-send:hover{border-color:#ef5359!important}.as-send.stop{background:transparent!important;color:#ef5359!important}
"""


def omni_proxy(h, method):
    """/omni/<path> -> the API-OMNI-BRAIN UI on BASE, same origin so the iframe works through the single forwarded GUI port. GET and POST only; POST needs the UI's own
    X-Omnipool: 1 header (a cross-site form cannot set it). Text bodies get their absolute URLs moved under /omni/."""
    u = urlparse(h.path)
    path = u.path[len("/omni"):] or "/"
    if method == "GET" and path == "/mgd-theme.css":
        return h.reply(200, OMNI_THEME, "text/css")
    if method == "POST" and (h.headers.get("X-Omnipool") != "1" or not path.startswith("/api/")):
        return h.reply(403, {"error": "forbidden"})
    body = None
    if method == "POST":
        n = int(h.headers.get("Content-Length") or 0)
        if n > (1 << 20):
            return h.reply(413, {"error": "too large"})
        body = h.rfile.read(n)
    hdr = {"X-Omnipool": "1"}
    if h.headers.get("Content-Type"):
        hdr["Content-Type"] = h.headers["Content-Type"]
    req = urllib.request.Request(BASE + path + ("?" + u.query if u.query else ""), data=body, headers=hdr, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            code, data, ct = r.status, r.read(), r.headers.get("Content-Type", "application/octet-stream")
    except urllib.error.HTTPError as e:
        code, data, ct = e.code, e.read(), e.headers.get("Content-Type", "application/json")
    except Exception as e:
        return h.reply(502, {"error": "omnibrain unreachable: %s" % type(e).__name__})
    if re.match(r"(text/html|application/javascript|text/javascript)", ct):
        text = OMNI_ABS.sub(lambda m: m.group(1) + "/omni/" + m.group(2), data.decode("utf-8", "replace"))
        if ct.startswith("text/html"):
            text = text.replace("</head>", '<link rel="stylesheet" href="/omni/mgd-theme.css"></head>', 1)
        data = text.encode()
    h.reply(code, data, ct)


_CHAT = []


def chat():
    """the one mgd_chat.Chat of this GUI process: headless harness runs for the extension's chat dock (argv and env are read fresh for every run)"""
    if not _CHAT:
        import mgd_chat
        # nobody can click "allow" in a headless chat run (a Read/Write outside the cwd hung the job forever, measured 2026-12-04), so shell and file tools are pre-approved here: the VM is the sandbox (host powers stay behind the browser bridge's consent). MGD_CHAT_PERMS overrides.
        perms = shlex.split(os.environ["MGD_CHAT_PERMS"]) if os.environ.get("MGD_CHAT_PERMS") else ["--permission-mode", "acceptEdits", "--settings", json.dumps({"permissions": {"allow": ["Bash", "Read", "Write", "Edit", "Glob", "Grep"]}})]
        _CHAT.append(mgd_chat.Chat(lambda: term_cmd("mg"), os.path.join(HOME, "workspace"), child_env, os.path.join(HOME, ".machine-god", "chat.jsonl"), perms,
                                   sessions()[1]._transcript_dir, int(os.environ.get("MGD_CHAT_TIMEOUT", "900")),
                                   fallback=(__import__("mgd_mouth").answer if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "mgd_mouth.py")) else None)))
    return _CHAT[0]


def chat_post(path, body):
    if path == "/api/chat/send":
        LAST_USER["t"] = time.time()
        r = chat().send(body.get("text"), body.get("conv") or "main",
                        request_id=body.get("request_id"))
    else:
        r = chat().cancel(str(body.get("job", "")))
    return (400 if "error" in r else 200), r


def chat_get(path, q):
    c = chat()
    if path == "/api/chat/poll":
        try:
            after = max(0, int(q.get("after", ["0"])[0]))
        except ValueError:
            after = 0
        r = c.poll(q.get("job", [""])[0], after)
    else:
        r = c.history(q.get("conv", ["main"])[0]) if path == "/api/chat/history" else c.status()
    return (404 if "error" in r else 200), r


def _files_url():
    return os.environ.get("MGD_FILES_URL", "http://10.0.2.100:8868")


def filecards_post(body):
    """/api/filecards {text}: one card per file that really exists on the owner's computer (mgd_filecards asks the files bridge)"""
    import mgd_filecards
    return 200, {"cards": mgd_filecards.cards(str(body.get("text", ""))[:20000])[:6]}


def filecards_open(body):
    """/api/filecards/open {path}: the bridge answers with the viewer URL (carries the per-start token); the page opens it on the owner's computer"""
    req = urllib.request.Request(_files_url() + "/file/open", data=json.dumps({"path": str(body.get("path", ""))}).encode(),
                                 headers={"X-MGD": "1", "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return 200, json.load(r)
    except Exception as e:
        return 502, {"ok": False, "reason": "files bridge not reachable: %s" % e}


def filecards_thumb(path):
    """/api/filecards/thumb?path=: the bridge's thumbnail (PNG) for one card, or a 404"""
    req = urllib.request.Request(_files_url() + "/file/thumb?path=" + quote(path, safe=""), headers={"X-MGD": "1"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return 200, r.read(), r.headers.get("Content-Type", "image/png")
    except Exception:
        return 404, b"", "image/png"


JSON_POSTS = {"/api/dream/settings": dream_settings_post, "/api/dream/now": dream_now_post, "/api/amygdala/appraise": amygdala_appraise, "/api/filecards": filecards_post, "/api/filecards/open": filecards_open, "/api/chat/send": lambda b: chat_post("/api/chat/send", b), "/api/chat/cancel": lambda b: chat_post("/api/chat/cancel", b), "/api/profile": profile_post, "/api/retina/device": retina_device_post, "/api/retina/register": retina_register_post, "/api/retina/push": retina_push_post}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def reply(self, code, body, ctype="application/json"):
        if not isinstance(body, bytes):
            body = (body if isinstance(body, str) else json.dumps(body)).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def json_body(self):
        """the request body as a JSON object, or None after the 4xx reply was sent"""
        n = int(self.headers.get("Content-Length") or 0)
        if n > 65536:
            self.reply(413, {"error": "body too large"})
            return None
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            body = None
        if not isinstance(body, dict):
            self.reply(400, {"error": "a JSON object is required"})
            return None
        return body

    def media(self, method):
        """/api/media*: Console media viewer (mgd_media): screenshots, charts, diagrams the model put in the inbox"""
        import mgd_media
        n = int(self.headers.get("Content-Length") or 0) if method == "POST" else 0
        st, hd, body = mgd_media.handle(method, self.path, {}, lambda: self.rfile.read(min(n, 65536)))
        self.send_response(st)
        for k, v in hd.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def image(self, method):
        """/api/image/*, /api/upload, /api/research: AI image studio + file drops (mgd_image); ChatGPT work goes through the host bridge"""
        import mgd_image
        n = int(self.headers.get("Content-Length") or 0) if method == "POST" else 0
        st, hd, body = mgd_image.handle(method, self.path, self.headers, lambda lim: self.rfile.read(min(n, lim)))
        if self.path.startswith("/api/logins/setup") and st == 200:      # self-setup after the owner moved his logins: switch the Codex bridge on when codex exists
            try:
                r = json.loads(body)
                if (r.get("codex") or {}).get("codex_cli"):
                    r["codex_bridge_switch"] = connector_set("chatgpt", True)[1]
                body = json.dumps(r).encode()
            except (ValueError, TypeError, KeyError):
                pass
        self.send_response(st)
        for k, v in hd.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        try:
            if self.path.startswith("/api/media"):
                return self.media("GET")
            if self.path.startswith(("/api/image/", "/api/logins/")):
                return self.image("GET")
            u = urlparse(self.path)
            if u.path == "/":
                self.reply(200, __import__("mgd_tube_ui").inject(__import__("mgd_chromeview").inject(sessions()[0].inject(PAGE))), "text/html; charset=utf-8")
            elif u.path == "/api/search":
                self.reply(200, omni_search(parse_qs(u.query).get("q", [""])[0]))
            elif u.path == "/health":
                self.reply(200, {"vm": "entityos", "harness": "machine-god " + HARNESS_VERSION, "omnibrain": OMNI["ok"]})
            elif u.path == "/api/selftest":
                self.reply(200, selftest())
            elif u.path == "/api/config":
                self.reply(200, config())
            elif u.path == "/api/immune":
                self.reply(200, immune_status())
            elif u.path == "/api/pool":
                self.reply(200, pool_view())
            elif u.path == "/api/models":
                self.reply(200, models_view())
            elif u.path == "/api/connectors":
                self.reply(200, connectors_view())
            elif u.path == "/api/auth":
                self.reply(200, auth_view())
            elif u.path == "/api/quota":
                self.reply(200, quota_view())
            elif u.path == "/api/brain":
                self.reply(200, brain_status())
            elif u.path == "/api/time/turn":
                try:
                    import mgd_grf_time as TM
                    self.reply(200, TM.TimeSense().turn_status(time.time()))
                except Exception:
                    self.reply(200, {"active": False})
            elif u.path == "/api/name":
                self.reply(200, frank_name().public())      # {} until he has chosen: the header shows nothing, no comment
            elif u.path == "/api/name/envelope":
                self.reply(200, frank_name().envelope())    # the identity field for inter-Frank messages
            elif u.path == "/api/name/peers":
                self.reply(200, {"peers": frank_name().peers()})
            elif u.path == "/api/name/peer":                # ?fid=<id>[&summarize=1]: profile + last 200 events; summarize = one model call, on demand
                n, q = frank_name(), parse_qs(u.query)
                if q.get("summarize"):
                    n.peer_summary((q.get("fid") or [""])[0], force=True)
                self.reply(200, n.peer((q.get("fid") or [""])[0]))
            elif u.path == "/api/name/guard":
                self.reply(200, frank_name().guard.status())
            elif u.path == "/api/name/persona":
                n = frank_name()
                self.reply(200, {"persona": n.persona(), "maturity": n.measure(record=False), "last_choose": n.diag()})
            elif u.path == "/api/grf":
                self.reply(200, grf_status())
            elif u.path == "/api/epq":
                self.reply(200, epq_status("probe=1" in (u.query or "")))
            elif u.path == "/api/epq/selftest":
                self.reply(200, epq_selftest())
            elif u.path == "/api/gwt/selftest":
                self.reply(200, gwt_selftest())
            elif u.path in ("/api/gwt/inbox", "/api/gwt/why", "/api/gwt/calibration"):
                self.reply(*gwt_get(u.path, parse_qs(u.query)))
            elif u.path == "/api/gwt/status":
                self.reply(200, gwt_status())
            elif u.path == "/api/gwt/vergleich":
                import mgd_fasgwt_adapter
                self.reply(200, mgd_fasgwt_adapter.summary(gwt_store().path, float(parse_qs(u.query).get("since", ["0"])[0])))
            elif u.path == "/api/gwt/immune":
                self.reply(*gwt_immune_view(u.path))
            elif u.path == "/api/gwt/okulus":
                self.reply(200, dict(gwt_okulus().status(), gate_on=os.path.exists(os.path.join(HOME, ".machine-god", "okulus", "VORSTUFE_GATE_AN"))))
            elif u.path == "/api/gwt/okulus/log":
                self.reply(*okulus_log_get(parse_qs(u.query)))
            elif u.path == "/api/gwt/collectors":
                self.reply(200, dict(_collected))
            elif u.path == "/api/amygdala":
                self.reply(200, amygdala_view())
            elif u.path == "/api/acc":
                self.reply(200, gwt_acc().status())
            elif u.path == "/api/thalamus":
                rt = gwt_router(gwt_store())
                self.reply(200, rt.gate_status() if hasattr(rt, "touch_user") else {"mode": "none"})
            elif u.path == "/api/kanaele":
                self.reply(200, dict(gwt_kanaele().view(), off=os.path.exists(os.path.join(HOME, ".machine-god", "kanaele", "AUS"))))
            elif u.path == "/api/inhalt":
                self.reply(200, gwt_inhalt().view())
            elif u.path == "/api/cdaemon/eea":
                self.reply(200, gwt_eea().metrics())
            elif u.path == "/api/cdaemon/stream":
                self.reply(200, cdaemon_stream(parse_qs(u.query)))
            elif u.path == "/api/cdaemon":
                self.reply(200, gwt_cdaemon().status())
            elif u.path in ("/api/dream", "/api/dream/list", "/api/dream/settings"):
                self.reply(*dream_get(u.path, parse_qs(u.query)))
            elif u.path == "/api/omni/roles":
                self.reply(200, gwt_roles().view())
            elif u.path == "/api/kamera/status":
                self.reply(200, kamera_status())
            elif u.path == "/api/chatgpt/route":
                self.reply(200, chatgpt_route_view())
            elif u.path == "/api/gwt/vorfilter":
                self.reply(200, gwt_vorfilter().status())
            elif u.path == "/api/gwt/vorstufe":
                self.reply(200, {"lessons": len(gwt_vorstufe().lessons), "off": os.path.exists(os.path.join(HOME, ".machine-god", "gwt-vorstufe", "AUS")), "llm": bool(gwt_vorstufe().llm), "stats": gwt_vorstufe().stats})
            elif u.path == "/api/status-check":
                self.reply(200, status_check())
            elif u.path == "/api/profile":
                self.reply(200, profile_get())
            elif u.path in ("/api/chat/poll", "/api/chat/history", "/api/chat/status"):
                self.reply(*chat_get(u.path, parse_qs(u.query)))
            elif u.path == "/api/filecards/thumb":
                c, b, ct = filecards_thumb(parse_qs(u.query).get("path", [""])[0])
                self.reply(c, b, ct)
            elif u.path == "/api/sessions":
                self.reply(*sessions()[0].handle(sessions()[1], "GET", u.path, None))
            elif u.path == "/api/retina/devices":
                self.reply(*retina_devices_get())
            elif u.path == "/api/export/info":
                self.reply(200, export_info())
            elif u.path == "/api/export/unified.db":
                export_unified_db(self)
            elif u.path in STATIC:
                rel, ctype = STATIC[u.path]
                try:
                    self.reply(200, open(os.path.join(OPT, rel), "rb").read(), ctype)
                except OSError:
                    self.reply(404, {"error": "missing asset"})
            elif u.path.startswith("/assets/"):
                name = u.path[len("/assets/"):]
                if not name or "/" in name or ".." in name:
                    self.reply(400, {"error": "bad asset name"})
                    return
                asset_path = os.path.join(OPT, "assets", name)
                if not os.path.isfile(asset_path):
                    self.reply(404, {"error": "asset not found"})
                    return
                ext = os.path.splitext(name)[1].lower()
                ctype = {".svg": "image/svg+xml", ".gif": "image/gif", ".png": "image/png", ".js": "application/javascript", ".css": "text/css", ".html": "text/html; charset=utf-8", ".json": "application/json", ".woff2": "font/woff2", ".ttf": "font/ttf"}.get(ext, "application/octet-stream")
                try:
                    st = os.stat(asset_path); etag = '"%x-%x"' % (st.st_mtime_ns, st.st_size)
                    if self.headers.get("If-None-Match") == etag:   # css/js revalidate on every load (an edited asset must show at once), images stay cached
                        self.send_response(304); self.send_header("ETag", etag); self.send_header("Cache-Control", "no-cache"); self.end_headers(); return
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self.send_header("ETag", etag)
                    self.send_header("Cache-Control", "no-cache" if ext in (".css", ".js") else "max-age=3600")
                    self.send_header("Content-Length", str(os.path.getsize(asset_path)))
                    self.end_headers()
                    with open(asset_path, "rb") as f:
                        shutil.copyfileobj(f, self.wfile, 65536)
                except OSError:
                    pass
            elif u.path == "/omni" or u.path.startswith("/omni/"):
                omni_proxy(self, "GET")
            elif u.path == "/ws":
                self.websocket(parse_qs(u.query).get("term", [""])[0], parse_qs(u.query).get("session", [""])[0])
            else:
                self.reply(404, {"error": "not found"})
        except (BrokenPipeError, ConnectionResetError, EOFError):
            pass

    def do_POST(self):
        if self.path.startswith("/api/media"):
            return self.media("POST")
        if self.path.startswith(("/api/image/", "/api/upload", "/api/research", "/api/logins/")):
            return self.image("POST")
        """/api/immune/drill?unit=<unit>: ask the immune daemon (root) to stop one registered unit once, to prove it brings it back."""
        u = urlparse(self.path)
        if u.path.startswith("/omni/"):
            return omni_proxy(self, "POST")
        if self.headers.get("X-MGD") != "1":
            return self.reply(404, {"error": "not found"})
        if u.path in ("/api/name/verify", "/api/name/rollback", "/api/name/encounter"):
            n = int(self.headers.get("Content-Length") or 0)
            try:
                b = json.loads(self.rfile.read(min(n, 65536)) or b"{}")
            except ValueError:
                return self.reply(400, {"error": "bad json"})
            if u.path == "/api/name/encounter":             # {frank_id|fid, kind, text, ref}: what happened with another Frankenstein (redacted, in name.db only)
                return self.reply(200, frank_name().handle_encounter(b if isinstance(b, dict) else {}))
            if u.path == "/api/name/verify":                # inbound inter-Frank message: who claims to speak?
                return self.reply(200, frank_name().verify(b))
            return self.reply(200, frank_name().rollback(b.get("to_id")))
        q = parse_qs(u.query)
        if u.path in JSON_POSTS:
            body = self.json_body()
            return None if body is None else self.reply(*JSON_POSTS[u.path](body))
        if u.path in ("/api/sessions", "/api/sessions/rename"):
            body = self.json_body()
            return None if body is None else self.reply(*sessions()[0].handle(sessions()[1], "POST", u.path, body))
        if u.path == "/api/model":
            return self.reply(*model_set(q.get("set", [""])[0]))
        if u.path == "/api/auth":
            return self.reply(*auth_set(q.get("set", [""])[0]))
        if u.path == "/api/connector":
            return self.reply(*connector_set(q.get("name", [""])[0], q.get("on", ["0"])[0] == "1"))
        if u.path in ("/api/gwt/immune/tick", "/api/gwt/immune/daily", "/api/gwt/immune/arm"):
            return self.reply(*gwt_immune_view(u.path, q, post=True))
        if u.path in ("/api/omni/respawn", "/api/omni/probe", "/api/omni/rescan"):
            return self.reply(200, roles_post(u.path, q))
        if u.path == "/api/gwt/collectors/tick":
            return self.reply(200, gwt_collectors_tick())
        if u.path == "/api/amygdala/tick":
            return self.reply(200, gwt_amygdala().tick())
        if u.path == "/api/acc/tick":
            return self.reply(200, gwt_acc().tick())
        if u.path == "/api/kanaele/tick":
            return self.reply(200, gwt_kanaele().tick())
        if u.path == "/api/inhalt/tick":
            return self.reply(200, gwt_inhalt().tick())
        if u.path == "/api/cdaemon/eea/step":
            return self.reply(200, {"decision": gwt_eea().step(), "metrics": gwt_eea().metrics()})
        if u.path == "/api/cdaemon/tick":
            return self.reply(200, {"fired": gwt_cdaemon().tick_all(), "status": gwt_cdaemon().status()})
        if u.path == "/api/gwt/okulus/tick":
            return self.reply(200, {"result": gwt_okulus().tick()})
        if u.path == "/api/gwt/vorfilter/lauf":            # a free helper reports a run (agent, review ...): it comes back into every other session once (mgd_rueckgriff.Ledger)
            n = int(self.headers.get("Content-Length") or 0)
            try:
                b = json.loads(self.rfile.read(min(n, 65536)) or b"{}") if n > 0 else {}
                e = gwt_vorfilter().lauf(str(b.get("kind") or "helfer")[:20], str(b.get("text") or "")[:400], [str(x) for x in (b.get("dateien") or [])][:6], str(b.get("sid") or "")[:64])
                return self.reply(200, {"ok": bool(e)})
            except (ValueError, ImportError, OSError, sqlite3.Error) as e:
                return self.reply(500, {"error": "%s: %s" % (type(e).__name__, str(e)[:200])})
        if u.path == "/api/gwt/auswertung":
            n = int(self.headers.get("Content-Length") or 0)
            try:
                return self.reply(200, gwt_auswertung(json.loads(self.rfile.read(min(n, 262144)) or b"{}") if n > 0 else {}))
            except (ValueError, ImportError, OSError, sqlite3.Error) as e:
                return self.reply(500, {"error": "%s: %s" % (type(e).__name__, str(e)[:200])})
        if u.path.startswith("/api/gwt/"):
            n = int(self.headers.get("Content-Length") or 0)
            return self.reply(*gwt_post(u.path, q, self.rfile.read(min(n, 262144)) if n > 0 else b""))
        if u.path != "/api/immune/drill":
            return self.reply(404, {"error": "not found"})
        unit = parse_qs(u.query).get("unit", [""])[0]
        if not re.fullmatch(r"mgd-[a-z]+\.service", unit):
            return self.reply(400, {"error": "bad unit"})
        d = os.path.join(HOME, ".machine-god", "immune")
        try:
            open(os.path.join(d, "drill"), "w").write(unit)
        except OSError as ex:
            return self.reply(500, {"error": str(ex)})
        self.reply(200, {"drill": unit})

    def websocket(self, term, session=""):
        key = self.headers.get("Sec-WebSocket-Key", "")
        origin = self.headers.get("Origin")
        if term not in TERMS or not key or self.headers.get("Upgrade", "").lower() != "websocket":
            return self.reply(400, {"error": "bad websocket request"})
        if origin and urlparse(origin).netloc != self.headers.get("Host", ""):
            return self.reply(403, {"error": "origin"})
        acc = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
        self.wfile.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: %s\r\n\r\n" % acc).encode())
        self.wfile.flush()
        self.close_connection = True
        sock, lock = self.connection, threading.Lock()
        sock.settimeout(None)
        master, slave = os.openpty()
        proc = subprocess.Popen(term_cmd(term) + (sessions()[0].safe_argv(sessions()[1], session) if term == "mg" else []), stdin=slave, stdout=slave, stderr=slave, cwd=os.path.join(HOME, "workspace"), env=child_env(),
                                preexec_fn=lambda: (os.setsid(), fcntl.ioctl(0, termios.TIOCSCTTY, 0)), close_fds=True)
        os.close(slave)
        alive = threading.Event()
        alive.set()

        def pump():
            try:
                while alive.is_set():
                    r, _, _ = select.select([master], [], [], 0.5)
                    if r:
                        d = os.read(master, 65536)
                        if not d:
                            break
                        send_frame(sock, lock, 2, d)
                    elif proc.poll() is not None:
                        break
            except (OSError, EOFError):
                pass
            alive.clear()
            try:
                send_frame(sock, lock, 8)
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        threading.Thread(target=pump, daemon=True).start()
        buf = b""
        try:
            while alive.is_set():
                fin, op, data = read_frame(sock)
                if op == 8:
                    break
                if op == 9:
                    send_frame(sock, lock, 10, data)
                    continue
                if op in (0, 1, 2):
                    buf += data
                    if not fin:
                        continue
                    msg, buf = buf, b""
                    if op != 2 and msg[:1] == b"{":
                        try:
                            c, r = json.loads(msg)["resize"]
                            fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", int(r), int(c), 0, 0))
                            continue
                        except (ValueError, KeyError, TypeError):
                            pass
                    os.write(master, msg)
        except (EOFError, OSError):
            pass
        finally:
            alive.clear()
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(timeout=2)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            try:
                os.close(master)
            except OSError:
                pass


if __name__ == "__main__":
    try:
        import mgd_media
        threading.Thread(target=lambda: [(mgd_media.watch_workspace(), time.sleep(6)) for _ in iter(int, 1)], daemon=True).start()
    except Exception as e:
        print("media watcher off:", e)
    ThreadingHTTPServer.daemon_threads = True
    OMNI["ok"] = omnibrain_probe()  # prime once so the first /health is right; /health itself must stay instant
    threading.Thread(target=omni_refresh, daemon=True).start()
    if os.environ.get("MGD_GWT_IMMUNE", "1") != "0":
        threading.Thread(target=gwt_immune_loop, daemon=True).start()
    if os.environ.get("MGD_OKULUS", "1") != "0":
        threading.Thread(target=gwt_okulus_loop, daemon=True).start()
        if os.environ.get("MGD_NAME", "1") != "0":
            threading.Thread(target=frank_name_loop, daemon=True).start()
    if os.environ.get("MGD_CDAEMON", "1") != "0":
        threading.Thread(target=gwt_cdaemon_loop, daemon=True).start()
        if os.environ.get("MGD_DREAM", "1") != "0":
            threading.Thread(target=gwt_dream_loop, daemon=True).start()
    if os.environ.get("MGD_COLLECTORS", "1") != "0":
        threading.Thread(target=gwt_collectors_loop, daemon=True).start()
    if os.environ.get("MGD_KANAELE", "1") != "0":
        threading.Thread(target=gwt_kanaele_loop, daemon=True).start()
    if os.environ.get("MGD_INHALT", "1") != "0":
        threading.Thread(target=gwt_inhalt_loop, daemon=True).start()
    if os.environ.get("MGD_AMYGDALA", "1") not in ("0", "off"):
        threading.Thread(target=gwt_amygdala_loop, daemon=True).start()
    ThreadingHTTPServer((os.environ.get("MGD_GUI_BIND", "0.0.0.0"), PORT), Handler).serve_forever()   # in the VM 0.0.0.0 (QEMU forwards host 127.0.0.1 only); a local run on the host should set MGD_GUI_BIND=127.0.0.1
