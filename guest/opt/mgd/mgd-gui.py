#!/usr/bin/env python3
"""MGD GUI server (runs inside the EntityOS guest as user mg): xterm.js page, stdlib WebSocket pty bridge, health/selftest/config.
Env overrides (for local tests): MGD_GUI_PORT, MGD_HOME_DIR, MGD_OPT_DIR, MGD_TERM_MG_CMD."""
import sys, shutil, sqlite3, tempfile, base64, fcntl, hashlib, json, os, re, select, shlex, signal, socket, struct, subprocess, termios, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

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


def gwt_selftest():
    """run the Global Workspace checks inside the guest on a throw-away DB: the OMEGA GWT port and its modules always, the older star bus
    (frank3_gwt: bounded queue, conservation law, failure drill, registry) only in a guest that carries the star tree the bus belongs to"""
    star = os.path.join(HOME, ".claude", "star")
    bus = os.path.exists(os.path.join(star, "frank3_gwt.py"))   # a guest built from a clean home has no star tree: its workspace is the port alone
    tmp = tempfile.mkdtemp(prefix="gwt-")
    try:
        src = os.path.join(HOME, ".local", "share", "agentzero", "unified.db")
        sc, dc = sqlite3.connect("file:%s?mode=ro" % src, uri=True), sqlite3.connect(os.path.join(tmp, "t.db"))
        sc.backup(dc)   # the checks write to the DB they get: give them a throw-away copy of the guest schema, never the live brain
        sc.close(), dc.close()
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
        for name in ("mgd_gwt_hook", "mgd_rl2", "mgd_gwt_router", "mgd_gwt_immune", "mgd_vorstufe", "mgd_okulus", "mgd_roles", "mgd_collectors", "mgd_cdaemon", "mgd_eea_math", "mgd_eea_gate", "mgd_eea_store", "mgd_eea_bench", "mgd_eea_info", "mgd_eea_hyper", "mgd_eea_spsa", "mgd_eea_grid", "mgd_eea"):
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
        return dict(gwt_store().status(), ok=True, hook_events=wired, router=gwt_router(gwt_store()).status())
    except (ImportError, OSError, sqlite3.Error) as e:
        return {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:200])}


def gwt_router(s):
    """the signal router of a store (who gets what, how, when, why): one per store"""
    if getattr(s, "_router", None) is None:
        import mgd_gwt_router
        s._router = mgd_gwt_router.Router(s)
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


_eyes = False


def gwt_eyes():
    """the guest's OWN Retina as read() -> {'text','hash'} or None (text only); None when the module is missing. One instance for Okulus and the collectors."""
    global _eyes
    if _eyes is False:
        try:
            import mgd_okulus, mgd_retina               # own Retina only; without the module there are simply no eyes
            _eyes = mgd_okulus.own_retina(mgd_retina.Retina(os.path.join(HOME, ".machine-god", "retina")))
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


def gwt_auswertung(b):
    """POST /api/gwt/auswertung {prompt,cands}: the GWT's ONE evaluation text for the main entity = LAGE (Okulus) + DENKEN (pre-stage incl. world model) + SIGNALE (router line)"""
    import mgd_vorstufe
    s, vs = gwt_store(), gwt_vorstufe()
    rt, cands = gwt_router(s), [c for c in b.get("cands", []) if isinstance(c, dict) and isinstance(c.get("id"), str)]
    res = vs.run(str(b.get("prompt", "")), [{"id": c["id"], "text": c.get("payload") or c.get("text", "")} for c in cands]) if vs.llm and not os.path.exists(os.path.join(HOME, ".machine-god", "gwt-vorstufe", "AUS")) else {"ok": False, "block": "", "error": "off"}
    vs.post(rt, res)
    r = rt.cycle(str(b.get("prompt", "")), cands, b.get("budget_tokens"), b.get("budget_chars"))
    text = mgd_vorstufe.auswertung(gwt_okulus().latest_line(), res.get("block", ""), r["line"] if r["injected"] else "")
    return {"mode": r["mode"], "injected": bool(text) and r["mode"] == "active", "line": text, "vorstufe": {k: res.get(k) for k in ("ok", "error", "model", "rounds", "entlastung")}}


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
                r = rt.cycle(str(b.get("prompt", "")), cands, b.get("budget_tokens"), b.get("budget_chars"))
                keep = ("relevance", "value", "rank", "admitted", "reject")
                return 200, {"mode": r["mode"], "injected": r["injected"], "line": r["line"], "selected": [c["id"] for c in r["selected"]],
                             "interrupts": r.get("interrupts", []), "dropped": r.get("dropped", []),
                             "excluded": r["excluded"], "scored": [dict({k: x[k] for k in keep}, id=x["cand"]["id"]) for x in r["scored"]]}
            if path == "/api/gwt/learn":
                res = s.learn_turn(str(b.get("prompt", "")), cands + rt.pending_cands(), str(b.get("answer", "")))
                res["signals_counted"] = rt.outcome(res)   # the same attribution that trains retrieval also calibrates the router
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


