#!/usr/bin/env python3
"""ASR subprocess: loads faster-whisper once, reads length-framed PCM from stdin, writes JSON line to stdout."""
import os, sys, struct, json
import numpy as np

os.nice(15)

MODEL_NAME = os.environ.get("RETINA_SELF_ASR_MODEL", "small")
DOWNLOAD_ROOT = os.environ.get("RETINA_SELF_ASR_DOWNLOAD_ROOT")
DEVICE = "cpu"
COMPUTE_TYPE = "int8"

from faster_whisper import WhisperModel

model = WhisperModel(
    MODEL_NAME,
    device=DEVICE,
    compute_type=COMPUTE_TYPE,
    download_root=DOWNLOAD_ROOT,
)

def read_frame():
    hdr = sys.stdin.buffer.read(4)
    if not hdr:
        return None
    (length,) = struct.unpack("<I", hdr)
    data = sys.stdin.buffer.read(length)
    if len(data) != length:
        return None
    return data

def main():
    while True:
        pcm_bytes = read_frame()
        if pcm_bytes is None:
            break
        pcm = np.frombuffer(pcm_bytes, dtype="<i2").astype(np.float32) / 32767.0
        segments, info = model.transcribe(pcm, vad_filter=True, language=None)
        text = "".join(s.text for s in segments).strip()
        if not text:
            print(json.dumps({"discarded": "no_speech"}), flush=True)
            continue
        lang = info.language
        conf = info.language_probability
        if conf < 0.5:
            print(json.dumps({"discarded": "low_conf"}), flush=True)
            continue
        dur_ms = int((pcm.shape[0] / 16000) * 1000)
        print(json.dumps({"text": text, "lang": lang, "conf": conf, "dur_ms": dur_ms}), flush=True)

if __name__ == "__main__":
    main()
