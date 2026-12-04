#!/usr/bin/env python3
"""Host-side watcher for Machine God's WhatsApp self-chat."""
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

try:
    from mgd_see import redact
except ImportError:
    def redact(text):
        return text


CONV = "wa-conv"
TIME_LINE = re.compile(r"\d{1,2}:\d{2}(?:\s*[AP]M)?", re.IGNORECASE)
WEEKDAY = r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)"
MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
DATE_LINE = re.compile(
    rf"Today|Yesterday|{WEEKDAY}|(?:{WEEKDAY},? )?"
    rf"(?:\d{{1,4}}[-/.]\d{{1,2}}[-/.]\d{{1,4}}|"
    rf"{MONTH} \d{{1,2}}(?:,? \d{{4}})?|\d{{1,2}} {MONTH}(?: \d{{4}})?)",
    re.IGNORECASE,
)
PROMPT = (
    "Reply to the WhatsApp conversation turn below as Machine God in the owner's "
    "language. Use at most three short sentences. Do not reveal secrets. "
    "No tool use is needed unless the owner asks. Say if you did something.\n\n"
)


def _message_lines(lines):
    return [line for raw in lines if (line := raw.strip())
            and not TIME_LINE.fullmatch(line) and not DATE_LINE.fullmatch(line)
            and line.lower() not in ('type a message', 'today', 'yesterday')]


def parse_chat(text):
    lines = [line.strip() for line in text.splitlines()]
    if "Message yourself" not in lines:
        return []
    start = len(lines) - lines[::-1].index("Message yourself")
    return _message_lines(lines[start:])


def new_user_text(lines, sent_texts):
    end = len(lines)
    while end:
        for sent in sent_texts:
            parts = _message_lines(sent.splitlines())
            if parts and lines[max(0, end - len(parts)):end] == parts:
                return "\n".join(lines[end:])
        if lines[end - 1].startswith("MG:"):
            return "\n".join(lines[end:])
        end -= 1
    return "\n".join(lines)


