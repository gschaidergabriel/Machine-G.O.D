"""Machine God live voice core (U1). Stdlib only; Silero/faster-whisper optional lazy imports."""
import os
import struct
import time


class VoiceBlocked(Exception):
    """Raised when voice is blocked by the flag file."""
    pass


class EnergyVad:
    """Energy-based VAD. Returns True if frame RMS exceeds threshold."""

    def __init__(self, rms_threshold=1400):
        self.rms_threshold = rms_threshold

    def __call__(self, frame_bytes: bytes) -> bool:
        if len(frame_bytes) % 2 != 0:
            frame_bytes = frame_bytes[:-1]  # drop trailing byte to make even
        n = len(frame_bytes) // 2
        if n == 0:
            return False
        samples = struct.unpack("<%dh" % n, frame_bytes)
        # compute RMS
        sum_sq = 0
        for s in samples:
            sum_sq += s * s
        rms = int((sum_sq / n) ** 0.5)
        return rms >= self.rms_threshold


class Segmenter:
    """Segments audio into speech turns with barge-in detection."""

    def __init__(
        self,
        vad,
        frame_ms=20,
        sr=16000,
        start_ms=60,
        end_silence_ms=700,
        barge_in_ms=220,
    ):
        self.vad = vad
        self.frame_ms = frame_ms
        self.sr = sr
        self.start_frames = max(1, start_ms // frame_ms)
        self.end_silence_frames = max(1, end_silence_ms // frame_ms)
        self.barge_in_frames = max(1, barge_in_ms // frame_ms)

        self._t_ms = 0
        self._in_speech = False
        self._speech_frames = 0
        self._silence_frames = 0
        self._playing = False
        self._barge_in_armed = False
        self._barge_in_speech_frames = 0

    @property
    def playing(self):
        return self._playing

    @playing.setter
    def playing(self, value):
        self._playing = value
        if value:
            self._barge_in_armed = True
            self._barge_in_speech_frames = 0

    def feed(self, frame_bytes: bytes):
        """Process one frame, return list of events."""
        events = []
        is_speech = self.vad(frame_bytes)

        if self._playing:
            # Barge-in mode: ignore short bursts, trigger on sustained speech
            if is_speech:
                self._barge_in_speech_frames += 1
                if self._barge_in_armed and self._barge_in_speech_frames >= self.barge_in_frames:
                    events.append({"type": "barge_in", "t_ms": self._t_ms})
                    self._barge_in_armed = False  # only one barge_in per playing session
            else:
                self._barge_in_speech_frames = 0
        else:
            # Normal segmentation
            if is_speech:
                self._speech_frames += 1
                self._silence_frames = 0
                if not self._in_speech and self._speech_frames >= self.start_frames:
                    self._in_speech = True
                    # speech_start at the onset frame (first speech frame of the run)
                    onset_t = self._t_ms - (self._speech_frames - 1) * self.frame_ms
                    events.append({"type": "speech_start", "t_ms": onset_t})
            else:
                if self._in_speech:
                    self._silence_frames += 1
                    if self._silence_frames >= self.end_silence_frames:
                        # speech_end at the END of the frame that completes the silence duration
                        end_t = self._t_ms + self.frame_ms
                        events.append({"type": "speech_end", "t_ms": end_t})
                        self._in_speech = False
                        self._speech_frames = 0
                        self._silence_frames = 0
                else:
                    self._speech_frames = 0
                    self._silence_frames = 0

        self._t_ms += self.frame_ms
        return events


class Core:
    """Core voice pipeline: device, segmenter, event handling, block switch."""

    def __init__(self, device_factory, player, on_event, flag_path):
        self._device_factory = device_factory
        self._player = player
        self._on_event = on_event
        self._flag_path = flag_path
        self._device = None
        self._opened = False
        self.seg = None

    @property
    def opened(self):
        return self._opened

    def start(self):
        if self._device is not None:
            self.stop()
    if os.path.exists(self._flag_path):
        raise VoiceBlocked("voice blocked by flag")
        self._device = self._device_factory()
        self._opened = True
        self.seg = Segmenter(EnergyVad())

    def stop(self):
        if self._device is not None:
            self._device.close()
            self._device = None
        self._opened = False

    def feed(self, frame_bytes: bytes):
        if not self._opened or self.seg is None:
            return
        if len(frame_bytes) % 2 != 0:
            frame_bytes = frame_bytes[:-1]  # drop trailing byte
        events = self.seg.feed(frame_bytes)
        for ev in events:
            self._on_event(ev)
            if ev["type"] == "barge_in":
                self._player.mute()
        # Check block flag while running
        if os.path.exists(self._flag_path):
            self.stop()


def set_block(flag_path: str, blocked: bool, actor: str):
    """Set or clear the voice block flag. Only owner_gui or owner_chat may change it."""
    if actor not in ("owner_gui", "owner_chat"):
        raise PermissionError("only owner may change voice block")
    if blocked:
        # Ensure parent directory exists
        os.makedirs(os.path.dirname(flag_path), exist_ok=True)
        # Create flag file
        with open(flag_path, "w") as f:
            f.write("1\n")
    else:
        # Remove flag file if it exists
        try:
            os.remove(flag_path)
        except FileNotFoundError:
            pass