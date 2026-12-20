#!/usr/bin/env python3
"""mgd_chat: a small chat-job channel into Machine God (guest side, stdlib only).
The harness (machine-god-core) is a native TUI without a print mode, so a message is run the way the Console runs it: the TUI starts in a pty with the message as its
initial PROMPT (new conversation) or with --resume=<session> (later messages), and the answer is read from the harness's OWN session transcript (JSONL, same format as
the Console's sessions): assistant text and tool calls become events, an assistant message with stop_reason end_turn ends the run, then the TUI is stopped.
One conversation = one harness session, so he remembers what was said. One run at a time per conversation: a message sent while he is busy is queued behind it in
order, never dropped. A run that never answers (a dialog nobody can click, a hung tool) ends at the timeout and reports the tail of the TUI screen so the cause is visible.
Nothing here opens a port; mgd-gui.py exposes it as /api/chat/*."""
import fcntl, json, os, pty, re, signal, struct, subprocess, termios, threading, time, uuid

MAX_TEXT = 8000
MAX_EVENTS = 4000
MAX_JOBS = 60
ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[()][A-Za-z0-9]|[\x00-\x08\x0b-\x1f]")


TERM_REPLIES = [(b"\x1b[6n", b"\x1b[1;1R"),            # cursor position (the TUI exits when this is not answered: "failed to read chat terminal cursor")
                (b"\x1b[c", b"\x1b[?62;22c"), (b"\x1b[0c", b"\x1b[?62;22c"),   # primary device attributes
                (b"\x1b[>0q", b"\x1bP>|mgd-chat 1\x1b\\"),   # terminal name/version
                (b"\x1b[?u", b"\x1b[?0u")]               # kitty keyboard protocol: not supported
# machine-god 0.1.3 gives its agent bridge (bun) a fixed ~10 s to initialize and then exits with code 22. On a loaded host the VM's bridge start takes longer
# (cold page cache, starved vCPUs), so the message never reached the agent: read the bridge's files into the page cache and start again, at most boot_tries times.
BRIDGE_FAIL = "Agent bridge did not initialize"
BRIDGE_FILES = ("/opt/machine-god/machine-god-bridge-bun", "/opt/machine-god/agent-sdk/dist", "/opt/machine-god/node_modules/@anthropic-ai/claude-agent-sdk/sdk.mjs")


def warm(paths=BRIDGE_FILES):
    """read files (and every file under a directory) once so the next start finds them in the page cache -> (bytes read, seconds). Never raises."""
    t0, n = time.time(), 0
    for top in paths:
        for root, _, names in (os.walk(top) if os.path.isdir(top) else [(os.path.dirname(top), None, [os.path.basename(top)])]):
            for name in names:
                try:
                    with open(os.path.join(root, name), "rb") as f:
                        while True:
                            b = f.read(1 << 20)
                            if not b:
                                break
                            n += len(b)
                except OSError:
                    pass
    return n, round(time.time() - t0, 2)


def merge_settings(argv):
    """machine-god-core takes --settings only once ("cannot be used multiple times", exit 2): the console command may already carry one (quota status line) and the chat adds its own permissions, so fold every --settings (inline JSON or a file) into the first one"""
    out, objs, at = [], [], None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--settings" and i + 1 < len(argv) or a.startswith("--settings="):
            v = argv[i + 1] if a == "--settings" else a[len("--settings="):]
            i += 2 if a == "--settings" else 1
            try:
                o = json.loads(v if v.lstrip().startswith("{") else open(os.path.expanduser(v)).read())
            except (OSError, ValueError):
                o = None
            if not isinstance(o, dict):   # unreadable: keep it as it was, the core reports it
                out += ["--settings", v]
                continue
            if at is None:
                at = len(out)
                out += ["--settings", ""]
            objs.append(o)
            continue
        out.append(a)
        i += 1
    if objs:
        def deep(a, b):
            r = dict(a)
            for k, v in b.items():
                r[k] = deep(r[k], v) if isinstance(r.get(k), dict) and isinstance(v, dict) else (r[k] + [x for x in v if x not in r[k]] if isinstance(r.get(k), list) and isinstance(v, list) else v)
            return r
        m = {}
        for o in objs:
            m = deep(m, o)
        out[at + 1] = json.dumps(m)
    return out


MAX_SAME, MAX_TOOLS = int(os.environ.get("MGD_CHAT_MAX_SAME", "5")), int(os.environ.get("MGD_CHAT_MAX_TOOLS", "80"))
DO_RE = re.compile(r"\b(run|execute|create|write|install|commit|git init|mkdir|delete|rename|fix|test)\b|\bausf[uü]hr|\berstell|\bschreib", re.I)


