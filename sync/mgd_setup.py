#!/usr/bin/env python3
"""Setup bridge for the Desk pages "Telegram" and "WhatsApp" (host side, loopback only, stdlib).
Each page shows live state, one-click steps and a chat bubble in which Machine God itself helps with the setup.
Secrets: a bot token typed into the Telegram page goes straight to the vault file (mode 600), is checked with getMe and is never logged or returned.

  python3 sync/mgd_setup.py serve [PORT]     default 8879, 127.0.0.1 only
"""
import json, os, re, subprocess, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mgd_chrome_setup
CH = mgd_chrome_setup.Setup()
GUEST = HERE.parent / "guest/opt/mgd"
HOME = Path(os.environ.get("MGD_HOME", "~/mgd")).expanduser()
TOKEN_FILE = Path(os.environ.get("MGD_TG_TOKEN_FILE", "~/.config/frank_vault/telegram.env")).expanduser()
OTHER_BOT = Path("~/.claude/channels/telegram/.env").expanduser()      # a second poller on the same bot breaks both
PORT = int(os.environ.get("MGD_SETUP_PORT", "8879"))
ORIGINS = {f"http://{h}:{p}" for h in ("127.0.0.1", "localhost") for p in (os.environ.get("MGD_GUI_PORT", "8861"), os.environ.get("MGD_DESK_PORT", "8874"), "8874", "8875")}
TOKEN_RE = re.compile(r"\d+:[A-Za-z0-9_-]{30,}")
KNOW = {
    "tg": ("Telegram bridge setup. Steps: 1) in Telegram open @BotFather, send /newbot, pick a name and a username ending in 'bot'; "
           "2) copy the token BotFather answers with (looks like 123456:ABC...) into the token field on this page, never into this chat; "
           "3) open your new bot in Telegram, press Start and send '/pair CODE' with the code shown on this page, in a private chat; "
           "4) write anything: Machine God answers there. /cancel stops a running task. The bot must be a NEW one: a bot that another program already polls cannot be used twice. "
           "Only the paired chat is answered, everyone else is ignored."),
    "wa": ("WhatsApp link setup. Machine God uses its own Chrome with WhatsApp Web. Steps: 1) press 'Link WhatsApp'; 2) a QR code appears on this page; "
           "3) on the phone open WhatsApp > Settings > Linked devices > Link a device and scan it; 4) wait until the step turns green; "
           "5) optional: 'Send test line' writes one line into your own self-chat. The QR code is private: it links your account, show it to nobody. "
           "If the QR expires press the button again."),
    "chrome": ("Machine God Chrome setup. Three steps: 1) 'Create icon' puts Machine God Chrome on the desktop and into the application menu; "
               "2) 'Make default browser' lets links from other programs open in it (asks once, can be switched back in the system settings); "
               "3) the cookie list shows every browser profile on this machine (counts and domains only, no values): untick what you do not want, press import and confirm once. "
               "The cookies are copied only into Machine God's Chrome, the other browsers stay unchanged. Cookies are login sessions: import only what you are happy to give Machine God."),
}
TITLE = {"tg": "Telegram", "wa": "WhatsApp", "chrome": "the Machine God Chrome browser"}


def run(*cmd, timeout=20):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def rj(p):
    try:
        return json.loads(Path(p).read_text())
    except (OSError, ValueError):
        return None


def tg_state():
    tok = False
    try:
        tok = any(l.strip().removeprefix("export ").startswith("TELEGRAM_BOT_TOKEN=") and l.partition("=")[2].strip().strip("'\"") for l in TOKEN_FILE.read_text().splitlines())
    except OSError:
        pass
    d = HOME / "telegram"
    paired = (d / "owner.json").exists()
    code = ""
    if tok and not paired:
        try:
            code = (d / "pair_code").read_text().strip()
        except OSError:
            pass
    return {"token": tok, "bot": (rj(d / "bot.json") or {}).get("username", ""), "unit": run("systemctl", "--user", "is-active", "mgd-telegram.service").stdout.strip(),
            "paired": paired, "code": code, "off": (HOME / "telegram.off").exists()}


