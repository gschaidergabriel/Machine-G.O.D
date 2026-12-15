"""Client for the resident omega-voice ASR (ws://127.0.0.1:8871/voice). One session per channel, kept open (the service keeps the model warm
while a session is open; no cold model load here). Token minted locally from the service secret (never printed).
Falls back to local faster-whisper subprocess when omega-voice is unavailable."""
import asyncio, json, sys, os
import numpy as np

sys.path.insert(0, os.path.expanduser("~/omega-voice"))
try:
    from server import token as vtoken
    import websockets
except ImportError:
    vtoken = websockets = None

URL = "ws://127.0.0.1:8871/voice"

class Session:
    def __init__(self, lang="auto"):
        self.lang, self.ws = lang, None
        self._local = None
        if vtoken is None:
            from .asr_local import LocalSession
            self._local = LocalSession(lang)

    async def open(self):
        if self._local:
            return await self._local.open()
        self.ws = await websockets.connect(URL, max_size=None)
        await self.ws.send(json.dumps({"t": "start", "token": vtoken.mint(), "lang": self.lang, "voice": "default", "v": 1}))
        while True:
            m = json.loads(await asyncio.wait_for(self.ws.recv(), 300))
            if m["t"] == "ready": return m
            if m["t"] in ("error", "closed"): raise RuntimeError(f"asr {m}")

    async def transcribe(self, pcm, timeout=180):
        """pcm float32 16k. Returns dict(text,lang,conf,dur_ms) or dict(discarded=reason)."""
        if self._local:
            return await self._local.transcribe(pcm, timeout)
        x = (np.clip(pcm, -1, 1) * 32767).astype("<i2")
        x = np.concatenate([x, np.zeros(16000 * 2, "<i2")])
        for i in range(0, len(x), 320): await self.ws.send(x[i:i + 320].tobytes())
        end = asyncio.get_event_loop().time() + timeout
        while True:
            m = json.loads(await asyncio.wait_for(self.ws.recv(), max(1, end - asyncio.get_event_loop().time())))
            if m["t"] == "final": return {k: m.get(k) for k in ("text", "lang", "conf", "dur_ms")}
            if m["t"] == "discarded": return {"discarded": m.get("reason")}
            if m["t"] in ("error", "closed"): raise RuntimeError(f"asr {m}")

    async def close(self):
        if self._local:
            await self._local.close()
        elif self.ws:
            await self.ws.close()