class State:
    def __init__(self, home):
        self.home = Path(home)
        self.directory = self.home / "wachat"
        self.path = self.directory / "state.json"
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.data = {}
        self.sent_texts = self.data.setdefault("sent_texts", [])
        self.answered = self.data.setdefault("answered", [])
        self.replies = self.data.setdefault("replies", [])

    def save(self):
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, path = tempfile.mkstemp(dir=self.directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(self.data, stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(path, self.path)
        finally:
            Path(path).unlink(missing_ok=True)

    def audit(self, **entry):
        fd = os.open(self.directory / "audit.jsonl",
                     os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry) + "\n")


class BridgeError(RuntimeError):
    pass


class Watcher:
    def __init__(self, call, chat, now, state, poll_s=15, settle_polls=1,
                 max_replies_per_hour=20, max_reply_chars=600, native_send=None):
        self.call = call
        self.chat = chat
        self.now = now
        self.state = state
        self.poll_s = poll_s
        self.settle_polls = settle_polls
        self.max_replies_per_hour = max_replies_per_hour
        self.max_reply_chars = max_reply_chars
        self.native_send = native_send
        self.tab_id = None
        self.candidate = ""
        self.stable = 0

    def _call(self, tool, **args):
        result = self.call(tool, args)
        if "error" in result:
            raise BridgeError(result["error"])
        return "\n".join(item["text"] for item in result["result"]["content"]
                         if item["type"] == "text")

    def _page(self):
        return self._call("get_page_text", tabId=self.tab_id)

    @staticmethod
    def _self_chat(page):
        lines = page.splitlines()
        if lines and lines[0].startswith(("http://", "https://")):
            if urlsplit(lines[0]).hostname != "web.whatsapp.com":
                return False
        for index, line in enumerate(lines):
            if line.strip() == "Message yourself":
                return index > 0 and "(You)" in lines[index - 1]
        return False

    def _read_chat(self):
        if self.tab_id is not None:
            try:
                page = self._page()
            except BridgeError:
                pass
            else:
                if self._self_chat(page):
                    return page
            self.tab_id = None
        tabs = self._call("tabs_context_mcp", createIfEmpty=True)
        for tab_id in re.findall(r'(?i)\btab\s*id"?\s*[:=]?\s*(\d+)', tabs):
            self.tab_id = int(tab_id)
            try:
                page = self._page()
            except BridgeError:
                continue
            if self._self_chat(page):
                return page
        self.tab_id = None
        return ""

    def _off(self):
        return (self.state.home / "wachat.off").exists()

    def _computer(self, action, **args):
        self._call("computer", tabId=self.tab_id, action=action, **args)

    def send_text(self, text, pending):
        if self.native_send is None:
            coordinate = json.loads(os.getenv("MGD_WA_COMPOSER", "[600,800]"))
            self._computer("left_click", coordinate=coordinate)
            for index, line in enumerate(text.split("\n")):
                if index:
                    self._computer("key", text="shift+Return")
                if line:
                    self._computer("type", text=line)
        if not self._self_chat(self._page()):
            self.stable = 0
            return "wrong-chat"
        if self._off():
            return "off"
        # Persist the attempt before Return so an uncertain delivery is never resent.
        pending["submitted"] = True
        self.state.save()
        if self.native_send is None:
            self._computer("key", text="Return")
        elif not self.native_send(text).get("ok"):
            return "unconfirmed"
        return self._confirm(self._page(), pending)

    def _confirm(self, page, pending):
        if not self._self_chat(page):
            return "wrong-chat"
        parts = _message_lines(pending["reply"].splitlines())
        if parse_chat(page)[-len(parts):] != parts:
            return "unconfirmed"
        ts = self.now()
        self.state.sent_texts.append(pending["reply"])
        del self.state.sent_texts[:-20]
        self.state.answered.append(pending["digest"])
        self.state.replies.append(ts)
        del self.state.data["pending"]
        self.state.save()
        self.state.audit(ts=ts, in_chars=pending["in_chars"],
                         out_chars=len(pending["reply"]), secs=ts - pending["started"])
        return "sent"

    def _finish(self, pending, answer):
        if "reply" not in pending:
            answer = redact(answer.strip()[:self.max_reply_chars])
            answer = "\n".join(line.strip() for line in answer.splitlines()).strip()
            if not answer:
                del self.state.data["pending"]
                self.state.save()
                return "empty-answer"
            pending["reply"] = "MG: " + answer
        if self._off():
            return "off"
        page = self._page()
        if not self._self_chat(page):
            self.stable = 0
            return "wrong-chat"
        user_text = new_user_text(parse_chat(page), self.state.sent_texts)
        if hashlib.sha256(user_text.encode()).hexdigest() != pending["digest"]:
            del self.state.data["pending"]
            self.state.save()
            return "changed"
        return self.send_text(pending["reply"], pending)

    def poll(self):
        if self._off():
            self.stable = 0
            return "off"
        page = self._read_chat()
        if not page:
            self.stable = 0
            return "wrong-chat"
        pending = self.state.data.get("pending")
        if pending and pending.get("submitted"):
            return self._confirm(page, pending)

        user_text = new_user_text(parse_chat(page), self.state.sent_texts)
        digest = hashlib.sha256(user_text.encode()).hexdigest()
        self.stable = self.stable + 1 if user_text == self.candidate else 1
        self.candidate = user_text

        if pending:
            if "reply" in pending:
                return self._finish(pending, "")
            answer = self.chat(CONV, job=pending["job"])
            return "running" if answer is None else self._finish(pending, answer)

        if not user_text or digest in self.state.answered:
            return "idle"
        if self.stable < self.settle_polls:
            return "settling"
        ts = self.now()
        self.state.replies[:] = [stamp for stamp in self.state.replies if stamp > ts - 3600]
        if len(self.state.replies) >= self.max_replies_per_hour:
            return "rate-limited"
        if self._off():
            return "off"
        response = self.chat(CONV, PROMPT + user_text)
        pending = {"digest": digest, "in_chars": len(user_text), "started": ts}
        self.state.data["pending"] = pending
        if isinstance(response, str):
            return self._finish(pending, response)
        pending["job"] = response["job"]
        self.state.save()
        return "running"


def request_json(port, path, body=None):
    request = Request(f"http://127.0.0.1:{port}{path}",
                      data=None if body is None else json.dumps(body).encode(),
                      headers={"X-MGD": "1", "Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as error:
        with error:
            return json.load(error)


def bridge_call(tool, args):
    # The own-Chrome backend calls this key Enter.
    if tool == "computer" and args["action"] == "key":
        args = dict(args, text=args["text"].replace("Return", "Enter"))
    return request_json(os.getenv("MGD_BROWSER_PORT", "8865"), "/call",
                        {"tool": tool, "args": args})


def chat_call(conv, text=None, *, job=None):
    port = os.getenv("MGD_GUI_PORT", "8861")
    if job is None:
        result = request_json(port, "/api/chat/send", {"text": text, "conv": conv})
        return {"job": result["job"]}
    result = request_json(port, "/api/chat/poll?" + urlencode({"job": job, "conv": conv}))
    if result.get("error") == "unknown job":
        return ""
    if "error" in result:
        raise RuntimeError("chat poll failed")
    if not result.get("done") and result.get("state") != "done":
        return None
    if result["state"] != "done":
        return ""
    history = request_json(port, "/api/chat/history?" + urlencode({"conv": conv}))
    messages = history.get("messages", history.get("jobs", []))
    return next((item["answer"] for item in reversed(messages)
                 if item.get("state") == "done" and item.get("id", item.get("job", job)) == job
                 and isinstance(item.get("answer"), str)), "")


def main():
    home = os.environ.get("MGD_HOME", str(Path.home() / "mgd"))
    watcher = Watcher(bridge_call, chat_call, time.time, State(home),
                      native_send=lambda t: bridge_call("wa_send_self", {"text": t}))
    delay = watcher.poll_s
    while True:
        try:
            watcher.poll()
        except Exception as error:
            watcher.stable = 0
            print(f"wachat cycle failed ({type(error).__name__})", file=sys.stderr, flush=True)
            delay = min(300, delay * 2)
        else:
            delay = watcher.poll_s
        time.sleep(delay)


if __name__ == "__main__":
    main()