def tg_token(token):
    token = (token or "").strip()
    if not TOKEN_RE.fullmatch(token):
        return {"error": "That does not look like a bot token (123456:ABC...)."}
    try:
        if OTHER_BOT.exists() and token in OTHER_BOT.read_text():
            return {"error": "That is the token of another program's bot. Two pollers on one bot break both: create a NEW bot with @BotFather /newbot."}
    except OSError:
        pass
    try:
        with urlopen(f"https://api.telegram.org/bot{token}/getMe", timeout=20) as r:
            me = json.load(r)
    except Exception as e:                                  # never put the URL (= token) into a message
        return {"error": "Telegram did not accept the token (%s)." % type(e).__name__}
    if not me.get("ok"):
        return {"error": "Telegram rejected the token."}
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    old = os.umask(0o077)
    try:
        TOKEN_FILE.write_text("TELEGRAM_BOT_TOKEN=%s\n" % token)
    finally:
        os.umask(old)
    TOKEN_FILE.chmod(0o600)
    (HOME / "telegram").mkdir(parents=True, exist_ok=True)
    (HOME / "telegram/bot.json").write_text(json.dumps({"username": me["result"].get("username", "")}))
    run("systemctl", "--user", "restart", "mgd-telegram.service")
    time.sleep(3)
    return {"ok": True, "bot": me["result"].get("username", ""), "state": tg_state()}


class WA:
    proc = None

    @classmethod
    def state(cls):
        d = HOME / "walink"
        res = rj(d / "result.json") or {}
        running = cls.proc is not None and cls.proc.poll() is None
        qr = (d / "qr.png").exists() and running
        return {"running": running, "qr": qr, "linked": bool(res.get("ok")) and not running, "msg": res.get("msg", "")}

    @classmethod
    def start(cls):
        if cls.state()["running"]:
            return {"ok": True, "note": "already running"}
        d = HOME / "walink"
        d.mkdir(mode=0o700, parents=True, exist_ok=True)
        (d / "result.json").unlink(missing_ok=True)
        cls.proc = subprocess.Popen([sys.executable, "-I", str(GUEST / "mgd_walink.py")], cwd=GUEST, env={**os.environ, "PYTHONPATH": str(GUEST)},
                                    stdout=subprocess.DEVNULL, stderr=(d / "setup.log").open("ab"), start_new_session=True)
        return {"ok": True}

    @classmethod
    def test_line(cls):
        r = run(sys.executable, "-I", str(GUEST / "mgd_walink.py"), "--confirm", timeout=120)
        return {"ok": r.returncode == 0, "out": (r.stdout or r.stderr)[-200:]}


