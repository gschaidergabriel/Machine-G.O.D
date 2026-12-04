#!/usr/bin/env python3
"""Host-side watcher for Machine God's WhatsApp self-chat."""
import fcntl
import hashlib
import json
import os
import sys
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

try:
    from mgd_see import redact
except ImportError:
    def redact(text):
        return text


CONV = "wa-conv"
PROMPT = """Execute the owner's request below with tools as Machine God.
Answer in the owner's language. Give a final report of at most five short lines:
what you did, what you verified, and what failed. If a needed tool is missing,
say so instead of pretending. Never reveal secrets.
To write to another WhatsApp chat, use ONLY this command and believe only verified:true:
/opt/mgd/bin/mgd-browser-call wa_send_chat '{"chat":"<exact name>","text":"..."}'
Never navigate or click the WhatsApp tab, never click screen coordinates, and
never open a second WhatsApp tab. Send texts to third parties exactly as the
owner asked, in the language the owner names.

"""
RETRY = "\nprevious attempt hung, do the smallest next step first"


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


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

        self.queue = self.data.setdefault("queue", [])
        self.unconfirmed = self.data.setdefault("unconfirmed", [])
        pending = self.data.pop("pending", None)
        if pending:
            pending.update(id=pending["digest"], seen_ts=pending["started"])
            self.queue.insert(0, pending)
            self.save()

    def save(self):
        self.write(self.path, self.data)

    def write(self, target, data):
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, path = tempfile.mkstemp(dir=self.directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(data, stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(path, target)
        finally:
            Path(path).unlink(missing_ok=True)

    def audit(self, **entry):
        fd = os.open(self.directory / "audit.jsonl",
                     os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry) + "\n")


class Watcher:
    def __init__(self, read_inbox, chat, now, state, poll_s=3, settle_polls=1,
                 max_replies_per_hour=60, max_reply_chars=600, native_send=None, heal=None,
                 cancel=None, sender=None):
        self.chat = chat
        self.now = now
        self.state = state
        self.poll_s = poll_s
        self.settle_polls = settle_polls
        self.max_replies_per_hour = max_replies_per_hour
        self.max_reply_chars = max_reply_chars
        self.native_send = native_send
        self.heal, self.wrong_polls, self.last_heal = heal, 0, 0
        self.cancel = cancel
        self.read_inbox = read_inbox
        self.sender = sender
        self.sending = None
        self.candidate = None
        self.stable = 0

    def _off(self):
        return (self.state.home / "wachat.off").exists()

    def _enqueue(self, messages):
        known = set(self.state.answered)
        known.update(item["digest"] for item in self.state.queue + self.state.unconfirmed)
        own = set(self.state.sent_texts)
        own.update(item["reply"] for item in self.state.queue + self.state.unconfirmed
                   if "reply" in item)
        cursor = self.state.data.get("cursor")
        start = 0
        for index, row in enumerate(messages):
            text = row["text"]
            if (row["id"] == cursor or
                    (cursor is None and (text.startswith("MG:") or text in own))):
                start = index + 1
        new = messages[start:]
        candidate = [(row["id"], row["text"]) for row in new]
        self.stable = self.stable + 1 if candidate == self.candidate else 1
        self.candidate = candidate
        if new and self.stable < self.settle_polls:
            return False
        for row in new:
            text = row["text"]
            key = digest(text)
            if text and not text.startswith("MG:") and text not in own and key not in known:
                self.state.queue.append(dict(id=row["id"], text=text, digest=key,
                                             seen_ts=self.now()))
                known.add(key)
        if messages and messages[-1]["id"] != cursor:
            self.state.data["cursor"] = messages[-1]["id"]
            self.state.save()
        return True

    def _confirmed(self, item):
        ts = self.now()
        self.state.sent_texts.append(item["reply"])
        del self.state.sent_texts[:-20]
        self.state.answered.append(item["digest"])
        self.state.replies.append(ts)
        collection = self.state.unconfirmed if item in self.state.unconfirmed else self.state.queue
        collection.remove(item)
        self.state.save()
        self.state.audit(ts=ts, in_chars=item.get("in_chars", len(item.get("text", ""))),
                         out_chars=len(item["reply"]), secs=ts - item["started"])
        return "sent"

    @staticmethod
    def _visible(item, messages):
        return any(row["id"] not in item.get("prior_matches", [])
                   and row["text"].split() == item["reply"].split() for row in messages)

    def _send_result(self, item, result, messages):
        if result.get("verified") is True or self._visible(item, messages):
            return self._confirmed(item)
        if result.get("error") in {"not in self chat", "no composer", "no WhatsApp tab",
                                  "multiple WhatsApp tabs", "draft mismatch"} or (
                "requires write consent" in result.get("error", "")):
            item.pop("submitted")
        else:
            self.state.queue.remove(item)
            self.state.unconfirmed.append(item)
        self.state.save()
        return "unconfirmed"

    def _send_final(self, item, messages):
        if item.get("submitted"):
            return self._send_result(item, {}, messages)
        reply = item["reply"]
        item["prior_matches"] = [row["id"] for row in messages
                                 if row["text"].split() == reply.split()]
        item["submitted"] = True
        self.state.save()
        if self.sender is not None:
            self.sending = (item, self.sender.submit(self.native_send, reply))
            return "sending"
        return self._send_result(item, self.native_send(reply), messages)

    def _ack(self):
        if self.native_send is None or self.sending or self._off():
            return
        for index, item in enumerate(self.state.queue):
            if self.now() - item["seen_ts"] <= 8 or item.get("acked"):
                continue
            text = (f"MG: gesehen, in der Warteschlange ({index} vor mir)."
                    if index and self.state.queue[0].get("job") else "MG: gesehen, bin dran.")
            item["acked"] = True
            self.state.save()
            if self.sender is None:
                self.native_send(text)
            else:
                self.sending = (None, self.sender.submit(self.native_send, text))
                break

    def _finish(self, item, answer):
        lines = [line.strip() for line in redact(answer.strip()).splitlines()[:5]]
        answer = "\n".join(lines).strip()[:self.max_reply_chars]
        item["reply"] = "MG: " + (answer or "Kein Ergebnis verfügbar. Der Auftrag konnte nicht bestätigt werden.")
        item.pop("job", None)
        self.state.save()

    def _start(self, item):
        if "request_id" not in item:
            ts = self.now()
            item.update(started=ts, progress_ts=ts, cursor=0, request_id=uuid.uuid4().hex)
            self.state.save()
        text = item["text"] + (RETRY if item.get("retried") else "")
        try:
            response = self.chat(CONV, PROMPT + text, request_id=item["request_id"])
        except (OSError, ValueError):
            if self.now() - item["started"] < 300:
                raise
            try:
                self.cancel(item["request_id"])
            except (OSError, ValueError, RuntimeError):
                self._finish(item, "Chat-Dienst antwortete nicht. Start und Abbruch sind unbestätigt.")
            else:
                self._finish(item, "Chat-Dienst antwortete nicht. Auftrag wurde abgebrochen.")
            return
        if isinstance(response, str):
            self._finish(item, response)
        elif "job" in response:
            item["job"] = response["job"]
            self.state.save()
        else:
            self._finish(item, "Auftrag konnte nicht gestartet werden.")

    def _advance(self, item):
        if "cancel_reason" in item:
            self._cancel_stalled(item)
            return
        ts = self.now()
        job = item["job"]
        cursor = item.get("cursor", 0)
        try:
            if cursor:
                answer = self.chat(CONV, job=job, after=cursor)
            else:
                answer = self.chat(CONV, job=job)
        except (OSError, RuntimeError):
            if not self._hung(item, ts):
                raise
            answer = None
        if isinstance(answer, str):
            self._finish(item, answer)
            return
        if answer and answer.get("next", cursor) > cursor:
            item.update(progress_ts=ts, cursor=answer["next"])
            self.state.save()
        reason = self._hung(item, ts)
        if reason:
            item.update(cancel_reason=reason, cancel_started=ts)
            self.state.save()
            self._cancel_stalled(item)

    def _cancel_stalled(self, item):
        try:
            result = self.cancel(item["job"])
        except (OSError, ValueError, RuntimeError):
            if self.now() - item["cancel_started"] < 60:
                raise
            self._finish(item, f"Auftrag hing: {item['cancel_reason']}. Abbruch konnte nicht bestätigt werden.")
            return
        reason = item.pop("cancel_reason")
        item.pop("cancel_started")
        if result in ("done", "failed"):
            self.state.save()
            return
        item.pop("job")
        item.pop("request_id", None)
        if item.get("retried"):
            self._finish(item, f"Auftrag hing zweimal und wurde abgebrochen: {reason}. Bitte nochmal oder kleiner formulieren.")
        elif "text" not in item:
            self._finish(item, f"Auftrag wurde abgebrochen: {reason}. Bitte nochmal formulieren.")
        else:
            item["retried"] = True
            self.state.save()
            self._start(item)

    @staticmethod
    def _hung(item, ts):
        if ts - item["started"] >= 900:
            return "15 Minuten Laufzeit"
        if ts - item.get("progress_ts", item["started"]) >= 300:
            return "5 Minuten ohne neue Ereignisse"
        return None

    def poll(self):
        if self._off():
            self.stable = 0
            return "off"
        read_error = None
        try:
            snapshot = self.read_inbox()
        except (OSError, EOFError, RuntimeError, ValueError) as error:
            read_error = error
            snapshot = {"self_chat": False}
        self_chat = snapshot["self_chat"]
        messages = snapshot.get("messages", [])
        settled = self._enqueue(messages) if self_chat else True

        if self.sending and self.sending[1].done():
            item, future = self.sending
            self.sending = None
            try:
                result = future.result()
            except (OSError, ValueError, RuntimeError):
                result = {}
            if item is not None:
                return self._send_result(item, result, messages)

        for item in self.state.unconfirmed:
            if self._visible(item, messages):
                return self._confirmed(item)

        status = "idle"
        if self.state.queue:
            item = self.state.queue[0]
            if item.get("job"):
                try:
                    self._advance(item)
                except (OSError, ValueError, RuntimeError):
                    if self_chat:
                        self._ack()
                    raise
            elif "reply" not in item and self_chat:
                ts = self.now()
                self.state.replies[:] = [stamp for stamp in self.state.replies if stamp > ts - 3600]
                if len(self.state.replies) >= self.max_replies_per_hour:
                    self._ack()
                    return "rate-limited"
                try:
                    self._start(item)
                except (OSError, ValueError):
                    self._ack()
                    raise

            if "reply" in item and self_chat and not self.sending and not self._off():
                return self._send_final(item, messages)
            status = "running"
        elif self.state.unconfirmed:
            status = "unconfirmed"

        if read_error:
            raise read_error
        if not self_chat:
            return "wrong-chat"
        self._ack()
        return status if settled else "settling"

    def cycle(self):
        error = None
        try:
            result = self.poll()
            if result == "wrong-chat":
                error = result
                self.wrong_polls += 1
                if self.heal and self.wrong_polls >= 3 and self.now() - self.last_heal >= 60:
                    self.last_heal = self.now()
                    try:
                        self.heal()
                    except Exception as exc:
                        print(f"wachat heal failed ({type(exc).__name__})", file=sys.stderr, flush=True)
            elif self.state.unconfirmed or result == "unconfirmed":
                error = "unconfirmed delivery"
            if result != "wrong-chat":
                self.wrong_polls = 0
        except Exception as exc:
            self.stable = 0
            error = type(exc).__name__
            print(f"wachat cycle failed ({error})", file=sys.stderr, flush=True)
        finally:
            queue = self.state.queue
            self.state.write(self.state.directory / "heartbeat.json", {
                "ts": self.now(), "queue_len": len(queue),
                "running_job": queue[0].get("job") if queue else None, "last_error": error,
            })
        return error


def request_json(port, path, body=None, *, timeout=2):
    request = Request(f"http://127.0.0.1:{port}{path}",
                      data=None if body is None else json.dumps(body).encode(),
                      headers={"X-MGD": "1", "Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except HTTPError as error:
        with error:
            return json.load(error)


def native_send(text):
    return request_json(os.getenv("MGD_BROWSER_PORT", "8865"), "/call",
                        {"tool": "wa_send_self", "args": {"text": text}}, timeout=15)


def cancel_job(job):
    result = request_json(os.getenv("MGD_GUI_PORT", "8861"), "/api/chat/cancel", {"job": job})
    if "error" in result and result["error"] != "unknown job":
        raise RuntimeError("chat cancel failed")
    return result.get("state")


def chat_call(conv, text=None, *, job=None, after=0, request_id=None):
    port = os.getenv("MGD_GUI_PORT", "8861")
    if job is None:
        body = {"text": text, "conv": conv}
        if request_id:
            body["request_id"] = request_id
        return request_json(port, "/api/chat/send", body)
    query = {"job": job, "conv": conv}
    if after:
        query["after"] = after
    result = request_json(port, "/api/chat/poll?" + urlencode(query))
    if result.get("error") == "unknown job":
        return ""
    if "error" in result:
        raise RuntimeError("chat poll failed")
    if not result.get("done") and result.get("state") != "done":
        return result
    if result["state"] != "done":
        return ("Auftrag wurde abgebrochen." if result["state"] == "cancelled"
                else "Auftrag fehlgeschlagen. Es liegt kein bestätigtes Ergebnis vor.")
    history = request_json(port, "/api/chat/history?" + urlencode({"conv": conv}))
    messages = history.get("messages", history.get("jobs", []))
    return next((item["answer"] for item in reversed(messages)
                 if item.get("state") == "done" and item.get("id", item.get("job")) == job
                 and isinstance(item.get("answer"), str)), "")


def status(home):
    from mgd_wasend import open_self_whatsapp, read_whatsapp

    try:
        heartbeat = json.loads((Path(home) / "wachat/heartbeat.json").read_text())
        age = time.time() - heartbeat["ts"]
        queue_len = heartbeat["queue_len"]
        fresh = 0 <= age < 30
        print(f"Heartbeat age {age:.1f} s, queue length {queue_len}")
        if heartbeat.get("last_error"):
            print(f"Last error {heartbeat['last_error']}")
    except (OSError, KeyError, ValueError, TypeError):
        print("Heartbeat age unknown, queue length unknown")
        fresh = False
    try:
        reachable = request_json(os.getenv("MGD_BROWSER_PORT", "8865"), "/health").get("ok")
    except (OSError, ValueError):
        reachable = False
    print(f"Bridge {'reachable' if reachable else 'unreachable'}")
    try:
        snapshot = read_whatsapp()
        print(f"WhatsApp tab header {snapshot['header'] or '(empty)'} "
              f"(self chat {'yes' if snapshot['self_chat'] else 'no'})")
    except (OSError, EOFError, RuntimeError, ValueError, KeyError):
        print("WhatsApp tab header unavailable (self chat unknown)")
    return 0 if fresh else 1


def main():
    from mgd_wasend import read_whatsapp

    home = os.environ.get("MGD_HOME", str(Path.home() / "mgd"))
    if sys.argv[1:] == ["status"]:
        return status(home)
    directory = Path(home) / "wachat"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory / "watcher.lock").open("a") as lock, ThreadPoolExecutor(max_workers=1) as sender:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("WhatsApp watcher already running", file=sys.stderr)
            return 1
        lock.truncate(0)
        lock.write(f"{os.getpid()}\n")
        lock.flush()
        watcher = Watcher(read_whatsapp, chat_call, time.time, State(home), native_send=native_send,
                          cancel=cancel_job, sender=sender, heal=open_self_whatsapp)
        delay = watcher.poll_s
        while True:
            started = time.monotonic()
            error = watcher.cycle()
            delay = min(60, delay * 2) if error and error not in {"wrong-chat", "unconfirmed delivery"} else watcher.poll_s
            time.sleep(max(0, delay - (time.monotonic() - started)))


if __name__ == "__main__":
    raise SystemExit(main())
