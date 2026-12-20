#!/usr/bin/env python3
"""Acceptance checks for the ported host hooks (docs/umzug/hooks.md): the 22 hooks of NOT_PORTED.md run in the VM layout (/opt/mgd/hooks, HOME=/home/mg, guest DB,
models only via the omnipool). Every hook gets a dummy payload in a THROW-AWAY HOME with a throw-away DB; the host env (UDB_DB_PATH, MERKE_DB, ...) is pointed at
bait files that must never appear. No network except a local mock of the omnipool, no key, no sudo.
pytest: `pytest test_mgd_hooks.py`; standalone: `python3 test_mgd_hooks.py` prints {check: [PASS|FAIL, detail]} JSON (exit 0 only if all PASS)."""
import atexit, http.server, json, os, py_compile, re, shutil, sqlite3, subprocess, sys, tempfile, threading, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
HOOKS = os.path.join(HERE, "hooks")
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE))) if os.path.isdir(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(HERE))), "sync")) else None
STAGE_TITAN = os.path.join(os.environ.get("MGD_HOME") or os.path.expanduser("~/mgd"), "stage", "home-mg", ".claude", "star", "titan_claude")
TMP = tempfile.mkdtemp(prefix="mgd-hooks-test-")
atexit.register(shutil.rmtree, TMP, True)
HOME = os.path.join(TMP, "home")
DB = os.path.join(HOME, ".local", "share", "agentzero", "unified.db")
BAIT = os.path.join(TMP, "BAIT-host.db")
TRANSCRIPT = os.path.join(TMP, "t.jsonl")
MOCK_SEEN = []

SCHEMA = """CREATE TABLE star_konfig(schluessel TEXT PRIMARY KEY, wert TEXT, typ TEXT, quelle TEXT, geaendert REAL);
CREATE TABLE entityos_arbeitspaket(paket_id TEXT PRIMARY KEY, auftrag TEXT, womit TEXT, stand TEXT, geaendert REAL);
CREATE TABLE zero_raum(session_id TEXT, mensch TEXT, spitzname TEXT, zustand TEXT, was TEXT, seit REAL);
CREATE TABLE entityos_wirte(wirt TEXT PRIMARY KEY, gehoert_zu TEXT, erste_sichtung REAL, zuletzt_gesehen REAL, generation INTEGER, gesund INTEGER, boot_id TEXT, module TEXT, quelle TEXT);"""


def setup():
    os.makedirs(os.path.dirname(DB))
    os.makedirs(os.path.join(HOME, ".claude", "projects", "p"))
    c = sqlite3.connect(DB)
    c.executescript(SCHEMA)
    c.execute("INSERT INTO entityos_arbeitspaket VALUES('p1','Probe-Paket hooks','x','laeuft',strftime('%s','now'))")
    c.commit()
    c.close()
    with open(TRANSCRIPT, "w") as f:
        f.write(json.dumps({"type": "user", "message": {"role": "user", "content": "baue den hook bitte"}}) + "\n")
        f.write(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "ok erledigt"}, {"type": "tool_use", "name": "Write", "input": {"file_path": "/home/mg/x.py", "content": "a"}}]}}) + "\n")
    with open(os.path.join(HOME, ".claude", "projects", "p", "s1.jsonl"), "w") as f:
        f.write(open(TRANSCRIPT).read())


def env(extra=None):
    e = {k: v for k, v in os.environ.items() if k not in ("MGD_HOOKS_KEEP_ENV", "OMNIPOOL_URL", "TC_SOURCES", "ORCH_UNATTENDED", "FREEZWANG", "RAUM_SICHT")}
    e.update(HOME=HOME, MGD_HOOKS_DIR=HOOKS, MGD_UNIFIED_DB=DB, XDG_RUNTIME_DIR="", MGD_SOUND="off",
             UDB_DB_PATH=BAIT, MERKE_DB=BAIT, RAUM_SICHT_DB=BAIT, FREEZWANG_DB=BAIT, FRANK3_DATA=os.path.join(TMP, "BAIT-dir"),
             BRAIN_DB=BAIT + ".brain", ORCH_HOME=os.path.join(TMP, "BAIT-orch"))
    e.update(extra or {})
    return e