def chat(kind, text, job=None):
    sys.path.insert(0, str(GUEST))
    from mgd_wachat import chat_call
    conv = "setup-" + kind
    if job:
        r = chat_call(conv, job=job)
        return {"done": True, "answer": r} if isinstance(r, str) else {"done": False}
    state = tg_state() if kind == "tg" else WA.state() if kind == "wa" else CH.status()
    state = {k: v for k, v in state.items() if k != "code"}          # the pair code is shown on the page, not repeated to the model
    prompt = ("You are Machine God and you help your owner set up %s inside the Desk page they are looking at. Answer in the owner's language, short and concrete, "
              "one next step at a time. Never ask for or repeat secrets (tokens, QR codes, codes).\nHow the setup works: %s\nLive state: %s\nOwner: %s" % (
                  TITLE[kind], KNOW[kind], json.dumps(state), str(text)[:1500]))
    j = chat_call(conv, prompt, request_id="5e70%028d" % int(time.time() * 1000))
    return {"job": j.get("job")} if j.get("job") else {"error": j.get("error", "Machine God did not accept the question")}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ct="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        org = self.headers.get("Origin", "")
        if org in ORIGINS:
            self.send_header("Access-Control-Allow-Origin", org)
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-MGD")
            self.send_header("Vary", "Origin")
        self.send_header("Content-Type", ct)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _ok(self):
        org = self.headers.get("Origin", "")
        return self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost") and (org in ORIGINS or not org) and (self.headers.get("X-MGD") == "1" or self.path.split("?")[0].endswith("qr.png"))

    def do_OPTIONS(self):
        self._send(204, b"")

    def do_GET(self):
        p, _, q = self.path.partition("?")
        if not self._ok():
            return self._send(403, {"error": "forbidden"})
        if p == "/setup/tg/state":
            return self._send(200, tg_state())
        if p == "/setup/wa/state":
            return self._send(200, WA.state())
        if p == "/setup/wa/qr.png":
            f = HOME / "walink/qr.png"
            return self._send(200, f.read_bytes(), "image/png") if WA.state()["qr"] and f.exists() else self._send(404, {"error": "no qr"})
        if p == "/setup/shot":  # Desk Ctrl+Z: one screen frame from the Retina feed as PNG
            import mgd_shot
            code, body = mgd_shot.shot()
            return self._send(code, body, "image/png" if code == 200 else "application/json")
        if p == "/setup/chrome/state":
            return self._send(200, CH.status())
        if p == "/setup/chrome/browsers":
            return self._send(200, CH.browsers())
        m = re.fullmatch(r"/setup/(tg|wa|chrome)/chat", p)
        if m:
            return self._send(200, chat(m.group(1), "", job=dict(x.partition("=")[::2] for x in q.split("&")).get("job")))
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._ok() or not self.headers.get("Origin"):
            return self._send(403, {"error": "forbidden"})
        try:
            b = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 16384)) or b"{}")
        except ValueError:
            return self._send(400, {"error": "bad json"})
        p = self.path
        if p == "/setup/tg/token":
            return self._send(200, tg_token(b.get("token")))
        if p == "/setup/tg/off":
            f = HOME / "telegram.off"
            f.touch() if b.get("on") else f.unlink(missing_ok=True)
            return self._send(200, tg_state())
        if p == "/setup/wa/start":
            return self._send(200, WA.start())
        if p == "/setup/wa/test":
            return self._send(200, WA.test_line())
        if p == "/setup/chrome/import":
            return self._send(200, CH.do_import(b.get("nonce"), b.get("selection")))
        if p == "/setup/chrome/default":
            return self._send(200, CH.make_default())
        if p == "/setup/chrome/launcher":
            return self._send(200, {"files": mgd_chrome_setup.install_launcher()})
        if p == "/setup/chrome/open":
            return self._send(*open_mg_chrome(b.get("url")))
        if p == "/setup/chrome/done":
            return self._send(200, CH.save(first_run_done=True, **{k: bool(b[k]) for k in ("asked_default", "asked_import") if k in b}))
        m = re.fullmatch(r"/setup/(tg|wa|chrome)/chat", p)
        if m:
            return self._send(200, chat(m.group(1), b.get("text")))
        self._send(404, {"error": "not found"})


def open_mg_chrome(url=None, runner=subprocess.Popen):
    """Machine God's own Chrome as its own app window on the desktop (bin/mgd-chrome), not a view inside the VM GUI. Only http(s) URLs."""
    u = (url or "").strip()
    if u and not re.fullmatch(r"https?://\S+", u):
        return 400, {"error": "only http(s) urls"}
    try:
        runner([str(HERE.parent / "bin" / "mgd-chrome")] + ([u] if u else []), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as e:
        return 500, {"error": "cannot start: %s" % e}
    return 200, {"ok": True}


def serve(port=PORT):
    print("mgd_setup on 127.0.0.1:%d" % port, flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()


if __name__ == "__main__":
    if sys.argv[1:2] == ["serve"]:
        serve(int(sys.argv[2]) if len(sys.argv) > 2 else PORT)
    else:
        print(__doc__)
