"""Two separate capture channels (pipewire/pulse via ffmpeg, raw PCM through a pipe, RAM only) + an energy VAD segmenter."""
import subprocess, threading, queue, time, select, os
import numpy as np
from . import common

SR = 16000
FR = 480                                   # 30 ms
SOURCES = {"mic": "@DEFAULT_SOURCE@", "system": "@DEFAULT_MONITOR@"}   # system = what the desktop plays

class Channel(threading.Thread):
    """Reads a source, emits finished utterances (float32 pcm) to `out` as (source, t_start, pcm).
    Reads whatever is available in big chunks (a loaded machine starves per-frame reads and the pipe overruns);
    a pulse monitor sends nothing while nothing plays, so a silent pipe closes an open utterance."""
    def __init__(self, source, out, end_ms=700, min_ms=500, max_s=20):
        super().__init__(daemon=True, name=f"ch-{source}")
        self.source, self.out, self.end_ms, self.min_ms, self.max_s = source, out, end_ms, min_ms, max_s
        self.stop_ev = threading.Event(); self.level = 0.0; self.floor = 0.003; self.proc = None
        self.speech_on = False; self.thr = 0.006; self._ok_t = 0; self._ok = (False, "")

    def _spawn(self):
        cmd = ["nice", "-n", "10", "ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "pulse", "-i", SOURCES[self.source],
               "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"]
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)

    def _active(self):
        if time.time() - self._ok_t > 1.0: self._ok, self._ok_t = common.active(), time.time()
        return self._ok[0]

    def run(self):
        buf, speech, t0, silent, pre, rest = [], False, 0, 0, [], b""
        last_data = time.time()
        while not self.stop_ev.is_set():
            if not self._active():
                if self.proc: self.proc.kill(); self.proc = None
                buf, speech, rest = [], False, b""
                time.sleep(1); continue
            if self.proc is None or self.proc.poll() is not None:
                try: self._spawn(); last_data = time.time()
                except Exception: time.sleep(5); continue
            if not select.select([self.proc.stdout], [], [], 0.3)[0]:
                if speech and time.time() - last_data >= max(self.end_ms, 1200) / 1000:
                    if len(buf) * 30 >= self.min_ms: self.out.put((self.source, t0, np.concatenate(buf)))
                    speech, buf = False, []; self.speech_on = False
                continue
            chunk = os.read(self.proc.stdout.fileno(), 65536)
            if not chunk: self.proc = None; time.sleep(1); continue
            last_data = time.time()
            rest += chunk
            n = len(rest) // (FR * 2)
            if n == 0: continue
            frames = np.frombuffer(rest[:n * FR * 2], np.int16).astype(np.float32).reshape(n, FR) / 32768
            rest = rest[n * FR * 2:]
            for f in frames:
                r = float(np.sqrt((f ** 2).mean())); self.level = r
                thr = self.thr = max(0.006, self.floor * 3)
                if not speech:
                    if r < thr: self.floor = 0.98 * self.floor + 0.02 * r
                    pre = (pre + [f])[-8:]
                    if r > thr: speech, silent, buf, t0 = True, 0, list(pre), time.time() - 0.24
                else:
                    buf.append(f)
                    silent = silent + 1 if r < thr * 0.7 else 0
                    dur = len(buf) * 0.03
                    if silent * 30 >= self.end_ms or dur >= self.max_s:
                        if dur * 1000 - silent * 30 >= self.min_ms: self.out.put((self.source, t0, np.concatenate(buf)))
                        speech, buf = False, []
                self.speech_on = speech
        if self.proc: self.proc.kill()