def run(args, payload=None, extra=None, timeout=40):
    p = subprocess.run([sys.executable] + args, input=(payload if isinstance(payload, str) else json.dumps(payload or {})), capture_output=True, text=True,
                       timeout=timeout, env=env(extra), cwd=TMP)
    return p.returncode, p.stdout, p.stderr


def H(*parts):
    return os.path.join(HOOKS, *parts)


def pl(ev, **kw):
    d = {"hook_event_name": ev, "session_id": "sess-test-1", "transcript_path": TRANSCRIPT, "cwd": TMP, "prompt": "schreib mir bitte einen langen text"}
    d.update(kw)
    return d


def jout(out):
    return json.loads(out) if out.strip() else {}


def q(sql, *a):
    c = sqlite3.connect(DB)
    try:
        return c.execute(sql, a).fetchall()
    finally:
        c.close()


class Mock:
    def __init__(self, fail=False):
        outer = self

        class Hd(http.server.BaseHTTPRequestHandler):
            def _send(self, code, obj):
                b = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                MOCK_SEEN.append(("GET", self.path, self.headers.get("Authorization"), self.headers.get("Host")))
                if self.path == "/v1/models":
                    return self._send(200, {"data": [{"id": "omnipool-auto"}, {"id": "omnipool-reason"}, {"id": "other"}]})
                self._send(200, {"ok": True})

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                MOCK_SEEN.append(("POST", self.path, self.headers.get("Authorization"), self.headers.get("Host"), body))
                if fail:
                    return self._send(500, {"error": "x"})
                self._send(200, {"choices": [{"message": {"content": "MOCK-ANTWORT"}}]})

            def log_message(self, *a):
                pass
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hd)
        self.url = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()


# ---------------------------------------------------------------- checks
def t_compile_all():
    bad = []
    for dp, _d, fns in os.walk(HOOKS):
        for fn in fns:
            if fn.endswith(".py"):
                try:
                    py_compile.compile(os.path.join(dp, fn), cfile=os.path.join(TMP, "x.pyc"), doraise=True)
                except py_compile.PyCompileError as e:
                    bad.append(fn + ": " + str(e)[:80])
    n = sum(1 for dp, _d, fns in os.walk(HOOKS) for fn in fns if fn.endswith(".py"))
    return (not bad and n >= 25), "%d files, bad=%s" % (n, bad)


def t_no_host_paths():
    hits = []
    for base in (HOOKS, os.path.join(HERE, "mgd_omni.py"), os.path.join(HERE, "mgd_pool_router.py")):
        files = [os.path.join(dp, fn) for dp, _d, fns in os.walk(base) for fn in fns] if os.path.isdir(base) else [base]
        for f in files:
            if f.endswith((".pyc", ".json")) and "sources" not in f and "hooks_settings" not in f:
                continue
            txt = open(f, encoding="utf-8", errors="replace").read()
            for line in txt.splitlines():
                if re.search(r"/home/andreas|/var/lib/entityos|/home/immortal", line) and not line.startswith("# MGD port of"):
                    hits.append("%s: %s" % (os.path.basename(f), line.strip()[:70]))
    return not hits, "hits=%s" % hits[:4]


LOCAL_RE = re.compile(r"(?i)(llama[-_. ]?cpp|llama-server|llama_cpp|ollama|gguf|vllm|faster[-_]whisper|whisper|vosk|sentence[-_]transformers|SentenceTransformer|"
                      r"AutoModelFor\w+|from_pretrained|127\.0\.0\.1:(?:8199|8210|8000|8081|8990|11434)|0\.8B)")


