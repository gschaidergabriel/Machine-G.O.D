"""Host HTTP bridge for Machine God mail."""

import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import NamedTemporaryFile

import mgd_mail

try:
    from mgd_mailui import handle_ui
except ModuleNotFoundError as error:
    if error.name != "mgd_mailui":
        raise
    handle_ui = None


MAX_BODY = 65536


def load_object(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    return data


def save_state(path, state):
    snapshot = {name: dict(account) for name, account in state.items()}
    for account in snapshot.values():
        if "senders" in account:
            account["senders"] = sorted(account["senders"])
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temp:
        pending = Path(temp.name)
        try:
            json.dump(snapshot, temp)
            temp.close()
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)


class MailHandler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(10)
        super().setup()

    def log_message(self, format, *args):
        # Request lines can contain sensitive data.
        pass

    def reply(self, code, result):
        data = json.dumps(result).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            self.reply(200, {"ok": True})
        else:
            self.reply(404, {"error": "Unknown endpoint"})

    def do_POST(self):
        if self.path not in {"/call", "/ui"}:
            return self.reply(404, {"error": "Unknown endpoint"})
        if self.path == "/call" and self.headers.get_all("X-MGD") != ["1"]:
            return self.reply(403, {"error": "X-MGD: 1 required"})
        try:
            length = int(self.headers.get("Content-Length", ""))
            if length < 0:
                raise ValueError
            if length > MAX_BODY:
                return self.reply(413, {"error": "Request body exceeds 65536 bytes"})
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                raise ValueError
        except (ValueError, OSError, RecursionError):
            return self.reply(400, {"error": "Invalid JSON request"})

        try:
            if self.path == "/call":
                code, result = self.call_mail(payload)
            elif handle_ui is None:
                code, result = 501, {"error": "Mail UI unavailable"}
            else:
                method, path = payload.get("method"), payload.get("path")
                if not isinstance(method, str) or not isinstance(path, str):
                    return self.reply(400, {"error": "Expected method and path strings"})
                code, result = handle_ui(method, path, payload.get("body"))
        except Exception:
            code, result = 500, {"error": "Mail service operation failed"}
        self.reply(code, result)

    def call_mail(self, payload):
        tool, args = payload.get("tool"), payload.get("args", {})
        if not isinstance(tool, str) or not isinstance(args, dict):
            return 400, {"error": "Expected a tool string and an args object"}

        home = Path.home()
        mail_dir = home / "mgd" / "mail"
        mail_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        cfg = load_object(mail_dir / "accounts.json")
        state_path = mail_dir / "state.json"
        state = load_object(state_path)
        for account in state.values():
            if "senders" in account:
                account["senders"] = set(account["senders"])
        try:
            return mgd_mail.handle(
                tool, args, cfg=cfg, vault=home / ".config" / "frank_vault",
                state=state, audit_path=mail_dir / "audit.jsonl",
            )
        finally:
            save_state(state_path, state)


def main():
    port = int(os.environ.get("MGD_MAIL_PORT", "8866"))
    # Serialize calls so sender updates and send limits share the same state.
    with HTTPServer(("127.0.0.1", port), MailHandler) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
