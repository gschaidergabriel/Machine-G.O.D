#!/usr/bin/env python3
"""Host-side Telegram <-> Machine God chat bridge.

Long-polls the Telegram Bot API and forwards the paired owner's messages to
Machine God's /api/chat/* (conversation "tg-conv"); answers go back to the same chat.
Pairing: on first start a one-time code is written to $MGD_HOME/telegram/pair_code
(mode 600); send "/pair <code>" to the bot in a private chat. Everyone else is ignored.
Kill switch: $MGD_HOME/telegram.off. Token: env TELEGRAM_BOT_TOKEN or the
TELEGRAM_BOT_TOKEN= line in $MGD_TG_TOKEN_FILE (default ~/.config/frank_vault/telegram.env).
"""
import hashlib
import json
import os
import secrets
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from mgd_sicht import Sicht, route
from mgd_wachat import cancel_job, chat_call

try:
    from mgd_see import redact
except ImportError:
    def redact(text):
        return text

CONV = "tg-conv"
LIMIT = 4096
PROMPT = """The owner writes to you, Machine God, over Telegram. Execute the request below
with tools if needed. Answer in the owner's language; keep the final answer short
(at most a few lines: what you did, what you verified, what failed). If a needed tool
is missing, say so instead of pretending. Never reveal secrets.

"""

# Added to the prompt only while the owner's host-access switch ($MGD_HOME/hostzugang/AN) exists.
HOST_PROMPT = """You have FULL ACCESS to the host machine (andreas-MACO) for this request, as the user "andreas":
any shell command, any file, any service. You are inside a sealed VM, so reach the host like this:
  curl -s -m 960 -H 'X-MGD: 1' -H 'X-MGD-Token: {token}' -d '{{"cmd": "<bash command>", "timeout": 120}}' http://10.0.2.100:8868/run
The reply is JSON {{"rc", "out", "err", "secs"}}. Put the command in a JSON string (use a file with
--data-binary @file for anything with awkward quoting). The token works only during this request.
No root (sudo needs a password): say so if a task needs it. Every command is logged for the owner.
Before an irreversible step (deleting real data, spending money, sending something to other people) say what it is
and wait for the owner's "yes" in the next message. Never put the token in your answer.

"""
LEASE_GRACE = 120


def log(*parts):
    print("[mgd-telegram]", *parts, file=sys.stderr, flush=True)


def split_text(text, limit=LIMIT):
    chunks = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit) + 1 or limit
        chunks.append(text[:cut])
        text = text[cut:]
    if text or not chunks:
        chunks.append(text)
    return chunks


def load_token(path):
    if os.getenv("TELEGRAM_BOT_TOKEN"):
        return os.environ["TELEGRAM_BOT_TOKEN"].strip()
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in lines:
        key, sep, value = line.strip().partition("=")
        if sep and key.strip().removeprefix("export ").strip() == "TELEGRAM_BOT_TOKEN":
            return value.strip().strip("'\"") or None
    return None


def bot_api(token):
    def tg(method, params):
        request = Request(f"https://api.telegram.org/bot{token}/{method}",
                          data=json.dumps(params).encode(),
                          headers={"Content-Type": "application/json"})
        for attempt in range(3):         # connection resets happen (seen 2026-12-14); retry before giving up
            try:
                with urlopen(request, timeout=max(40, params.get("timeout", 0) + 10)) as response:
                    body = json.load(response)
            except HTTPError as error:       # message only: the URL carries the token
                with error:
                    body = json.load(error)
            except (URLError, OSError) as error:
                if attempt == 2:
                    raise RuntimeError(f"telegram {method}: {getattr(error, 'reason', error)}") from None
                time.sleep(1 + attempt)
                continue
            break
        if not body.get("ok"):
            raise RuntimeError(f"telegram {method}: {body.get('error_code')} {body.get('description')}")
        return body["result"]
    return tg