def t_no_local_model():
    hits = []
    for base in (HOOKS, os.path.join(HERE, "mgd_omni.py"), os.path.join(HERE, "mgd_pool_router.py")):
        files = [os.path.join(dp, fn) for dp, _d, fns in os.walk(base) for fn in fns] if os.path.isdir(base) else [base]
        for f in files:
            if f.endswith(".pyc"):
                continue
            for m in LOCAL_RE.finditer(open(f, encoding="utf-8", errors="replace").read()):
                hits.append("%s: %s" % (os.path.basename(f), m.group(0)))
    return not hits, "hits=%s" % hits[:5]


def t_hookenv_forces_vm_db():
    rc, out, err = run(["-c", "import sys,os;sys.path.insert(0,%r);import mgd_hookenv as m;print(os.environ['UDB_DB_PATH']==m.DB==os.environ['MERKE_DB'],os.environ['FRANK3_DATA']==os.path.dirname(m.DB),os.environ['ORCH_HOME'])" % HOOKS])
    return rc == 0 and out.startswith("True True " + os.path.join(HOME, ".claude", "orchestrator")), out.strip()[:120] or err[:120]


def t_omni_client():
    m = Mock()
    kf = os.path.join(TMP, "omni.key")
    open(kf, "w").write("sk-TESTKEY-not-real-0123456789\n")
    try:
        e = {"OMNIPOOL_URL": m.url, "MGD_OMNI_KEY_FILE": kf}
        rc, out, err = run([os.path.join(HERE, "mgd_omni.py"), "ask", "hallo", "welt"], extra=e)
        post = [s for s in MOCK_SEEN if s[0] == "POST"][-1]
        rc2, out2, _ = run([os.path.join(HERE, "mgd_omni.py"), "models"], extra=e)
        ok = (rc == 0 and out.strip() == "MOCK-ANTWORT" and post[1] == "/v1/chat/completions" and post[2] == "Bearer sk-TESTKEY-not-real-0123456789"
              and post[3] == "127.0.0.1:8799" and post[4]["messages"][-1]["content"] == "hallo welt" and "sk-TESTKEY" not in out + err
              and "omnipool-auto" in out2 and "other" in out2)
        return ok, "answer=%r host-header=%s key-in-output=%s" % (out.strip(), post[3], "sk-TESTKEY" in out + err)
    finally:
        m.close()


def t_omni_fail_open():
    rc, out, err = run([os.path.join(HERE, "mgd_omni.py"), "ask", "x"], extra={"OMNIPOOL_URL": "http://127.0.0.1:9"})
    return rc == 1 and out.strip() == "", "rc=%s out=%r" % (rc, out)


def t_pool_router_gate_and_pool():
    code = ("import sys;sys.path.insert(0,%r);import mgd_pool_router as R;"
            "print(R.gate_entscheidung('Bash',{'command':'python3 x/mail-genuinos.py lesen 3'},'s')[0],"
            "R.gate_entscheidung('Bash',{'command':'POOL_OVERRIDE=grund python3 mail-genuinos.py lesen'},'s')[0],"
            "R.gate_entscheidung('Bash',{'command':'ls'},'s')[0],R.gate_entscheidung('mcp__claude_ai_Gmail__get_thread',{},'s')[0],"
            "R.gate_entscheidung('Bash',{'command':'python3 mgd_pool_router.py text mail-genuinos.py lesen'},'s')[0])" % HERE)
    rc, out, err = run(["-c", code])
    m = Mock()
    try:
        rc2, out2, err2 = run([os.path.join(HERE, "mgd_pool_router.py"), "text", "-k", "entwurf", "schreib", "mir", "was"], extra={"OMNIPOOL_URL": m.url})
    finally:
        m.close()
    rows = q("select klasse,ausfuehrer,status,engine from pool_routing order by id")
    ok = out.strip() == "sperren erlauben erlauben sperren erlauben" and out2.strip() == "MOCK-ANTWORT" and ("entwurf", "pool", "ok", "omnipool") in rows
    return ok, "gate=%r pool=%r rows=%s" % (out.strip(), out2.strip(), rows[-3:])


