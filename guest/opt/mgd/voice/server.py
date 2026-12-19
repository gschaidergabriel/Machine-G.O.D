"""Machine God live voice server (U12). Stdlib only; no model loads."""
import base64
import importlib.util
import json
import re
import os
import sys
import threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

# Import set_block from sibling core.py by path
_core_spec = importlib.util.spec_from_file_location("core", os.path.join(os.path.dirname(__file__), "core.py"))
_core = importlib.util.module_from_spec(_core_spec)
_core_spec.loader.exec_module(_core)
set_block = _core.set_block


BUILTIN_PAGE = """<!doctype html>
<html>
<head><title>Machine God</title></head>
<body>
<button id="mic">Machine God</button>
</body>
</html>
"""


def run_turn(heard, brain, tts, on_text):
    """One turn after the words are known: log, think, speak. Shared by /turn, /text and the server-side microphone."""
    if on_text:
        on_text("user", heard)
    r = brain(heard, "user")
    reply = r.get("reply", "")
    if on_text:
        on_text("assistant", reply)
    audio, visemes = tts(reply)
    out = {"heard": heard, "reply": reply, "status": r.get("status", ""), "audio_b64": base64.b64encode(audio).decode(), "visemes": visemes}
    if r.get("action"):
        out["action"] = r["action"]
    return out


