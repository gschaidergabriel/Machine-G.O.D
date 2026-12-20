#!/usr/bin/env python3
"""nora_helper.py -- HTTP server for Nora face/voice (stdlib only)."""
import os
import sys
import json
import sqlite3
import hashlib
import secrets
import subprocess
import re
import wave
import math
import struct
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from pathlib import Path
from typing import Optional, List, Tuple, Dict, Any


# ---- env defaults ---------------------------------------------------------
PORT = int(os.environ.get("NORA_PORT", "8874"))
PIPER = os.environ.get("PIPER", "/opt/piper/piper")
VOICE = os.path.expanduser(os.environ.get("VOICE", "~/.local/share/nora/voices/en_US-lessac-medium.onnx"))
ASSETS = Path(os.environ.get("NORA_ASSETS", Path(__file__).resolve().parents[3] / "guest/opt/mgd/assets")).resolve()
OUT_DIR = Path(os.path.expanduser(os.environ.get("NORA_OUT", "~/.local/share/nora/out"))).resolve()
ZWILLING_DB = Path(os.path.expanduser(os.environ.get("ZWILLING_DB", "~/.local/share/zwilling-embodiment/zwilling.db"))).resolve()

OUT_DIR.mkdir(parents=True, exist_ok=True)
try:
    OUT_DIR.chmod(0o700)
except Exception:
    pass

PIXY_KOPF = Path(os.path.expanduser("~/entityos-mgd/host/pixy-kopf/bin/pixy-kopf"))


# ---- pure functions -------------------------------------------------------
def rms_visemes(samples: List[int], rate: int) -> List[List[float]]:
    """Convert 16-bit PCM samples to viseme timeline (50 ms windows, RMS bands)."""
    if not samples or rate <= 0:
        return []
    window = int(rate * 0.05)  # 50 ms
    if window <= 0:
        window = 1
    out = []
    for i in range(0, len(samples), window):
        chunk = samples[i:i + window]
        if not chunk:
            continue
        rms = math.sqrt(sum(s * s for s in chunk) / len(chunk)) / 32768.0
        t_ms = (i / rate) * 1000.0
        if rms < 0.02:
            name = "rest"
        elif rms < 0.08:
            name = "closed"
        elif rms < 0.18:
            name = "open"
        elif rms < 0.35:
            name = "wide"
        else:
            name = "round"
        out.append([t_ms, name])
    return out


def _find_pan_tilt(d: Dict[str, Any]) -> Tuple[Optional[float], Optional[float]]:
    """Recursively search for pan/tilt keys in nested dict."""
    pan = None
    tilt = None
    if isinstance(d, dict):
        for k, v in d.items():
            kl = k.lower()
            if kl == "pan" and isinstance(v, (int, float)):
                pan = float(v)
            elif kl == "tilt" and isinstance(v, (int, float)):
                tilt = float(v)
            if pan is not None and tilt is not None:
                return pan, tilt
            if isinstance(v, dict):
                p, t = _find_pan_tilt(v)
                if pan is None:
                    pan = p
                if tilt is None:
                    tilt = t
                if pan is not None and tilt is not None:
                    return pan, tilt
            elif isinstance(v, list):
                for item in v:
                    p, t = _find_pan_tilt(item) if isinstance(item, dict) else (None, None)
                    if pan is None:
                        pan = p
                    if tilt is None:
                        tilt = t
                    if pan is not None and tilt is not None:
                        return pan, tilt
    return pan, tilt


def gaze_from_status(d: Dict[str, Any]) -> Optional[Dict[str, float]]:
    """Extract gaze {x,y} from status dict. x=clamp(pan/140,-1,1), y=clamp(tilt/80,-1,1)."""
    pan, tilt = _find_pan_tilt(d)
    if pan is None or tilt is None:
        return None
    x = max(-1.0, min(1.0, pan / 140.0))
    y = max(-1.0, min(1.0, tilt / 80.0))
    return {"x": x, "y": y}


