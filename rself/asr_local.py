"""Local ASR session using a subprocess with faster-whisper."""
import asyncio, json, os, subprocess, sys, struct
import numpy as np

ASR_PY = os.environ.get("RETINA_SELF_ASR_PY", os.path.expanduser("~/.local/share/rself-asr-venv/bin/python"))

def _get_proc_script():
    return os.environ.get("RETINA_SELF_ASR_PROC", os.path.join(os.path.dirname(__file__), "asr_proc.py"))

class LocalSession:
    def __init__(self, lang="auto"):
        self.lang = lang
        self.proc = None
        self._lock = asyncio.Lock()

    async def _ensure_proc(self):
        async with self._lock:
            if self.proc is None or self.proc.poll() is not None:
                self.proc = await asyncio.to_thread(self._spawn_proc)

    def _spawn_proc(self):
        proc = subprocess.Popen(
            [ASR_PY, _get_proc_script()],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
        )
        return proc

    async def open(self):
        await self._ensure_proc()
        return {"t": "ready"}

    async def transcribe(self, pcm, timeout=180):
        await self._ensure_proc()
        pcm_bytes = (np.clip(pcm, -1, 1) * 32767).astype("<i2").tobytes()
        length = struct.pack("<I", len(pcm_bytes))
        return await asyncio.wait_for(
            asyncio.to_thread(self._transcribe_sync, length + pcm_bytes),
            timeout=timeout,
        )

    def _transcribe_sync(self, payload):
        max_retries = 2
        for attempt in range(max_retries):
            try:
                self.proc.stdin.write(payload)
                self.proc.stdin.flush()
                line = self.proc.stdout.readline()
                if not line:
                    if attempt == 0:
                        self.proc = self._spawn_proc()
                        continue
                    return {"discarded": "proc_dead"}
                return json.loads(line.decode().strip())
            except (BrokenPipeError, OSError):
                if attempt == 0:
                    self.proc = self._spawn_proc()
                    continue
                return {"discarded": "proc_error"}
        return {"discarded": "proc_dead"}

    async def close(self):
        async with self._lock:
            if self.proc:
                self.proc.kill()
                self.proc.wait()
                self.proc = None