def loop_hit(tools, same=MAX_SAME, total=MAX_TOOLS):
    """tool-call texts of this run so far -> reason to stop, or None. A free model that keeps repeating one call (or never finishes) burns the whole timeout; stop it and say so."""
    if len(tools) >= total:
        return "stopped after %d tool calls without a finished answer (loop guard)" % len(tools)
    if len(tools) >= same and len(set(tools[-same:])) == 1:
        return "stopped: the same tool call was repeated %d times in a row (loop guard): %s" % (same, tools[-1][:120])
    return None


def unmeasured(prompt, n_tools, answer):
    """an answer to a do-something request that ran no tool at all is text, not a result: mark it, never let it pass as measured"""
    if n_tools == 0 and answer and DO_RE.search(prompt or ""):
        return answer + "\n\n[guard: no tool was run this turn, so nothing above was executed or measured]"
    return answer


def _short(v, n=400):
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + "..."


def user_text(o):
    """the plain text of a transcript 'user' line ('' for anything else)"""
    if not isinstance(o, dict) or o.get("type") != "user":
        return ""
    c = (o.get("message") or {}).get("content")
    if isinstance(c, str):
        return c
    return "\n".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text") if isinstance(c, list) else ""


def parse_line(line):
    """One transcript line -> (events, end). events: [{kind: text|tool, text}], end: True for an assistant message that ends the turn. Never raises."""
    try:
        o = json.loads(line)
    except ValueError:
        return [], False
    if not isinstance(o, dict) or o.get("type") != "assistant":
        return [], False
    m = o.get("message") or {}
    out = []
    for b in (m.get("content") if isinstance(m.get("content"), list) else [{"type": "text", "text": m.get("content")}] if isinstance(m.get("content"), str) else []):
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text" and b.get("text"):
            out.append({"kind": "text", "text": b["text"]})
        elif b.get("type") == "tool_use":
            out.append({"kind": "tool", "text": "%s %s" % (b.get("name", "tool"), _short(b.get("input", {}), 200))})
    return out, m.get("stop_reason") == "end_turn"