AUTH_MODES = ("auto", "omni", "subscription")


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


def omnibrain_probe():
    k = read_key()
    try:
        req = urllib.request.Request(BASE + "/v1/models", headers={"x-api-key": k, "Authorization": "Bearer " + k})
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status == 200
    except Exception:
        return False


ANTHROPIC_MODELS = ["claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5", "claude-fable-5-1"]
DEFAULT_MODEL = "claude-sonnet-5-5"
MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_./:@-]{0,119}$")
CONNECTORS = {"chatgpt": "ChatGPT bridge", "grok": "Grok bridge", "github": "GitHub connector"}
CAT = {"t": 0.0, "data": None}
_state_lock = threading.Lock()


def state_path(name):
    return os.path.join(HOME, ".machine-god", name)


def model_get():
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
    d["current"], d["default"] = model_get(), DEFAULT_MODEL
    return d


def model_set(m):
    if not MODEL_RE.match(m or ""):
        return 400, {"error": "bad model id"}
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


def brain_status():
    """/api/brain: the guest's own unified.db (counts only, read-only), the RL2 index and one probe query. No row content beyond the probe hit titles."""
    import sqlite3
    home = "/home/mg"
    out = {"mounted": any(" %s/.brain " % home in l for l in open("/proc/mounts"))}
    db, rl = home + "/.local/share/agentzero/unified.db", home + "/.claude/star/rl2/rl2.db"
    try:
        c = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
        out["tables"] = c.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
        out["rows"] = {t: c.execute("SELECT count(*) FROM %s" % t).fetchone()[0] for t in ("fehler", "durable_memory", "themen_status", "entityos_arbeitspaket", "artikel_suchtext")}
        out["private_tables"] = [n for (n,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name GLOB '[kv][bu]*' AND name IN ('kb_zugang','kb_konto')")] + \
            [n for (n,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE 'vault_%' OR name LIKE 'bank_%' OR name LIKE 'phone_%')")]
        c.close()
        r = sqlite3.connect("file:%s?mode=ro" % rl, uri=True)
        out["rl2_docs"] = r.execute("SELECT count(*) FROM docs").fetchone()[0]
        r.close()
    except Exception as e:
        out["error"] = str(e)[:200]
    out["host_state_absent"] = not os.path.exists(home + "/.claude/star/rl2/net.bin") or None
    try:
        p = subprocess.run(["python3", home + "/.claude/star/modules/rl2/rl2.py", "q", "what is Machine God"], capture_output=True, text=True, timeout=60,
                           stdin=subprocess.DEVNULL, env=dict(os.environ, HOME=home))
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
            "excluded": excl, "harness": "machine-god 0.1.2", "cli_version": ver}


PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>FranKenstein (EntityOS)</title>
<link rel="stylesheet" href="/static/xterm.css"><style>
:root{--bg:#0b0b0d;--surface:#101012;--el:#151518;--line:#28282e;--text:#ececf0;--muted:#a5a5b0;--dim:#7f7f8c;--red:#ef5359;--deep:#a72b32;--wash:#271416}
*{box-sizing:border-box}html,body{margin:0;height:100%;background:var(--bg);color:var(--text);font:13px "DejaVu Sans Mono","Liberation Mono",Consolas,monospace}
body{display:flex;flex-direction:column;overflow:hidden}
#hd{display:flex;align-items:center;gap:18px;height:52px;padding:0 24px;border-bottom:1px solid var(--line);flex:none;white-space:nowrap;overflow:hidden}
#hd svg{width:26px;height:26px;flex:none}#hd b{font:700 17px Inter,"Segoe UI",Arial,sans-serif;letter-spacing:1.5px}#hd b i{font-style:normal;font-weight:400;color:var(--muted)}
#hd .sub{font-size:10px;letter-spacing:2px;line-height:1.5;color:var(--muted);border-left:1px solid var(--line);padding-left:14px}
#hl{margin-left:auto;color:var(--dim);font-size:12px;overflow:hidden;text-overflow:ellipsis}#msg{color:var(--red);font-size:12px;overflow:hidden;text-overflow:ellipsis}
#bar{display:flex;align-items:stretch;gap:26px;height:44px;padding:0 24px;border-bottom:1px solid var(--line);flex:none;overflow-x:auto;white-space:nowrap}
.tab{display:flex;align-items:center;cursor:pointer;color:var(--muted);border-bottom:2px solid transparent;padding-top:2px}.tab:hover{color:#fff}
.tab.on{color:#fff;border-bottom-color:var(--red)}.tab.on::before{content:">_";color:var(--red);margin-right:9px;font-weight:700}
button{font:inherit;color:var(--text);background:var(--el);border:1px solid var(--line);border-radius:4px;cursor:pointer;padding:5px 10px}button:hover{border-color:var(--deep);color:#fff}
#sb{margin-left:auto;align-self:center}#re{align-self:center;border-color:var(--deep);background:var(--wash)}
#main{flex:1;display:flex;min-height:0}#panes{flex:1;position:relative;min-width:0;margin:10px 8px 8px 24px}
.pane{position:absolute;inset:0;display:none}.pane.on{display:block}
.disc{position:absolute;top:10px;right:16px;z-index:20;padding:3px 10px;border:1px solid var(--deep);background:var(--wash);color:var(--red);font:12px/1.5 ui-monospace,Menlo,Consolas,monospace;cursor:pointer;user-select:none;white-space:nowrap}.disc:hover{border-color:var(--red)}
#side{width:256px;flex:none;border-left:1px solid var(--line);padding:16px 20px;overflow:auto;display:flex;flex-direction:column;gap:8px}body.ns #side{display:none}
#side h5{margin:10px 0 4px;font-size:11px;font-weight:400;letter-spacing:3px;color:var(--muted)}#side .hint{color:var(--dim);font-size:11px;margin-bottom:4px}
#cn{display:flex;flex-direction:column;gap:8px}
.pill{display:flex;align-items:center;justify-content:space-between;gap:8px;cursor:pointer;color:var(--text);padding:5px 0}.pill:hover{color:#fff}
.pill .ps,#epq{font-size:11px;border:1px solid var(--line);border-radius:3px;padding:2px 7px;color:var(--dim)}.pill.on .ps{color:#9be0a8;border-color:#2c5a37}
.pill.none .ps{border-style:dashed}#epq{display:block;cursor:default;color:var(--muted)}
#mb,#au{display:block;width:100%;text-align:left;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#side .motto{margin-top:auto;color:var(--dim);font-size:12px;line-height:1.6;border-top:1px solid var(--line);padding-top:12px}#side .motto::first-line{color:var(--red)}
#mp{position:absolute;top:104px;right:264px;width:min(560px,90%);background:var(--el);border:1px solid var(--deep);border-radius:6px;z-index:9;display:none;padding:8px}
body.ns #mp{right:8px}#mp h4{margin:8px 0 3px;color:var(--red);font-weight:400}#mp .n{color:var(--dim);font-size:12px;margin-bottom:3px}
#mp .m{display:block;width:100%;text-align:left;margin:2px 0;padding:4px 8px}#mp .m.cur{background:var(--deep)}#mp .m.dis{opacity:.4;cursor:not-allowed}#mp .m:focus{outline:1px solid var(--red)}
#mq{width:100%;box-sizing:border-box;background:var(--bg);color:var(--text);border:1px solid var(--line);border-radius:4px;padding:6px 8px;font:inherit;outline:none}#mq:focus{border-color:var(--red)}
#ml{max-height:56vh;overflow:auto;margin-top:4px}#mp .n.w{color:var(--text);background:var(--wash);border-left:2px solid var(--red);padding:5px 8px;margin:6px 0}#mp .ap{margin-left:6px}#mp .tg{display:block;margin:8px 0 2px;color:var(--muted)}
#p-roles .rt{margin-bottom:10px;color:var(--muted)}#p-roles .rc{border:1px solid var(--line);border-radius:6px;padding:10px 14px;margin:8px 0;background:var(--surface);max-width:760px}
#p-roles h3{margin:0 0 2px;color:var(--red);font-weight:400}#p-roles .rn{color:var(--dim);font-size:12px;margin:2px 0}#p-roles .rm{color:#fff;margin:4px 0}
.term-btn{background:var(--surface);color:var(--text);border:1px solid var(--line);border-radius:3px;padding:6px 12px;font:inherit;cursor:pointer}
.term-btn:hover{border-color:var(--deep);color:#fff}
.term-btn:focus{outline:1px solid var(--red)}
#p-stream.on{display:flex;flex-direction:column}
.stream-head{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.stream-head .mode{font-size:12px;color:var(--muted);white-space:pre}
.stream-log{flex:1;min-height:0;overflow:auto;margin-top:8px;border:1px solid var(--line);background:var(--surface);padding:8px 10px;font-size:12px;line-height:1.5}
.stream-line{display:flex;gap:10px;padding:1px 0}.stream-line.dim{color:var(--muted)}
.stream-time{color:var(--dim);flex:none}
.stream-kind{flex:none;width:22ch;overflow:hidden;color:var(--red);font-weight:700}.stream-line.dim .stream-kind{color:var(--dim);font-weight:400}
.stream-text{flex:1;white-space:pre-wrap;word-break:break-word}
.stream-empty{color:var(--muted)}
#p-roles .rok{color:#9be0a8}#p-roles .rbad{color:var(--red)}#p-roles .rrow{margin:6px 0}#p-roles .rb{margin-right:6px}
@media(max-width:900px){#side,body.ns #side{display:none;position:absolute;right:0;top:97px;bottom:0;background:var(--surface);z-index:8}body.so #side{display:flex}#hd .sub{display:none}#panes{margin-left:10px}}
</style></head><body><div id="hd"><svg viewBox="0 0 32 32"><path d="M6 25V8l5-3 5 3 5-3 5 3v17l-5 3-5-3-5 3-5-3Z" fill="none" stroke="#ef5359" stroke-width="1.6"/><path d="M11 11v10m5-7v9m5-12v10" stroke="#ef5359" stroke-width="1.6"/></svg>
<b>FRAN<i>KENSTEIN</i></b><span id="msg"></span><span id="hl" title="live from /health">…</span></div>
<div id="bar"><div class="tab on" data-t="mg">Console</div><div class="tab" data-t="omni">Omni Brain</div><div class="tab" data-t="roles">Free API</div><div class="tab" data-t="stream">Consciousness Stream</div>
<button id="sb" title="show or hide the connections panel">Connections</button><button id="re">Reconnect</button></div><div id="mp"><input id="mq" type="text" placeholder="Search models…" autocomplete="off" spellcheck="false"><div id="mi"></div><div id="ml"></div></div>
<div id="main"><div id="panes"><div class="pane on" id="p-mg"></div><div class="pane" id="p-roles" style="overflow:auto;padding:12px"></div><div class="pane" id="p-stream" style="padding:12px;box-sizing:border-box"></div><div class="pane" id="p-omni"><iframe id="omf" title="API-OMNI-BRAIN" style="border:0;width:100%;height:100%;background:#fff"></iframe></div></div>
<aside id="side"><h5>CONNECTIONS</h5><div class="hint">live state, click to switch</div><div id="cn"></div><span id="epq" class="none" title="EPQ">EPQ: …</span>
<h5>SESSION</h5><button id="mb" title="choose model">model: …</button><button id="au" title="how the FranKenstein terminal gets its model: Omni Brain (no Claude subscription) or the CLI login">auth: …</button>
<div class="motto">Measure first.<br>Then believe.</div></aside></div>
<script src="/static/xterm.js"></script><script src="/static/addon-fit.js"></script><script>
const J=(u,o)=>fetch(u,o).then(r=>r.json());
const msg=t=>{document.getElementById("msg").textContent=t;setTimeout(()=>{document.getElementById("msg").textContent=""},9000)};
let MD=null,MQ="",MALL=false,MRUN=null;
const mpOpen=()=>document.getElementById("mp").style.display=="block";
function el(t,c,x){const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e}
async function loadModels(){const [d,a]=await Promise.all([J("/api/models"),J("/api/auth")]);MD=d;MD.auth=a.effective;if(MRUN===null)MRUN=d.current;
 document.getElementById("mb").textContent="model: "+d.current+(MD.auth=="subscription"?" (omni only)":d.current!=MRUN?" (after restart)":"");if(mpOpen())renderModels()}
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
  const a=document.createElement("span");a.textContent=c.label;const z=document.createElement("span");z.className="ps";z.textContent=c.on?"on":"off";p.replaceChildren(a,z);p.title=c.note||(c.backend=="unreachable"?c.error:"click to switch");
  p.onclick=async()=>{p.textContent=c.label+": …";const r=await J("/api/connector?name="+k+"&on="+(c.on?0:1),{method:"POST",headers:{"X-MGD":"1"}});
   msg(r.error?r.error:c.label+" "+(c.on?"off":"on")+(c.note?" ("+c.note+")":""));loadConn();loadModels()};box.appendChild(p)})}
async function loadAuth(){const d=await J("/api/auth");const b=document.getElementById("au");b.textContent="auth: "+d.effective+(d.mode=="auto"?" (auto)":"");
 b.title="mode "+d.mode+" | omni key "+(d.key_present?"present":"missing")+" | omnibrain "+(d.omnibrain_ok?"up":"down")+" | subscription login "+(d.subscription_login?"present":"none")+" | click to change; applies to "+d.applies;return d}
document.getElementById("au").onclick=async()=>{const d=await loadAuth();const nx={auto:"omni",omni:"subscription",subscription:"auto"}[d.mode];
 const r=await J("/api/auth?set="+nx,{method:"POST",headers:{"X-MGD":"1"}});msg(r.error?r.error:"auth mode "+r.mode+" -> "+r.effective+" ("+r.applies+")");loadAuth()};
loadAuth();setInterval(loadAuth,20000);
document.getElementById("mb").onclick=()=>mpOpen()?closeModels():openModels();
async function loadEpq(){const d=await J("/api/epq");const e=document.getElementById("epq");
 e.textContent="EPQ: "+(d.ok?(d.stimmung||"on"):"off");e.title=d.ok?d.charakter+"\\n\\n"+d.gefuehle+"\\n\\nstate: "+d.state_dir:(d.error||"unavailable")}
loadModels();loadConn();loadEpq();setInterval(loadConn,20000);setInterval(loadEpq,60000);
const BAR=[["/mode ",[["Default","default"],["Auto","auto"],["Accept Edits","acceptEdits"],["Plan","plan"],["Don't Ask","dontAsk"]]],
 ["/model ",[["Default","default"],["Opus 5.5","opus"],["Fable 5.2","fable"],["Sonnet 5.5","sonnet"],["Haiku 5.5","haiku"]]],
 ["/effort ",[["Low","low"],["Medium","medium"],["High","high"],["XHigh","xhigh"],["Max","max"]]],["/fast",null]];
const CR=String.fromCharCode(13),CU=String.fromCharCode(21);
(()=>{const st=document.createElement("style");st.textContent="#bm{position:fixed;z-index:50;background:#14141c;border:1px solid #8b1d2c;border-radius:6px;padding:4px;box-shadow:0 0 14px #8b1d2c88}#bm button{display:block;width:100%;text-align:left;background:none;border:0;color:#ddd;padding:5px 12px;cursor:pointer;font:13px sans-serif}#bm button:hover{background:#8b1d2c}";document.head.appendChild(st)})();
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
const RB=(l,f)=>{const b=RC("button","rb",l);b.onclick=f;return b};
async function rolesAct(path,label){msg(label+" …");const r=await J(path,{method:"POST",headers:{"X-MGD":"1"}});
 msg(r.ok?label+": "+(r.to?r.from+" -> "+r.to+" ("+r.probe.ms+" ms)":r.model?r.model+" "+r.ms+" ms":"ok"):label+": "+(r.error||"failed")+(r.tried?" ("+r.tried.join(", ")+")":""));loadRoles()}
async function loadRoles(){const box=document.getElementById("p-roles");if(!box.classList.contains("on"))return;
 let d;try{d=await J("/api/omni/roles")}catch(e){box.textContent="roles unavailable: "+e;return}
 const top=RC("div","rt");const p=d.pool||{};
 top.appendChild(RC("b",null,"Free API pool: "));top.appendChild(RC("span",null,p.ok?p.keys_ok+"/"+p.keys+" keys ok, "+p.models+" models known, "+p.probed+" probed"+(p.off?", PAUSED":"")+(p.scanning?", scanning":""):"omnipool unreachable "+(p.error||"")));
 top.appendChild(RB("Rescan pool",()=>rolesAct("/api/omni/rescan","rescan")));box.replaceChildren(top);
 (d.roles||[]).forEach(r=>{const c=RC("div","rc");c.appendChild(RC("h3",null,r.label+"  ["+r.klasse+"]"));c.appendChild(RC("div","rn",r.note));
  const cur=r.current;c.appendChild(RC("div","rm",cur?cur.provider+" / "+cur.model+"   p="+(cur.p!=null?(+cur.p).toFixed(2):"?")+"  ~"+(cur.lat!=null?(+cur.lat).toFixed(1):"?")+" s":"no model available right now"));
  const pr=r.probe;if(pr){c.appendChild(RC("div",pr.ok?"rok":"rbad",(pr.ok?"works: ":"FAILED: ")+pr.model+"  "+pr.ms+" ms  "+(pr.ok?"reply "+pr.reply:pr.error)+"  ("+new Date(pr.ts*1000).toLocaleTimeString()+")"))}
  else c.appendChild(RC("div","rn","not probed yet"));
  const row=RC("div","rrow");row.appendChild(RB("Respawn",()=>rolesAct("/api/omni/respawn?role="+r.id,"respawn "+r.id)));row.appendChild(RB("Probe now",()=>rolesAct("/api/omni/probe?role="+r.id,"probe "+r.id)));c.appendChild(row);
  if(r.alternatives.length)c.appendChild(RC("div","rn","next in line: "+r.alternatives.map(a=>a.model).join(", ")));
  if(r.banned.length)c.appendChild(RC("div","rn","resting: "+r.banned.map(b=>b.model+" ("+Math.round(b.left_s/60)+" min)").join(", ")));
  box.appendChild(c)})}
setInterval(loadRoles,15000);
const S={};let cur="mg";
function open(t){const old=S[t];if(old&&old.ws&&old.ws.readyState<2)return;
 let term=old&&old.term,fit=old&&old.fit;
 if(term&&term.modes.mouseTrackingMode!="none")term.reset();   // the old process died on its live welcome: drop its dead cards and its mouse mode
 if(!term){term=new Terminal({fontSize:14,cursorBlink:true,theme:{background:"#0b0b0d",foreground:"#ececf0",cursor:"#ef5359"}});fit=new FitAddon.FitAddon();term.loadAddon(fit);term.open(document.getElementById("p-"+t));
  term.onData(d=>{const w=S[t].ws;if(w&&w.readyState==1)w.send(d)});term.attachCustomWheelEventHandler(e=>{if(term.buffer.active.type!=="normal")return true;term.scrollLines((e.deltaY<0?-1:1)*(e.deltaMode===0?Math.max(1,Math.round(Math.abs(e.deltaY)/20)):3));return false});   // the chat lives in the scrollback (inline TUI): the wheel always scrolls it, even while the welcome cards have mouse reporting on; fullscreen (alt screen) keeps passing wheel events to the app
  if(t=="mg")barLinks(t,term);}
 const ws=new WebSocket((location.protocol=="https:"?"wss://":"ws://")+location.host+"/ws?term="+t);ws.binaryType="arraybuffer";
 const send=()=>{fit.fit();if(ws.readyState==1)ws.send(JSON.stringify({resize:[term.cols,term.rows]}))};
 // connection state lives in the GUI chrome: writing it into the terminal lands inside the TUI's frame and shifts its rows
 const disc=on=>{const p=document.getElementById("p-"+t);let b=p.querySelector(".disc");if(on&&!b){b=RC("div","disc","[disconnected] click to reconnect");b.onclick=()=>show(t);p.appendChild(b)}else if(!on&&b)b.remove()};
 ws.onopen=()=>{disc(false);send()};ws.onmessage=e=>term.write(new Uint8Array(e.data));ws.onclose=()=>{if(S[t]&&S[t].ws===ws)disc(true)};
 S[t]={term,fit,ws,send};if(t=="mg"){MRUN=MD?MD.current:null;if(MD)loadModels()}}
let STREAM_TIMER=null,STREAM_LAST=0,STREAM_PAUSED=false;
const p2=n=>String(n).padStart(2,"0");
const fmtTime=ts=>{const d=new Date(ts*1000);return d.getFullYear()+"-"+p2(d.getMonth()+1)+"-"+p2(d.getDate())+" "+p2(d.getHours())+":"+p2(d.getMinutes())+":"+p2(d.getSeconds())};
function streamLine(it){const r=it.kind==="reflection",w=RC("div","stream-line"+(r?"":" dim"));w.appendChild(RC("span","stream-time",fmtTime(it.ts)));w.appendChild(RC("span","stream-kind",r?(it.category||">"):it.kind));w.appendChild(RC("span","stream-text",it.text));return w}
async function loadStream(){const log=document.getElementById("stream-log");if(!log||STREAM_PAUSED)return;
try{const d=await J("/api/cdaemon/stream?kind=reflection&after="+STREAM_LAST+"&limit=200");const bottom=log.scrollHeight-log.scrollTop-log.clientHeight<40;
const e=log.querySelector(".stream-empty");if(e){if(d.items.length)e.remove();else if(d.error)e.textContent="no thoughts recorded yet ("+d.error+")"}
d.items.forEach(it=>log.appendChild(streamLine(it)));STREAM_LAST=d.last||STREAM_LAST;
while(log.childElementCount>1000)log.firstElementChild.remove();
if(bottom)log.scrollTop=log.scrollHeight}catch(e){}}
async function loadStreamHead(){try{const c=await J("/api/cdaemon");const s=document.getElementById("stream-stat");if(!s)return;
s.textContent="frames "+c.frames+"   focus "+c.focus+"   mood "+c.mood+"   llm calls "+c.llm_calls}catch(e){}}
function renderStream(){const box=document.getElementById("p-stream");box.innerHTML="";
const head=RC("div","stream-head");
const pb=RC("button","term-btn","Pause");pb.id="stream-pause";pb.onclick=()=>{STREAM_PAUSED=!STREAM_PAUSED;pb.textContent=STREAM_PAUSED?"Resume":"Pause"};head.appendChild(pb);
const st=RC("span","mode");st.id="stream-stat";head.appendChild(st);box.appendChild(head);
const log=RC("div","stream-log");log.id="stream-log";log.appendChild(RC("div","stream-empty","no thoughts yet: the daemon thinks one thought every three minutes"));box.appendChild(log);
STREAM_LAST=0;STREAM_PAUSED=false;const tick=()=>{loadStreamHead();loadStream()};stopStream();tick();STREAM_TIMER=setInterval(tick,3000)}
function stopStream(){if(STREAM_TIMER){clearInterval(STREAM_TIMER);STREAM_TIMER=null}}
function show(t){cur=t;stopStream();if(t=="stream"){document.querySelectorAll(".tab").forEach(x=>x.classList.toggle("on",x.dataset.t==t));document.querySelectorAll(".pane").forEach(x=>x.classList.toggle("on",x.id=="p-"+t));renderStream();return}if(t=="roles"){document.querySelectorAll(".tab").forEach(x=>x.classList.toggle("on",x.dataset.t==t));document.querySelectorAll(".pane").forEach(x=>x.classList.toggle("on",x.id=="p-"+t));loadRoles();return}
 if(t=="omni"){const f=document.getElementById("omf");if(!f.getAttribute("src"))f.setAttribute("src","/omni/");
 document.querySelectorAll(".tab").forEach(x=>x.classList.toggle("on",x.dataset.t==t));document.querySelectorAll(".pane").forEach(x=>x.classList.toggle("on",x.id=="p-"+t));return}
 document.querySelectorAll(".tab").forEach(x=>x.classList.toggle("on",x.dataset.t==t));
 document.querySelectorAll(".pane").forEach(x=>x.classList.toggle("on",x.id=="p-"+t));open(t);setTimeout(()=>S[t].send(),50);}
document.querySelectorAll(".tab").forEach(x=>x.onclick=()=>show(x.dataset.t));
document.getElementById("re").onclick=()=>{if(cur=="omni"){document.getElementById("omf").contentWindow.location.reload();return}const s=S[cur];if(s&&s.ws)s.ws.close();setTimeout(()=>open(cur),100)};
async function loadHealth(){const e=document.getElementById("hl");try{const d=await J("/health");e.textContent=d.vm+" · "+d.harness+" · omnibrain "+(d.omnibrain?"up":"down")}catch(x){e.textContent="vm unreachable"}}
loadHealth();setInterval(loadHealth,20000);
document.getElementById("sb").onclick=()=>{document.body.classList.toggle(innerWidth<=900?"so":"ns");setTimeout(()=>S[cur]&&S[cur].send&&S[cur].send(),50)};
window.addEventListener("resize",()=>S[cur]&&S[cur].send&&S[cur].send());show("mg");

</script></body></html>"""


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


OMNI_ABS = re.compile(r"""(["'`(])/(api/|texte\.json|manual\.json|icon\.png|ui[A-Za-z_]*\.(?:js|css))""")


def omni_proxy(h, method):
    """/omni/<path> -> the API-OMNI-BRAIN UI on BASE, same origin so the iframe works through the single forwarded GUI port. GET and POST only; POST needs the UI's own
    X-Omnipool: 1 header (a cross-site form cannot set it). Text bodies get their absolute URLs moved under /omni/."""
    u = urlparse(h.path)
    path = u.path[len("/omni"):] or "/"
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
        data = OMNI_ABS.sub(lambda m: m.group(1) + "/omni/" + m.group(2), data.decode("utf-8", "replace")).encode()
    h.reply(code, data, ct)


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

    def do_GET(self):
        try:
            u = urlparse(self.path)
            if u.path == "/":
                self.reply(200, PAGE, "text/html; charset=utf-8")
            elif u.path == "/health":
                self.reply(200, {"vm": "entityos", "harness": "machine-god 0.1.2", "omnibrain": OMNI["ok"]})
            elif u.path == "/api/selftest":
                self.reply(200, selftest())
            elif u.path == "/api/config":
                self.reply(200, config())
            elif u.path == "/api/immune":
                self.reply(200, immune_status())
            elif u.path == "/api/models":
                self.reply(200, models_view())
            elif u.path == "/api/connectors":
                self.reply(200, connectors_view())
            elif u.path == "/api/auth":
                self.reply(200, auth_view())
            elif u.path == "/api/brain":
                self.reply(200, brain_status())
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
            elif u.path == "/api/gwt/immune":
                self.reply(*gwt_immune_view(u.path))
            elif u.path == "/api/gwt/okulus":
                self.reply(200, dict(gwt_okulus().status(), gate_on=os.path.exists(os.path.join(HOME, ".machine-god", "okulus", "VORSTUFE_GATE_AN"))))
            elif u.path == "/api/gwt/collectors":
                self.reply(200, dict(_collected))
            elif u.path == "/api/cdaemon/eea":
                self.reply(200, gwt_eea().metrics())
            elif u.path == "/api/cdaemon/stream":
                self.reply(200, cdaemon_stream(parse_qs(u.query)))
            elif u.path == "/api/cdaemon":
                self.reply(200, gwt_cdaemon().status())
            elif u.path == "/api/omni/roles":
                self.reply(200, gwt_roles().view())
            elif u.path == "/api/gwt/vorstufe":
                self.reply(200, {"lessons": len(gwt_vorstufe().lessons), "off": os.path.exists(os.path.join(HOME, ".machine-god", "gwt-vorstufe", "AUS")), "llm": bool(gwt_vorstufe().llm)})
            elif u.path == "/api/status-check":
                self.reply(200, status_check())
            elif u.path in STATIC:
                rel, ctype = STATIC[u.path]
                try:
                    self.reply(200, open(os.path.join(OPT, rel), "rb").read(), ctype)
                except OSError:
                    self.reply(404, {"error": "missing asset"})
            elif u.path == "/omni" or u.path.startswith("/omni/"):
                omni_proxy(self, "GET")
            elif u.path == "/ws":
                self.websocket(parse_qs(u.query).get("term", [""])[0])
            else:
                self.reply(404, {"error": "not found"})
        except (BrokenPipeError, ConnectionResetError, EOFError):
            pass

    def do_POST(self):
        """/api/immune/drill?unit=<unit>: ask the immune daemon (root) to stop one registered unit once, to prove it brings it back."""
        u = urlparse(self.path)
        if u.path.startswith("/omni/"):
            return omni_proxy(self, "POST")
        if self.headers.get("X-MGD") != "1":
            return self.reply(404, {"error": "not found"})
        q = parse_qs(u.query)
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
        if u.path == "/api/cdaemon/eea/step":
            return self.reply(200, {"decision": gwt_eea().step(), "metrics": gwt_eea().metrics()})
        if u.path == "/api/cdaemon/tick":
            return self.reply(200, {"fired": gwt_cdaemon().tick_all(), "status": gwt_cdaemon().status()})
        if u.path == "/api/gwt/okulus/tick":
            return self.reply(200, {"result": gwt_okulus().tick()})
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

    def websocket(self, term):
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
        proc = subprocess.Popen(TERMS[term], stdin=slave, stdout=slave, stderr=slave, cwd=os.path.join(HOME, "workspace"), env=child_env(),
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
    ThreadingHTTPServer.daemon_threads = True
    OMNI["ok"] = omnibrain_probe()  # prime once so the first /health is right; /health itself must stay instant
    threading.Thread(target=omni_refresh, daemon=True).start()
    if os.environ.get("MGD_GWT_IMMUNE", "1") != "0":
        threading.Thread(target=gwt_immune_loop, daemon=True).start()
    if os.environ.get("MGD_OKULUS", "1") != "0":
        threading.Thread(target=gwt_okulus_loop, daemon=True).start()
    if os.environ.get("MGD_CDAEMON", "1") != "0":
        threading.Thread(target=gwt_cdaemon_loop, daemon=True).start()
    if os.environ.get("MGD_COLLECTORS", "1") != "0":
        threading.Thread(target=gwt_collectors_loop, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