def t_pool_gate_hook():
    bash = lambda c: {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": c}, "session_id": "g1"}
    rc, deny, _ = run([H("pool_gate.py")], bash("python3 ~/bin/mail-genuinos.py lesen 5"))
    rc2, allow, _ = run([H("pool_gate.py")], bash("ls -la"))
    rc3, bad, _ = run([H("pool_gate.py")], "not json at all")
    d = jout(deny)
    ok = (rc == rc2 == rc3 == 0 and d["hookSpecificOutput"]["permissionDecision"] == "deny" and "Omnipool" in d["hookSpecificOutput"]["permissionDecisionReason"]
          and allow.strip() == "" and bad.strip() == "")
    return ok, "deny=%s allow=%r garbage=%r" % (d.get("hookSpecificOutput", {}).get("permissionDecision"), allow, bad)


def t_stop_sound():
    other = os.path.join(TMP, "mail.jsonl")
    open(other, "w").write(json.dumps({"type": "user", "message": {"content": "check mail-monitor-buchung bitte"}}) + "\n")
    a = run([H("stop_sound.py"), "--test", os.path.join(TMP, "in_normal.json")], extra={})[1] if False else None
    json.dump({"transcript_path": TRANSCRIPT}, open(os.path.join(TMP, "in_normal.json"), "w"))
    json.dump({"transcript_path": other}, open(os.path.join(TMP, "in_mail.json"), "w"))
    n = run([H("stop_sound.py"), "--test", os.path.join(TMP, "in_normal.json")])[1].strip()
    mm = run([H("stop_sound.py"), "--test", os.path.join(TMP, "in_mail.json")])[1].strip()
    rc, out, err = run([H("stop_sound.py")], pl("Stop"), extra={"MGD_SOUND": ""})
    log = os.path.join(HOME, ".mgd", "hooks", "stop-sound.log")
    return (n == "sound" and mm == "silent" and rc == 0 and (os.path.exists(log) or os.path.exists("/dev/snd"))), "normal=%s mail=%s rc=%s marker=%s" % (n, mm, rc, os.path.exists(log))


def t_free_tokens_anhang():
    rc, out, _ = run([H("free_tokens_anhang.py")], pl("UserPromptSubmit"))
    d = jout(out)
    on = "Free-Tokens" in d["hookSpecificOutput"]["additionalContext"] and d["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    off = os.path.join(HOME, ".cache", "free_anhang_OFF")
    os.makedirs(os.path.dirname(off), exist_ok=True)
    open(off, "w").close()
    rc2, out2, _ = run([H("free_tokens_anhang.py")], pl("UserPromptSubmit"))
    os.remove(off)
    return rc == rc2 == 0 and on and out2.strip() == "", "on=%s off-switch-silent=%s" % (on, out2.strip() == "")


def t_brain_hooks():
    rc, out, err = run([H("andreas_claude", "bin", "hooks.py"), "start"], pl("SessionStart"))
    rc2, out2, err2 = run([H("andreas_claude", "bin", "hooks.py"), "stop"], pl("Stop"))
    c = sqlite3.connect(os.path.join(HOME, ".mgd", "andreas-brain.db"))
    ev = c.execute("select summary, detail from events order by happened_at").fetchall()
    c.close()
    ok = rc == rc2 == 0 and "ANDREAS-BRAIN" in out and ("baue den hook bitte", "files: /home/mg/x.py") in ev and not os.path.exists(BAIT + ".brain")
    return ok, "events=%s" % ev


def t_letzte_chats():
    rc, out, _ = run([H("andreas_claude", "bin", "letzte-chats.py")])
    return rc == 0 and "## letzte chats" in out and "baue den hook bitte" in out, out.strip()[:100]


def t_udb_bridge():
    r = {ev: run([H("udb", "udb_hook.py")], pl(ev)) for ev in ("SessionStart", "PostToolUse", "Stop", "SessionEnd")}
    s = jout(r["SessionStart"][1])
    st = jout(r["Stop"][1])
    ok = (all(v[0] == 0 for v in r.values()) and s["systemMessage"].startswith("Hy Andreas") and "UnifiedDB" in s["hookSpecificOutput"]["additionalContext"]
          and "/home/mg/.local/share/agentzero/unified.db" in s["hookSpecificOutput"]["additionalContext"] and "ZEROv0.00001" in st["systemMessage"]
          and os.path.exists(os.path.join(HOME, ".claude", "udb", "hook.log")) and not os.path.exists(BAIT))
    return ok, "start-msg=%r stop=%r" % (s.get("systemMessage", "")[:40], st.get("systemMessage", "")[:20])


def t_freezwang():
    big = "x\n" * 300
    sid = "fz-1"
    rc, ups, _ = run([H("freezwang", "fz.py"), "hook"], pl("UserPromptSubmit", session_id=sid))
    ctx = jout(ups)["hookSpecificOutput"]["additionalContext"]
    rc2, deny, _ = run([H("freezwang", "fz.py"), "hook"], pl("PreToolUse", session_id=sid, tool_name="Write", tool_input={"content": big}))
    run([H("freezwang", "fz.py"), "hook"], pl("PreToolUse", session_id=sid, tool_name="Bash", tool_input={"command": "python3 /opt/mgd/mgd_omni.py ask hallo"}))
    rc3, allow, _ = run([H("freezwang", "fz.py"), "hook"], pl("PreToolUse", session_id=sid, tool_name="Write", tool_input={"content": big}))
    run([H("freezwang", "fz.py"), "hook"], pl("Stop", session_id=sid))
    rows = q("select urteil, free from freezwang_zug")
    ok = ("FREE-ZWANG" in ctx and "mgd_omni.py ask" in ctx and "frank_mund" not in ctx and "chatgpt" not in ctx.lower()
          and jout(deny)["hookSpecificOutput"]["permissionDecision"] == "deny" and allow.strip() == "" and rows == [("free", 1)] and not os.path.exists(BAIT))
    return ok, "rows=%s deny-reason-mentions-omnipool=%s" % (rows, "mgd_omni.py" in deny)


def t_orchestrator():
    O = H("orchestrator", "hooks")
    prompt = "[LEDGER name=probe autorun=nein bericht=/home/mg/b.md]\ntu was"
    run([os.path.join(O, "agent_start.py")], pl("PostToolUse", tool_name="Agent", tool_use_id="tu1", tool_input={"prompt": prompt, "description": "probe", "subagent_type": "claude"},
                                                     tool_response={"agentId": "abc12345", "output_file": "/tmp/x.out", "status": "Async agent launched"}))
    st1 = run([H("orchestrator", "agenten.py"), "status"])[1]
    rc, re_out, _ = run([os.path.join(O, "reentry.py")], pl("SessionStart", source="startup", model="x"))
    run([os.path.join(O, "subagent_stop.py")], {"agent_id": "abc12345", "agent_type": "claude", "last_assistant_message": "fertig", "session_id": "sess-test-1"})
    st2 = run([H("orchestrator", "agenten.py"), "status"])[1]
    run([os.path.join(O, "agent_start.py")], pl("PostToolUse", tool_name="Agent", tool_use_id="tu2", tool_input={"prompt": prompt, "description": "zwei", "subagent_type": "claude"},
                                                     tool_response={"agentId": "zzz99999", "status": "Async agent launched"}))
    run([os.path.join(O, "session_end.py")], {"session_id": "sess-test-1", "reason": "other"})
    rc4, sf, _ = run([os.path.join(O, "stop_failure.py"), "--dry-run"], {"hook_event_name": "StopFailure"})
    led = os.path.join(HOME, ".claude", "orchestrator", "ledger.db")
    c = sqlite3.connect(led)
    rows = dict(c.execute("select id,status from agent").fetchall())
    c.close()
    ok = ("1 laeuft" in st1 and "WIEDEREINSTIEG" in re_out and "orchestrator/agenten.py wiederanlauf" in re_out and "1 fertig" in st2
          and rows.get("abc12345") == "fertig" and rows.get("zzz99999") == "unterbrochen" and rc4 == 0 and not os.path.exists(os.path.join(TMP, "BAIT-orch")))
    return ok, "ledger=%s" % rows


def t_stop_failure_no_timer_without_systemd():
    O = H("orchestrator", "hooks")
    run([os.path.join(O, "agent_start.py")], pl("PostToolUse", tool_name="Agent", tool_use_id="tu3", tool_input={"prompt": "[LEDGER name=auto autorun=ja bericht=/home/mg/c.md]\nx", "description": "auto"},
                                                     tool_response={"agentId": "auto0001", "status": "Async agent launched"}))
    rc, out, _ = run([os.path.join(O, "stop_failure.py")], {"hook_event_name": "StopFailure"})
    log = open(os.path.join(HOME, ".claude", "orchestrator", "hook.log")).read()
    return rc == 0 and "kein systemd --user in der VM" in log, log.strip().splitlines()[-1][:140]


def t_merke_spur():
    sid = "merkesid1234"
    rc, out, _ = run([H("von_gabriel", "hooks", "merke_spur.py"), "hook"], pl("PostToolUse", session_id=sid, tool_name="Write", tool_input={"file_path": "/home/mg/a/x.py", "content": "zz"}, tool_response={}))
    rc2, out2, _ = run([H("von_gabriel", "hooks", "merke_spur.py"), "hook"], pl("Stop", session_id=sid))
    rows = q("select kind, art, ziel from aktion_merke")
    ok = rc == rc2 == 0 and ("auto", "Write", "a/x.py") in rows and not out2.strip().startswith('{"decision"') and not os.path.exists(BAIT)
    return ok, "rows=%s stop-out=%r" % (rows, out2.strip()[:60])


def t_raum_sicht():
    sid = "raumsid1234"
    rc, _o, _e = run([H("von_gabriel", "hooks", "raum_sicht_hook.py")], pl("PostToolUse", session_id=sid, tool_name="Bash", tool_input={"command": "ls"}))
    rc2, _o2, _e2 = run([H("von_gabriel", "hooks", "raum_sicht_hook.py")], pl("UserPromptSubmit", session_id=sid, prompt="hallo welt"))
    n = q("select count(*) from raum_aktivitaet")[0][0]
    return rc == rc2 == 0 and n >= 1 and not os.path.exists(BAIT), "raum_aktivitaet rows=%s" % n


def t_frank3_reentry():
    rc, out, _ = run(["-I", H("frank3", "reentry.py"), "start"], pl("SessionStart"))
    d = jout(out)
    rc2, out2, _ = run(["-I", H("frank3", "reentry.py"), "prompt"], pl("UserPromptSubmit"))
    ok = (rc == 0 and "F3 REENTRY" in d["systemMessage"] and "Probe-Paket hooks" in d["systemMessage"] and d["hookSpecificOutput"]["hookEventName"] == "SessionStart"
          and out2.strip() == "" and not os.path.exists(os.path.join(TMP, "BAIT-dir")))
    return ok, "msg=%r second-prompt-silent=%s" % (d.get("systemMessage", "")[:50], out2.strip() == "")


def t_titan_mx():
    rc0, out0, err0 = run(["-I", H("titan", "titan_mx.py")], pl("UserPromptSubmit"), extra={"MGD_TITAN_DIR": os.path.join(TMP, "nonexistent")})
    failopen = rc0 == 0 and jout(out0) == {}
    if not os.path.isfile(os.path.join(STAGE_TITAN, "hook.py")):
        return failopen, "fail-open ok; compiled run skipped (no staged titan_claude at %s)" % STAGE_TITAN
    tc = os.path.join(TMP, "titan_claude")
    subprocess.run(["cp", "-r", STAGE_TITAN, tc], check=True)
    rc, out, err = run(["-I", H("titan", "titan_mx.py")], pl("UserPromptSubmit", prompt="hallo, schreib mir einen text"), extra={"MGD_TITAN_DIR": tc})
    rc2, out2, err2 = run(["-I", H("titan", "titan_mx.py")], pl("SessionStart", source="startup"), extra={"MGD_TITAN_DIR": tc})
    d, d2 = jout(out), jout(out2)
    native_ok = "model|organ|c1b|sidecar" in open(H("titan", "native.py")).read() and "ollama" not in open(H("titan", "native.py")).read()
    ok = (failopen and rc == 0 and isinstance(d, dict) and rc2 == 0 and isinstance(d2, dict) and native_ok
          and str(d2.get("systemMessage", "")).startswith("Hy Andreas") and "UnifiedDB" in (d2.get("hookSpecificOutput", {}).get("additionalContext") or ""))
    return ok, "ups-keys=%s sessionstart-via-titan: greeting=%s udb-capsule=%s native-ported=%s" % (list(d)[:2], str(d2.get("systemMessage", ""))[:10], "UnifiedDB" in out2, native_ok)


def t_settings_overlay():
    ov = json.load(open(os.path.join(HOOKS, "hooks_settings.json")))
    cmds = [h["command"] for gs in ov["hooks"].values() for g in gs for h in g["hooks"]]
    missing = []
    for c in cmds:
        for tok in re.findall(r"/opt/mgd/hooks/[\w./-]+", c):
            if not os.path.exists(tok.replace("/opt/mgd/hooks", HOOKS)):
                missing.append(tok)
    stray = [c for c in cmds if re.search(r"/home/andreas|/var/lib/entityos", c)]
    res = ["overlay hooks=%d missing=%s stray=%s" % (len(cmds), missing, stray)]
    ok = len(cmds) >= 22 and not missing and not stray
    if REPO and os.path.exists(os.path.join(REPO, "sync", "mgd_hooks_settings.py")):
        sys.path.insert(0, os.path.join(REPO, "sync"))
        import mgd_hooks_settings as S
        base = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "python3 /opt/mgd/mgd_gwt_hook.py stop"}]}]}}
        m1, n1 = S.merge(base, ov)
        m2, n2 = S.merge(m1, ov)
        ok = ok and n1 >= 20 and n2 == 0 and "mgd_gwt_hook.py stop" in json.dumps(m2)
        res.append("merge added=%d second=%d" % (n1, n2))
    return ok, "; ".join(res)


