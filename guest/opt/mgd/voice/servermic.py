"""Server-side microphone for the live voice, for when the browser denies getUserMedia ("permission denied").
arecord (ALSA/PipeWire default source) -> time-based energy VAD -> utterances as 16 kHz mono int16 PCM. Off by default; the server starts it only on the owner's click.
The same VAD constants as page.html: 600 ms noise calibration, threshold max(0.003, 2.2 x floor) to start and 1.5 x floor to stay inside (this laptop mic has a noisy floor, about 0.03), 120 ms of speech starts, 500 ms of silence ends, >= 400 ms kept, 300 ms pre-roll.
"""
import os, re
import subprocess
import threading
import time

import numpy as np

RATE = 16000
CHUNK = 640  # bytes = 320 samples = 20 ms
def _mic_device():
    """The microphone chosen in the Desk page Geraete ($MGD_HOME/voice_mic, e.g. plughw:1,0); the system default if none."""
    try:
        d = open(os.path.join(os.environ.get("MGD_HOME", os.path.expanduser("~/mgd")), "voice_mic")).read().strip()
        return d if re.match(r"^plughw:\d+,\d+$", d) else "default"
    except OSError:
        return "default"


ARECORD = ["arecord", "-q", "-D", "default", "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-t", "raw"]


class Segmenter:
    def __init__(self, rate=RATE):
        self.rate = rate
        self.reset()
        self.floor, self.calib = 0.0, 0.0

    def reset(self):
        self.pre, self.pre_ms, self.buf = [], 0.0, []
        self.inside, self.speech_ms, self.silence_ms = False, 0.0, 0.0

    def feed(self, pcm):
        """One chunk of int16 bytes in; the finished utterance (int16 bytes) out when speech has ended, else None."""
        x = np.frombuffer(pcm, "<i2").astype(np.float32) / 32768.0
        if not len(x):
            return None
        ms, rms = len(x) * 1000.0 / self.rate, float(np.sqrt(np.mean(x * x)))
        if self.calib < 600:
            self.floor, self.calib = 0.5 * self.floor + 0.5 * rms, self.calib + ms
            return None
        speech = rms > max(0.0015, (1.5 if self.inside else 2.2) * self.floor)   # hysteresis: easier to stay in speech than to start it
        if not self.inside:
            self.pre.append(pcm)
            self.pre_ms += ms
            while self.pre_ms > 300 and len(self.pre) > 1:
                self.pre_ms -= len(self.pre.pop(0)) / 2 * 1000.0 / self.rate
            if rms < 2.0 * self.floor:   # only clear background counts as noise (quiet bits of speech must not raise the floor)
                self.floor += (0.05 if rms < self.floor else 0.002) * (rms - self.floor)   # falls fast, rises slowly: a long sentence must not raise its own threshold
            self.speech_ms = self.speech_ms + ms if speech else 0.0
            if self.speech_ms >= 120:
                self.inside, self.buf, self.pre, self.pre_ms, self.silence_ms = True, list(self.pre), [], 0.0, 0.0
            return None
        self.buf.append(pcm)
        self.silence_ms = 0.0 if speech else self.silence_ms + ms
        if self.silence_ms < 500:
            return None
        total = sum(len(b) for b in self.buf) / 2 * 1000.0 / self.rate - self.silence_ms
        keep = len(b"".join(self.buf)) - max(0, int((self.silence_ms - 200) * self.rate / 1000)) * 2   # keep 200 ms of the trailing silence
        out = b"".join(self.buf)[:keep] if total >= 400 else None
        self.reset()
        return out


class ServerMic:
    def __init__(self, on_utterance, cmd=None):
        self.on_utterance, self.cmd = on_utterance, cmd or [(_mic_device() if a == 'default' and ARECORD[i - 1] == '-D' else a) for i, a in enumerate(ARECORD)]
        self.running, self.mute_until, self.proc, self.thread = False, 0.0, None, None

    def mute(self, seconds):
        """Ignore the microphone for a while (the machine's own reply is playing; there is no echo cancellation here)."""
        self.mute_until = max(self.mute_until, time.time() + seconds)

    def start(self):
        if self.running:
            return
        self.running = True
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def stop(self):
        self.running = False
        if self.proc:
            try:
                self.proc.terminate()
            except OSError:
                pass

    def _loop(self):
        seg = Segmenter()
        while self.running:
            try:
                self.proc = subprocess.Popen(self.cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                while self.running:
                    chunk = self.proc.stdout.read(CHUNK)
                    if len(chunk) < CHUNK:
                        break
                    if time.time() < self.mute_until:
                        seg.reset()
                        continue
                    utt = seg.feed(chunk)
                    if utt:
                        try:
                            self.on_utterance(utt)
                        except Exception as e:
                            print("servermic utterance failed:", type(e).__name__, str(e)[:80], flush=True)
                        seg.reset()
                        self.mute_until = max(self.mute_until, time.time() + 0.3)
            except OSError as e:
                print("servermic arecord failed:", e, flush=True)
            finally:
                if self.proc:
                    try:
                        self.proc.terminate()
                    except OSError:
                        pass
            if self.running:
                time.sleep(2.0)  # arecord ended (device busy or unplugged): try again