class VoiceHandler(BaseHTTPRequestHandler):
    def __init__(self, *args, stt=None, brain=None, tts=None, flag_path=None, on_text=None, page_path=None, on_confirm=None, fillers=None, **kwargs):
        self._fillers = fillers if fillers is not None else []
        self._stt = stt
        self._brain = brain
        self._tts = tts
        self._flag_path = flag_path
        self._on_text = on_text
        self._page_path = page_path
        self._on_confirm = on_confirm
        self._lock = threading.Lock()
        super().__init__(*args, **kwargs)

    @property
    def _turns(self):
        return self.server._turns

    @_turns.setter
    def _turns(self, value):
        self.server._turns = value

    def _check_blocked(self):
        return os.path.exists(self._flag_path)

    _LOCAL_ORIGIN = re.compile(r"^https?://(127\.0\.0\.1|localhost)(:\d+)?$")

    def end_headers(self):
        """The Desk panel (another local port) talks to this server: CORS only for a localhost origin, never for a foreign page."""
        o = self.headers.get("Origin", "") if self.headers else ""
        if o and self._LOCAL_ORIGIN.match(o):
            self.send_header("Access-Control-Allow-Origin", o)
            self.send_header("Vary", "Origin")
        super().end_headers()

    def do_OPTIONS(self):
        o = self.headers.get("Origin", "")
        if not self._LOCAL_ORIGIN.match(o):
            self.send_response(403)
            self.end_headers()
            return
        self.send_response(204)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Actor, X-Sample-Rate")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _send_json(self, status, data):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        body = json.dumps(data).encode()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, status, content):
        self.send_response(status)
        self.send_header("Content-Type", "text/html")
        body = content.encode()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_error(self, status, message=None):
        if message:
            self._send_json(status, {"error": message})
        else:
            self.send_response(status)
            self.end_headers()

    def _read_body(self, max_size=20 * 1024 * 1024):
        cl = self.headers.get("Content-Length")
        if cl is None:
            return b""
        length = int(cl)
        if length > max_size:
            # Read and discard to allow client to finish
            remaining = length
            chunk_size = 64 * 1024
            while remaining > 0:
                chunk = self.rfile.read(min(chunk_size, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
            raise ValueError("oversize")
        return self.rfile.read(length)

    def _check_host_for_block(self):
        host = self.headers.get("Host", "")
        host_no_port = host.split(":")[0]
        return host_no_port in ("127.0.0.1", "localhost")

    def _check_actor_owner_gui(self):
        return self.headers.get("X-Actor") == "owner_gui"

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/":
            if self._page_path and os.path.exists(self._page_path):
                try:
                    with open(self._page_path, "r") as f:
                        content = f.read()
                except Exception:
                    content = BUILTIN_PAGE
            else:
                content = BUILTIN_PAGE
            self._send_html(200, content)
        elif path == "/filler":   # a short pre-rendered spoken filler, ?n=<index>; 404 until the first one exists
            try:
                n = int((parse_qs(parsed.query).get("n") or ["0"])[0])
            except ValueError:
                n = 0
            if not self._fillers:
                self._send_error(404)
                return
            body = self._fillers[n % len(self._fillers)]
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/state":
            blocked = self._check_blocked()
            self._send_json(200, {"blocked": blocked, "ready": True, "turns": self._turns})
        elif path == "/voice" and self.server._voice:   # which voice speaks (A/B for the owner)
            v = self.server._voice
            extra = {"lang": v.lang, "langs": list(v.langs)} if hasattr(v, "langs") else {}
            if hasattr(v, "cognition"):   # hybrid voice: the E-PQ state that steers the prosody, and the prosody it produced last
                extra["cognition"], extra["prosody"] = v.cognition(), getattr(v, "last_prosody", None)
            self._send_json(200, dict({"mode": v.mode, "modes": list(v.modes)}, **extra))
        elif path == "/events":   # replies produced by the server-side microphone, picked up by the page
            ev, self.server._events[:] = list(self.server._events), []
            mic = self.server._mic
            self._send_json(200, {"events": ev, "servermic": bool(mic and mic.running)})
        else:
            self._send_error(404)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/block":
            if not self._check_host_for_block() or not self._check_actor_owner_gui():
                self._send_error(403)
                return
            try:
                body = self._read_body()
                data = json.loads(body) if body else {}
                blocked = bool(data.get("blocked", False))
                set_block(self._flag_path, blocked, "owner_gui")
                if blocked and self.server._mic:
                    self.server._mic.stop()
                self._send_json(200, {"blocked": blocked})
            except Exception as e:
                self._send_error(502, str(e))
        elif path == "/voice" and self.server._voice:
            # the owner's choice of voice (monster = old, human = Piper without the vocoder + prosody + breaths, human_hq, own); same guards as /block
            if not self._check_host_for_block() or not self._check_actor_owner_gui():
                self._send_error(403)
                return
            try:
                data = json.loads(self._read_body() or b"{}")
                v = self.server._voice
                lang = data.get("lang")
                if lang is not None:   # spoken language of the ASR: de (fast), en, auto (slow); replies pick their voice by their own language
                    if lang not in getattr(v, "langs", ()):
                        self._send_error(400, "unknown_lang")
                        return
                    v.lang = lang
                    self._send_json(200, {"lang": lang})
                    return
                mode = str(data.get("mode", ""))
                if mode not in v.modes:
                    self._send_error(400, "unknown_mode")
                    return
                v.mode = mode
                self._send_json(200, {"mode": mode})
            except Exception as e:
                self._send_error(502, str(e))
        elif path == "/servermic" and self.server._mic:
            # the owner's click: listen with the laptop's own microphone (no browser permission needed). Same guards as /block, never while blocked.
            if not self._check_host_for_block() or not self._check_actor_owner_gui():
                self._send_error(403)
                return
            if self._check_blocked():
                self._send_error(403, "voice_blocked")
                return
            try:
                on = bool(json.loads(self._read_body() or b"{}").get("on", False))
                (self.server._mic.start if on else self.server._mic.stop)()
                self._send_json(200, {"servermic": on})
            except Exception as e:
                self._send_error(502, str(e))
        elif path == "/confirm" and self._on_confirm:
            # the owner's click on the popup: same guards as /block (local Host, header X-Actor owner_gui), and never while blocked
            if not self._check_host_for_block() or not self._check_actor_owner_gui():
                self._send_error(403)
                return
            if self._check_blocked():
                self._send_error(403, "voice_blocked")
                return
            try:
                data = json.loads(self._read_body() or b"{}")
                res = self._on_confirm(str(data.get("id", "")), bool(data.get("approve", False)))
                reply = res.get("reply", "")
                if self._on_text and reply:
                    self._on_text("assistant", reply)
                audio_bytes, visemes = self._tts(reply) if reply else (b"", [])
                self._send_json(200, {"heard": "", "reply": reply, "status": res.get("status", ""),
                                      "audio_b64": base64.b64encode(audio_bytes).decode(), "visemes": visemes})
            except ValueError as e:
                self._send_error(413 if str(e) == "oversize" else 502, None if str(e) == "oversize" else str(e))
            except Exception as e:
                self._send_error(502, str(e))
        elif path in ("/turn", "/text"):
            if not self._check_host_for_block():  # DNS-rebinding guard: only a page served from this host may talk
                self._send_error(403)
                return
            if self._check_blocked():
                self._send_error(403, "voice_blocked")
                return
            try:
                body = self._read_body()
                if path == "/turn":
                    sr = int(self.headers.get("X-Sample-Rate", "16000"))
                    heard = self._stt(body, sr) if body else ""
                    if not heard:
                        self._send_json(200, {"heard": "", "reply": "", "status": "", "audio_b64": "", "visemes": []})
                        return
                else:
                    data = json.loads(body) if body else {}
                    heard = data.get("text", "")

                out = run_turn(heard, self._brain, self._tts, self._on_text)
                with self._lock:
                    self._turns += 1

                self._send_json(200, out)
            except ValueError as e:
                if str(e) == "oversize":
                    self._send_error(413)
                else:
                    self._send_error(502, str(e))
            except Exception as e:
                self._send_error(502, str(e))
        else:
            self._send_error(404)

    def log_message(self, format, *args):
        pass


def make_server(port, stt, brain, tts, flag_path, on_text=None, page_path=None, on_confirm=None, fillers=None, mic_factory=None, voice_ctl=None):
    def handler(*args, **kwargs):
        VoiceHandler(*args, stt=stt, brain=brain, tts=tts, flag_path=flag_path, on_text=on_text, page_path=page_path, on_confirm=on_confirm, fillers=fillers, **kwargs)
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    server._turns, server._events, server._mic, server._voice = 0, [], None, voice_ctl

    def on_utterance(pcm):   # one finished utterance from the server-side microphone
        heard = stt(pcm, 16000)
        if not heard or os.path.exists(flag_path):
            return
        out = run_turn(heard, brain, tts, on_text)
        server._turns += 1
        server._events.append(out)
        server._mic.mute(len(out["audio_b64"]) * 0.75 / 44100.0 + 2.5)   # do not hear our own reply

    if mic_factory:
        server._mic = mic_factory(on_utterance)
    return server