#!/usr/bin/env python3
"""Host-side command bridge for Machine God (runs on the host, stdlib only).

Gives the sealed guest VM a shell on the HOST as this user, but only while the owner's
Telegram bridge has an active lease. Guest side: the guest reaches 10.0.2.100:<port> (QEMU guestfwd via mgd-omni-conn).
Gates, all checked per request:
  1. $MGD_HOME/hostzugang/AN exists (owner's switch; delete it = off at once)
  2. $MGD_HOME/hostzugang/lease.json holds sha256(token) and an expiry in the future;
     mgd_telegram.py writes it when the paired owner sends a message and removes it when the answer is out
  3. header X-MGD-Token matches that lease
Every command is logged (mode 600) to $MGD_HOME/telegram/host.log. No root, no sudo: sudo needs a password nobody types here.
"""
import hashlib
import hmac
import json
import os
import signal
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

MAX_BODY = 262144
MAX_TIMEOUT = 900
DEFAULT_TIMEOUT = 120
CAP = 30000                # characters kept from the start and from the end of each output stream
MAX_RUNNING = 4

HOME = Path(os.getenv("MGD_HOME", "~/mgd")).expanduser()
DIR = HOME / "hostzugang"
LOG = HOME / "telegram" / "host.log"
_running = threading.BoundedSemaphore(MAX_RUNNING)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def allowed(token, now=None, directory=None):
    """(ok, reason). The reason is only for the owner's log and the guest's error text."""
    directory = Path(directory or DIR)
    if not (directory / "AN").exists():
        return False, "host access is off (no hostzugang/AN)"
    try:
        lease = json.loads((directory / "lease.json").read_text(encoding="utf-8"))
        expires, wanted = float(lease["expires"]), str(lease["token_sha256"])
    except (OSError, ValueError, KeyError, TypeError):
        return False, "no active Telegram owner turn"
    if (now if now is not None else time.time()) >= expires:
        return False, "the Telegram owner turn has ended"
    if not token or not hmac.compare_digest(token_hash(token), wanted):
        return False, "wrong token"
    return True, ""


def clip(text):
    if len(text) <= 2 * CAP:
        return text
    return text[:CAP] + f"\n...[{len(text) - 2 * CAP} characters cut]...\n" + text[-CAP:]


def run(cmd, timeout):
    started = time.monotonic()
    env = dict(os.environ, HOME=str(Path.home()), TERM="dumb")
    proc = subprocess.Popen(["bash", "-lc", cmd], cwd=Path.home(), env=env, text=True, errors="replace",
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    try:
        out, err = proc.communicate(timeout=timeout)
        rc = proc.returncode
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        out, err = proc.communicate()
        rc = 124
        err = (err or "") + f"\n[killed after {timeout} s]"
    return {"rc": rc, "out": clip(out or ""), "err": clip(err or ""), "secs": round(time.monotonic() - started, 1)}


def audit(cmd, result):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(LOG, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "rc": result.get("rc"), "secs": result.get("secs"),
                                "cmd": cmd[:500]}, ensure_ascii=False) + "\n")
    except OSError:
        pass


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(MAX_TIMEOUT + 30)
        super().setup()

    def log_message(self, *args):   # request lines carry commands; the audit log has them
        pass

    def reply(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            return self.reply(200, {"ok": True})
        self.reply(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/run" or self.headers.get("X-MGD") != "1":
            return self.reply(404, {"error": "not found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BODY:
                raise ValueError
            body = json.loads(self.rfile.read(length))
            cmd = body["cmd"]
            timeout = min(max(int(body.get("timeout", DEFAULT_TIMEOUT)), 1), MAX_TIMEOUT)
            if not isinstance(cmd, str) or not cmd.strip():
                raise ValueError
        except (ValueError, KeyError, TypeError):
            return self.reply(400, {"error": 'body must be JSON {"cmd": "...", "timeout": seconds}'})
        ok, why = allowed(self.headers.get("X-MGD-Token", ""))
        if not ok:
            audit(cmd, {"rc": "denied: " + why, "secs": 0})
            return self.reply(403, {"error": why})
        if not _running.acquire(blocking=False):
            return self.reply(429, {"error": "too many commands running"})
        try:
            result = run(cmd, timeout)
        finally:
            _running.release()
        audit(cmd, result)
        self.reply(200, result)


def main():
    port = int(os.getenv("MGD_HOST_PORT", "8868"))
    DIR.mkdir(parents=True, exist_ok=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
