# Kokoro TTS for the studio (runs in sp2 tts_venv). Usage: tts_worker.py job.json
# job: {voice, speed, fx, lexicon, outdir, items:[{id,text}]} -> outdir/<id>.wav (+FX, 44.1k) and <id>.json phrases
import json, sys, re, subprocess, wave, numpy as np, sherpa_onnx
J = json.load(open(sys.argv[1]))
import os
K = os.environ.get("KOKORO_DIR") or os.path.expanduser("~/omega-chat/vendor/kokoro-multi-lang-v1_0/")
NAMES = "af_alloy,af_aoede,af_bella,af_heart,af_jessica,af_kore,af_nicole,af_nova,af_river,af_sarah,af_sky,am_adam,am_echo,am_eric,am_fenrir,am_liam,am_michael,am_onyx,am_puck,am_santa,bf_alice,bf_emma,bf_isabella,bf_lily,bm_daniel,bm_fable,bm_george,bm_lewis".split(",")
cfg = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(kokoro=sherpa_onnx.OfflineTtsKokoroModelConfig(
    model=K+"model.onnx", voices=K+"voices.bin", tokens=K+"tokens.txt", data_dir=K+"espeak-ng-data", dict_dir=K+"dict",
    lexicon=J["lexicon"], lang="en-us"), num_threads=4, provider="cpu"))
tts = sherpa_onnx.OfflineTts(cfg); sid = NAMES.index(J["voice"]); spd = float(J.get("speed", 1.0))

def caption_parts(s, maxc=42):
    # split a sentence into caption-sized parts at commas / spaces (timing is spread by characters)
    words, out, cur = s.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > maxc: out.append(cur); cur = w
        else: cur = (cur + " " + w).strip()
    if cur: out.append(cur)
    return out

for it in J["items"]:
    sents = [x for x in re.split(r"(?<=[.?!])\s+", it["text"].strip()) if x]
    buf, tim, pos, sr = [], [], 0, 24000
    for s in sents:  # sentence-level synthesis: natural prosody, no word seams
        a = tts.generate(s, sid=sid, speed=spd); sr = a.sample_rate; x = np.array(a.samples, dtype=np.float32)
        nz = np.nonzero(np.abs(x) > 0.006)[0]
        if len(nz): x = x[max(0, nz[0]-int(.03*sr)):nz[-1]+int(.09*sr)]
        parts = caption_parts(s); tot = sum(len(p) for p in parts) or 1; t = pos/sr; L = len(x)/sr
        for p in parts:
            d = L*len(p)/tot; tim.append([round(t, 3), round(t+d, 3), p]); t += d
        buf.append(x); pos += len(x); g = np.zeros(int(0.26*sr), np.float32); buf.append(g); pos += len(g)
    x = np.concatenate(buf[:-1]) if buf else np.zeros(sr//2, np.float32)
    raw = f"{J['outdir']}/{it['id']}_raw.wav"
    with wave.open(raw, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((np.clip(x, -1, 1)*32767).astype("<i2").tobytes())
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", raw, "-af", J["fx"], "-ar", "44100", "-ac", "1", f"{J['outdir']}/{it['id']}.wav"], check=True)
    json.dump(tim, open(f"{J['outdir']}/{it['id']}.json", "w"))
    print(json.dumps({"id": it["id"], "sec": round(len(x)/sr, 3), "phrases": len(tim)}), flush=True)