class Chat:
    def __init__(self, argv, cwd, env=None, log_path=None, perms=None, tdir=None, timeout=900, quiet=1.5, boot_tries=3, warm_paths=BRIDGE_FILES, fallback=None):
        self.fallback = fallback      # callable(text) -> reply or None: the local OMEGA mouth when offline (see mgd_mouth)
        self.argv, self.cwd, self.env, self.log_path = (argv if callable(argv) else list(argv)), cwd, env, log_path
        self.perms, self.tdir, self.timeout, self.quiet = list(perms or []), tdir, timeout, quiet
        self.boot_tries, self.warm_paths = max(1, boot_tries), warm_paths
        self.lock = threading.Lock()
        self.jobs = {}                # job id -> {id, conv, text, state, events, t0, t1, proc}
        self.order = []
        self.conv = {}                # conv id -> {"sid": harness session id or None, "queue": [job ids], "running": job id or None}

    # ---- public -----------------------------------------------------------------------------------------------------------------
    def send(self, text, conv="main", *, request_id=None):
        text = (text or "").strip()
        if not text:
            return {"error": "empty message"}
        if len(text) > MAX_TEXT:
            return {"error": "message too long (max %d)" % MAX_TEXT}
        conv = str(conv or "main")[:40]
        if request_id is not None and (not isinstance(request_id, str) or
                                       not re.fullmatch(r"[0-9a-f]{32}", request_id)):
            return {"error": "invalid request id"}
        with self.lock:
            existing = self.jobs.get(request_id)
            if existing:
                if existing["conv"] != conv or existing["text"] != text:
                    return {"error": "request id already used"}
                return {"job": request_id, "conv": conv, "queued": existing["state"] == "queued"}
            c = self.conv.setdefault(conv, {"sid": None, "queue": [], "running": None})
            jid = request_id or uuid.uuid4().hex[:12]
            self.jobs[jid] = {"id": jid, "conv": conv, "text": text, "state": "queued", "events": [], "t0": time.time(), "t1": None, "proc": None}
            self.order.append(jid)
            while len(self.order) > MAX_JOBS:
                old = self.order[0]
                if self.jobs[old]["state"] in ("queued", "running"):
                    break
                self.order.pop(0)
                self.jobs.pop(old, None)
            c["queue"].append(jid)
            queued = c["running"] is not None
        self._pump(conv)
        return {"job": jid, "conv": conv, "queued": queued}

    def poll(self, jid, after=0):
        with self.lock:
            j = self.jobs.get(jid)
            if not j:
                return {"error": "unknown job"}
            ev = j["events"][after:after + 200]
            return {"job": jid, "conv": j["conv"], "state": j["state"], "events": ev, "next": after + len(ev), "done": j["state"] in ("done", "failed", "cancelled")}

    def cancel(self, jid):
        with self.lock:
            j = self.jobs.get(jid)
            if not j:
                return {"error": "unknown job"}
            if j["state"] == "queued":
                j["state"] = "cancelled"
                j["t1"] = time.time()
                self.conv[j["conv"]]["queue"].remove(jid)
                return {"job": jid, "state": "cancelled"}
            if j["state"] == "running":
                j["state"] = "cancelled"          # _run sees this on its next 0.25 s tick and stops the TUI
            return {"job": jid, "state": j["state"]}

    def history(self, conv="main", limit=20):
        with self.lock:
            ids = [i for i in self.order if self.jobs[i]["conv"] == conv][-limit:]
            return {"conv": conv, "jobs": [{"id": i, "text": self.jobs[i]["text"], "state": self.jobs[i]["state"],
                                            "answer": next((e["text"] for e in reversed(self.jobs[i]["events"]) if e["kind"] in ("result", "text")), "")} for i in ids]}

    def status(self):
        with self.lock:
            return {"jobs": len(self.jobs), "running": [c["running"] for c in self.conv.values() if c["running"]], "queued": sum(len(c["queue"]) for c in self.conv.values())}

    # ---- internals --------------------------------------------------------------------------------------------------------------
    def _add(self, j, evs):
        with self.lock:
            for e in evs:
                if len(j["events"]) < MAX_EVENTS:
                    j["events"].append(e)
        if self.log_path and evs:
            try:
                with open(self.log_path, "a") as f:
                    for e in evs:
                        f.write(json.dumps({"t": int(time.time()), "job": j["id"], "conv": j["conv"], **e}, ensure_ascii=False) + "\n")
            except OSError:
                pass

    def _pump(self, conv):
        with self.lock:
            c = self.conv[conv]
            if c["running"] or not c["queue"]:
                return
            jid = c["queue"].pop(0)
            c["running"] = jid
            self.jobs[jid]["state"] = "running"
            sid = c["sid"]
        threading.Thread(target=self._run_safe, args=(conv, jid, sid), daemon=True).start()

    def _run_safe(self, conv, jid, sid):
        """a run that dies of a bug must still end its job and free the conversation, never leave it 'running' for ever"""
        try:
            if self.fallback and self._mouth(conv, jid):
                return
            self._run(conv, jid, sid)
        except Exception as e:
            j = self.jobs[jid]
            self._add(j, [{"kind": "result", "text": "internal error: %s: %s" % (type(e).__name__, e), "error": True}])
            with self.lock:
                j["state"], j["t1"], j["proc"] = "failed", time.time(), None
                self.conv[conv]["running"] = None
            self._pump(conv)

    def _mouth(self, conv, jid):
        """answer through the local mouth when there is no internet (or the owner forced it); True = the job is finished here"""
        j = self.jobs[jid]
        try:
            r = self.fallback(j["text"])
        except Exception:
            r = None
        if not r:
            return False
        self._add(j, [{"kind": "result", "text": r}])
        with self.lock:
            j["state"], j["t1"], j["proc"] = "done", time.time(), None
            self.conv[conv]["running"] = None
        self._pump(conv)
        return True

    def _sizes(self):
        out = {}
        try:
            for n in os.listdir(self.tdir):
                if n.endswith(".jsonl"):
                    out[n] = os.path.getsize(os.path.join(self.tdir, n))
        except OSError:
            pass
        return out

    def _find(self, before, text):
        """the transcript this run writes to: a file that is new or grew since the start and holds our prompt as a user line -> (path, byte offset of the new part)"""
        want = text.strip()[:80]
        for n, size in self._sizes().items():
            start = before.get(n, 0)
            if size <= start:
                continue
            try:
                with open(os.path.join(self.tdir, n), "rb") as f:
                    f.seek(start)
                    new = f.read().decode("utf-8", "replace")
            except OSError:
                continue
            for line in new.splitlines():
                try:
                    if want and want in user_text(json.loads(line)):
                        return os.path.join(self.tdir, n), start
                except ValueError:
                    pass
        return None, 0

    def _note(self, j, **kv):
        """a line in the chat log only (not a chat event, the GUI would show it as an answer)"""
        if self.log_path:
            try:
                with open(self.log_path, "a") as f:
                    f.write(json.dumps(dict(t=int(time.time()), job=j["id"], conv=j["conv"], **kv)) + "\n")
            except OSError:
                pass

    def _run(self, conv, jid, sid):
        j = self.jobs[jid]
        for k in range(1, self.boot_tries + 1):
            n, secs = warm(self.warm_paths)
            t0 = time.time()
            why, last, tail, code = self._attempt(conv, j, sid)
            screen = ANSI.sub("", b"".join(tail).decode("utf-8", "replace"))
            if last or not why or BRIDGE_FAIL not in screen or k == self.boot_tries or j["state"] == "cancelled":
                break
            # the bridge never initialized, so the message was not delivered: starting again cannot duplicate it
            self._note(j, kind="bridge_retry", attempt=k, code=code, run_s=round(time.time() - t0, 1), warm_bytes=n, warm_s=secs)
        with self.lock:
            cancelled = j["state"] == "cancelled"
        if not cancelled:
            if last and not why:
                self._add(j, [{"kind": "result", "text": last}])
            else:
                screen = re.sub(r"\n\s*\n+", "\n", screen).strip()[-500:]
                self._add(j, [{"kind": "result", "text": (why or "the run ended without an answer") + ("\nscreen: " + screen if screen else ""), "error": True}])
        with self.lock:
            j["state"] = "cancelled" if cancelled else ("done" if last and not why else "failed")
            j["t1"] = time.time()
            j["proc"] = None
            self.conv[conv]["running"] = None
        self._pump(conv)

    def _attempt(self, conv, j, sid):
        """one harness start -> (why it failed or None, last answer text, raw screen tail, exit code)"""
        text = j["text"]
        base = self.argv() if callable(self.argv) else self.argv
        argv = merge_settings(list(base) + self.perms + (["--resume=" + sid] if sid else [])) + ["--", text]
        why, master, p, tail, last = None, None, None, [], ""
        try:
            before = self._sizes()
            master, slave = pty.openpty()
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 120, 0, 0))
            p = subprocess.Popen(argv, cwd=self.cwd, env=self.env() if callable(self.env) else self.env, stdin=slave, stdout=slave, stderr=slave, close_fds=True,
                                 preexec_fn=lambda: (os.setsid(), fcntl.ioctl(0, termios.TIOCSCTTY, 0)))
            os.close(slave)
            with self.lock:
                j["proc"] = p

            def drain():          # the TUI paints continuously (an unread pty would block it) and asks its terminal questions: we are that terminal
                try:
                    while True:
                        d = os.read(master, 65536)
                        if not d:
                            return
                        tail.append(d)
                        del tail[:-20]
                        for q, a in TERM_REPLIES:
                            for _ in range(d.count(q)):
                                os.write(master, a)
                except OSError:
                    return

            threading.Thread(target=drain, daemon=True).start()
            path, off, active, ended, last, t0, exited = None, 0, False, None, "", time.time(), None
            tools = []
            while True:
                if j["state"] == "cancelled":
                    break
                if time.time() - t0 > self.timeout:
                    why = "timed out after %d s without a finished answer" % self.timeout
                    break
                if path is None and self.tdir:
                    path, off = self._find(before, text)
                if path:
                    try:
                        with open(path, "rb") as f:
                            f.seek(off)
                            data = f.read()
                    except OSError:
                        data = b""
                    cut = data.rfind(b"\n") + 1
                    off += cut
                    for line in data[:cut].decode("utf-8", "replace").splitlines():
                        try:
                            o = json.loads(line)
                        except ValueError:
                            continue
                        if not active:
                            active = text.strip()[:80] in user_text(o)       # events start at OUR prompt, never at older history in a resumed file
                            continue
                        evs, end = parse_line(line)
                        if evs:
                            self._add(j, evs)
                            last = next((e["text"] for e in reversed(evs) if e["kind"] == "text"), last)
                            tools += [e["text"] for e in evs if e["kind"] == "tool"]
                            ended = None
                        if end:
                            ended = time.time()
                    if path and sid != os.path.basename(path)[:-6]:
                        sid = os.path.basename(path)[:-6]
                        with self.lock:
                            self.conv[conv]["sid"] = sid
                if ended and time.time() - ended > self.quiet:
                    last = unmeasured(text, len(tools), last)
                    break
                why = loop_hit(tools)
                if why:
                    break
                if p.poll() is not None:
                    exited = exited or time.time()
                    if time.time() - exited > 1.0:
                        why = "the harness exited (code %s) before the answer was complete" % p.returncode if not last else None
                        break
                time.sleep(0.25)
        except OSError as e:
            why = "could not start the harness: %s" % e
        finally:
            if p is not None and p.poll() is None:
                try:
                    os.killpg(p.pid, signal.SIGTERM)
                    p.wait(timeout=3)
                except (OSError, subprocess.TimeoutExpired):
                    try:
                        os.killpg(p.pid, signal.SIGKILL)
                    except OSError:
                        pass
            if master is not None:
                try:
                    os.close(master)
                except OSError:
                    pass
        return why, last, tail, (p.returncode if p is not None else None)