def expression_from_state(s: Optional[Dict[str, Any]]) -> str:
    """Return 'tired', 'alert', or 'neutral' based on twin state."""
    if not s:
        return "neutral"
    T1 = s.get("T1")
    util = s.get("util")
    f_ratio = s.get("f_ratio")
    if T1 is not None and T1 >= 88:
        return "tired"
    if util is not None and util >= 0.85 and f_ratio is not None and f_ratio < 0.5:
        return "tired"
    if util is not None and util >= 0.6:
        return "alert"
    return "neutral"


# ---- server ---------------------------------------------------------------
class NoraHandler(BaseHTTPRequestHandler):
    def _cors(self):
        origin = self.headers.get("Origin", "")
        if re.fullmatch(r"http://(127\.0\.0\.1|localhost)(:[0-9]{1,5})?", origin):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def _send_json(self, data: Dict[str, Any], status: int = 200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self._cors()
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def _send_file(self, path: Path, mime: str):
        try:
            data = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self._cors()
            self.end_headers()
            self.wfile.write(data)
        except FileNotFoundError:
            self.send_response(404)
            self._cors()
            self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/state":
            self._handle_state()
        elif path == "/face.js":
            self._send_file(ASSETS / "face.js", "application/javascript")
        elif path == "/face.css":
            self._send_file(ASSETS / "face.css", "text/css")
        elif path == "/nora.html":
            self._send_nora_html()
        elif path.startswith("/wav/"):
            self._serve_wav(path)
        else:
            self.send_response(404)
            self._cors()
            self.end_headers()

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/say":
            self._handle_say()
        else:
            self.send_response(404)
            self._cors()
            self.end_headers()

    def _handle_state(self):
        # gaze from pixy-kopf
        gaze = None
        gaze_src = "not available"
        try:
            res = subprocess.run(
                [sys.executable, str(PIXY_KOPF), "status"],
                capture_output=True, text=True, timeout=5
            )
            if res.returncode == 0:
                data = json.loads(res.stdout.strip())
                gaze = gaze_from_status(data)
                if gaze is not None:
                    gaze_src = "pixy-kopf"
        except Exception:
            pass

        # expression from zwilling db
        expr = "neutral"
        expr_src = "not available"
        try:
            if ZWILLING_DB.exists():
                conn = sqlite3.connect(f"file:{ZWILLING_DB}?mode=ro", uri=True)
                try:
                    row = conn.execute("SELECT state FROM twz_state ORDER BY id DESC LIMIT 1").fetchone()
                    if row:
                        state = json.loads(row[0])
                        expr = expression_from_state(state)
                        expr_src = "zwilling"
                finally:
                    conn.close()
        except Exception:
            pass

        self._send_json({
            "gaze": gaze,
            "expression": expr,
            "speaking": False,
            "viseme": "rest",
            "sources": {"gaze": gaze_src, "expression": expr_src}
        })

    def _handle_say(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 4096:
            self._send_json({"error": "bad request"}, 400)
            return
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode())
            text = payload.get("text", "")
        except Exception:
            self._send_json({"error": "invalid json"}, 400)
            return

        if not text or len(text) > 400:
            self._send_json({"error": "text too long"}, 400)
            return

        uid = secrets.token_hex(6)  # 12 hex chars
        wav_path = OUT_DIR / f"{uid}.wav"

        try:
            proc = subprocess.run(
                [PIPER, "--model", VOICE, "--output_file", str(wav_path)],
                input=text.encode(), capture_output=True, timeout=30
            )
            if proc.returncode != 0 or not wav_path.exists():
                self._send_json({"error": "piper failed"}, 500)
                return
        except Exception:
            self._send_json({"error": "piper failed"}, 500)
            return

        # read wav for sha256, duration, visemes
        try:
            with wave.open(str(wav_path), "rb") as wf:
                nframes = wf.getnframes()
                rate = wf.getframerate()
                sampwidth = wf.getsampwidth()
                frames = wf.readframes(nframes)
            seconds = nframes / rate if rate else 0.0
            sha = hashlib.sha256(wav_path.read_bytes()).hexdigest()   # hash of the served file, so it can be checked against it
            samples = []
            if sampwidth == 2:
                samples = struct.unpack(f"<{nframes}h", frames)
            visemes = rms_visemes(samples, rate)
        except Exception:
            seconds = 0.0
            sha = ""
            visemes = []

        self._send_json({
            "id": uid,
            "wav_sha256": sha,
            "seconds": round(seconds, 3),
            "visemes": visemes
        })

    def _serve_wav(self, path: str):
        # /wav/<id>.wav
        name = path[5:]  # strip /wav/
        if not name.endswith(".wav"):
            self.send_response(404)
            self._cors()
            self.end_headers()
            return
        uid = name[:-4]
        if not all(c in "0123456789abcdef" for c in uid) or len(uid) != 12:
            self.send_response(404)
            self._cors()
            self.end_headers()
            return
        wav_path = OUT_DIR / f"{uid}.wav"
        self._send_file(wav_path, "audio/wav")

    def _send_nora_html(self):
        html = """<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>Avatar</title>
  <link rel="stylesheet" href="/face.css">
  <style>
    body { margin:0; background:#000; color:#fff; font-family:sans-serif; height:100vh; display:flex; flex-direction:column; }
    #face { flex:1; display:flex; align-items:center; justify-content:center; }
    #controls { padding:1rem; display:flex; gap:0.5rem; flex-wrap:wrap; justify-content:center; background:#111; border-top:1px solid #333; }
    input[type=text] { flex:1; min-width:200px; padding:0.5rem; background:#222; border:1px solid #444; color:#fff; }
    button { padding:0.5rem 1rem; background:#8b0000; color:#fff; border:none; cursor:pointer; }
    button:hover { background:#a00; }
  </style>
</head>
<body>
  <div id="face"></div>
  <div id="controls">
    <input type="text" id="txt" placeholder="Text to speak (max 400 chars)">
    <button id="speak">Speak</button>
  </div>
  <script src="/face.js"></script>
  <script>
    const faceDiv = document.getElementById('face');
    const face = MGDFace.createFace(faceDiv, { faceColor: '#000', accentColor: '#8b0000', accentColorBright: '#c1121f' });
    const txt = document.getElementById('txt');
    const speakBtn = document.getElementById('speak');
    let audio = null;
    let visemeTimeline = [];
    let visemeIndex = 0;
    let startTime = 0;
    let animFrame = null;

    function pollState() {
      fetch('/state', {credentials:'omit'}).then(r=>r.json()).then(s=>{
        if (s.gaze) face.lookAt(s.gaze.x, s.gaze.y);
        face.setExpression(s.expression);
        if (s.viseme && s.viseme !== 'rest') face.setViseme(s.viseme);
      }).catch(()=>{});
    }
    setInterval(pollState, 500);

    function driveVisemes() {
      if (!visemeTimeline.length) return;
      const now = (performance.now() - startTime);
      while (visemeIndex < visemeTimeline.length && visemeTimeline[visemeIndex][0] <= now) {
        face.setViseme(visemeTimeline[visemeIndex][1]);
        visemeIndex++;
      }
      if (visemeIndex < visemeTimeline.length) {
        animFrame = requestAnimationFrame(driveVisemes);
      }
    }

    speakBtn.onclick = async () => {
      const text = txt.value.trim();
      if (!text) return;
      speakBtn.disabled = true;
      try {
        const res = await fetch('/say', {
          method:'POST', headers:{'Content-Type':'application/json'},
          body:JSON.stringify({text})
        });
        const data = await res.json();
        if (data.id) {
          visemeTimeline = data.visemes || [];
          visemeIndex = 0;
          startTime = performance.now();
          if (audio) audio.pause();
          audio = new Audio(`/wav/${data.id}.wav`);
          audio.play();
          driveVisemes();
        }
      } catch(e) {
        console.error(e);
      } finally {
        speakBtn.disabled = false;
      }
    };
  </script>
</body>
</html>"""
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self._cors()
        self.end_headers()
        self.wfile.write(html.encode())


def main():
    server = HTTPServer(("127.0.0.1", PORT), NoraHandler)
    print(f"Nora server on http://127.0.0.1:{PORT}", file=sys.stderr)
    server.serve_forever()


if __name__ == "__main__":
    main()