def bot_photo(token):
    """sendPhoto as multipart upload (the JSON API cannot read local files); errors never carry the token."""
    def photo(chat_id, path, caption):
        boundary = secrets.token_hex(12)
        parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                 for k, v in (("chat_id", chat_id), ("caption", caption[:900]))]
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="bild.jpg"\r\n'
                     f'Content-Type: image/jpeg\r\n\r\n'.encode() + Path(path).read_bytes() + f"\r\n--{boundary}--\r\n".encode())
        request = Request(f"https://api.telegram.org/bot{token}/sendPhoto", data=b"".join(parts),
                          headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        try:
            with urlopen(request, timeout=60) as response:
                body = json.load(response)
        except HTTPError as error:
            with error:
                body = json.load(error)
        except (URLError, OSError) as error:
            raise RuntimeError(f"telegram sendPhoto: {getattr(error, 'reason', error)}") from None
        if not body.get("ok"):
            raise RuntimeError(f"telegram sendPhoto: {body.get('error_code')} {body.get('description')}")
    return photo


class Bridge:
    def __init__(self, home, tg, chat=chat_call, cancel=cancel_job, sleep=time.sleep,
                 poll_every=2, timeout=900, photo=None):
        self.home = Path(home)
        self.dir = self.home / "telegram"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.tg, self.chat, self.cancel, self.sleep = tg, chat, cancel, sleep
        self.photo = photo or (lambda chat_id, path, caption: self.tg("sendPhoto", {"chat_id": chat_id, "photo": path, "caption": caption}))
        self.poll_every, self.timeout = poll_every, timeout
        self.state = self._read("state.json") or {}
        self.owner = (self._read("owner.json") or {}).get("chat_id")
        self.pending = []
        self.job = None
        if self.owner is None:
            code_file = self.dir / "pair_code"
            if not code_file.exists():
                fd = os.open(code_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "w") as f:
                    f.write(secrets.token_hex(4) + "\n")
            log(f"not paired: send /pair {code_file.read_text().strip()} to the bot in a private chat")

    def _read(self, name):
        try:
            return json.loads((self.dir / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _write(self, name, data):
        tmp = self.dir / (name + ".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(self.dir / name)

    def send(self, chat_id, text):
        for chunk in split_text(text):
            self.tg("sendMessage", {"chat_id": chat_id, "text": chunk})

    def _fetch(self, timeout):
        params = {"timeout": timeout}
        if self.state.get("offset") is not None:
            params["offset"] = self.state["offset"]
        updates = self.tg("getUpdates", params) or []
        if updates:      # at-most-once: the offset is saved before any message is handled
            self.state["offset"] = max(u["update_id"] for u in updates) + 1
            self._write("state.json", self.state)
        return updates

    def step(self):
        if (self.home / "telegram.off").exists():
            return 0
        updates, self.pending = self.pending, []
        updates += self._fetch(30)
        for update in updates:
            try:
                self.handle(update)
            except Exception as error:   # noqa: BLE001 - at-most-once: tell the owner instead of dropping silently
                log("handle failed:", type(error).__name__, str(error)[:200])
                if self.owner is not None:
                    try:
                        self.send(self.owner, "Machine God konnte diese Nachricht nicht verarbeiten (Netzwerkfehler). Bitte nochmal senden.")
                    except RuntimeError:
                        pass
        return len(updates)

    def handle(self, update):
        message = update.get("message") or {}
        chat = message.get("chat") or {}
        chat_id, text = chat.get("id"), (message.get("text") or "").strip()
        if not text or chat_id is None:
            return
        if self.owner is None:
            self._pair(chat, chat_id, text)
        elif chat_id != self.owner:
            return
        elif text == "/cancel":
            self.send(chat_id, "Nothing is running." if self.job is None else "Cancelled.")
        elif text in ("/status", "/start"):
            self.send(chat_id, "Machine God bridge is up. Write anything; /cancel stops a running task.")
        elif (routed := route(text)) is not None:      # deterministic owner commands, no model involved
            Sicht(self.dir, self.send, self.photo).handle(chat_id, *routed)
        else:
            self.ask(chat_id, text, update["update_id"])

    def _pair(self, chat, chat_id, text):
        code_file = self.dir / "pair_code"
        word, _, code = text.partition(" ")
        if (word != "/pair" or chat.get("type") != "private" or not code_file.exists()
                or not secrets.compare_digest(code.strip(), code_file.read_text().strip())):
            return
        self._write("owner.json", {"chat_id": chat_id})
        code_file.unlink()
        self.owner = chat_id
        log("paired")
        self.send(chat_id, "paired: Machine God listens to this chat now.")

    def _lease(self):
        """host access for this one request: returns the prompt part, '' when the owner's switch is off"""
        access = self.home / "hostzugang"
        if not (access / "AN").exists():
            return ""
        token = secrets.token_hex(16)
        access.mkdir(parents=True, exist_ok=True)
        tmp = access / "lease.json.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"token_sha256": hashlib.sha256(token.encode()).hexdigest(),
                       "expires": time.time() + self.timeout + LEASE_GRACE}, f)
        tmp.replace(access / "lease.json")
        return HOST_PROMPT.format(token=token)

    def _unlease(self):
        try:
            (self.home / "hostzugang" / "lease.json").unlink()
        except OSError:
            pass

    def typing(self, chat_id):
        try:
            self.tg("sendChatAction", {"chat_id": chat_id, "action": "typing"})
        except RuntimeError as error:
            log("typing indicator failed:", error)

    def ask(self, chat_id, text, update_id):
        self.typing(chat_id)
        log(f"message {update_id}: {len(text)} chars")
        started = typed = time.monotonic()
        # mgd_chat accepts only 32 hex chars; digits are hex, so tag "7e1e" + padded update id stays idempotent
        job = self.chat(CONV, PROMPT + self._lease() + text, request_id=f"7e1e{update_id:028d}")
        if not job.get("job"):
            self._unlease()
            self.send(chat_id, f"Machine God did not accept the task: {job.get('error', 'no job id')}")
            return
        self.job = job["job"]
        try:
            while True:
                result = self.chat(CONV, job=self.job)
                if isinstance(result, str):
                    self.send(chat_id, redact(result) or "(empty answer)")
                    log(f"answered {update_id} in {time.monotonic() - started:.0f} s, {len(result)} chars")
                    return
                if time.monotonic() - started >= self.timeout:
                    self.cancel(self.job)
                    self.send(chat_id, f"Timed out after {self.timeout} s; task cancelled.")
                    return
                if self._cancel_requested():
                    self.cancel(self.job)
                    self.send(chat_id, "Cancelled.")
                    return
                if time.monotonic() - typed >= 5:
                    self.typing(chat_id)
                    typed = time.monotonic()
                self.sleep(self.poll_every)
        finally:
            self.job = None
            self._unlease()

    def _cancel_requested(self):
        """Peek for new updates while a task runs; an owner /cancel stops it, the rest waits."""
        found = False
        for update in self._fetch(0):
            message = update.get("message") or {}
            if ((message.get("chat") or {}).get("id") == self.owner
                    and (message.get("text") or "").strip() == "/cancel"):
                found = True
            else:
                self.pending.append(update)
        return found


def main():
    token_file = Path(os.getenv("MGD_TG_TOKEN_FILE", "~/.config/frank_vault/telegram.env")).expanduser()
    token = load_token(token_file)
    if not token:
        log(f"no bot token: set TELEGRAM_BOT_TOKEN or put TELEGRAM_BOT_TOKEN=... in {token_file} (mode 600)")
        sys.exit(2)
    bridge = Bridge(Path(os.getenv("MGD_HOME", "~/mgd")).expanduser(), bot_api(token),
                    timeout=int(os.getenv("MGD_TG_TIMEOUT", "900")), photo=bot_photo(token))
    while True:
        try:
            if bridge.step() == 0 and (bridge.home / "telegram.off").exists():
                time.sleep(5)
        except Exception as error:   # noqa: BLE001 - keep the bridge alive; never log the token
            log("error:", type(error).__name__, str(error).replace(token, "<token>")[:200])
            time.sleep(5)


if __name__ == "__main__":
    main()