def t_no_bait_touched():
    left = [p for p in os.listdir(TMP) if p.startswith("BAIT")]
    return not left, "bait leftovers=%s" % left


CHECKS = [t_compile_all, t_no_host_paths, t_no_local_model, t_hookenv_forces_vm_db, t_omni_client, t_omni_fail_open, t_pool_router_gate_and_pool, t_pool_gate_hook, t_stop_sound,
          t_free_tokens_anhang, t_brain_hooks, t_letzte_chats, t_udb_bridge, t_freezwang, t_orchestrator, t_stop_failure_no_timer_without_systemd, t_merke_spur, t_raum_sicht,
          t_frank3_reentry, t_titan_mx, t_settings_overlay, t_no_bait_touched]


def run_all():
    setup()
    res = {}
    for f in CHECKS:
        try:
            ok, detail = f()
            res[f.__name__[2:]] = ["PASS" if ok else "FAIL", detail]
        except Exception as e:
            res[f.__name__[2:]] = ["FAIL", "%s: %s %s" % (type(e).__name__, e, traceback.format_exc().splitlines()[-3:])]
    return res


def test_all():
    res = run_all()
    bad = {k: v for k, v in res.items() if v[0] != "PASS"}
    assert not bad, bad


if __name__ == "__main__":
    r = run_all()
    print(json.dumps(r, indent=1, ensure_ascii=False))
    sys.exit(0 if all(v[0] == "PASS" for v in r.values()) else 1)
