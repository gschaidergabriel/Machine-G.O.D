# Voice cloning with Chatterbox (Resemble AI, MIT; outputs carry their Perth watermark).
# Runs in venv-clone, installed lazily by studio.py only when a job asks for cloning AND the consent box was ticked.
# Usage: clone_worker.py job.json  (same job format as tts_worker.py plus "ref": reference wav path)
import json, sys, re, subprocess, wave
import torch
from chatterbox.tts import ChatterboxTTS
J = json.load(open(sys.argv[1]))
model = ChatterboxTTS.from_pretrained(device="cuda" if torch.cuda.is_available() else "cpu")
def caption_parts(s, maxc=42):
    words, out, cur = s.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > maxc: out.append(cur); cur = w
        else: cur = (cur + " " + w).strip()
    if cur: out.append(cur)
    return out
for it in J["items"]:
    sents = [x for x in re.split(r"(?<=[.?!])\s+", it["text"].strip()) if x]
    chunks, tim, pos = [], [], 0.0
    for s in sents:
        w = model.generate(s, audio_prompt_path=J["ref"]); L = w.shape[-1]/model.sr
        parts = caption_parts(s); tot = sum(len(p) for p in parts) or 1; t = pos
        for p in parts:
            d = L*len(p)/tot; tim.append([round(t, 3), round(t+d, 3), p]); t += d
        chunks += [w, torch.zeros(1, int(0.26*model.sr))]; pos += L + 0.26
    raw = f"{J['outdir']}/{it['id']}_raw.wav"; x = torch.cat(chunks[:-1], dim=-1).squeeze(0).clamp(-1, 1).numpy()
    with wave.open(raw, "wb") as w:  # torchaudio.save needs torchcodec now; plain wave has no extra dependency
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(model.sr); w.writeframes((x * 32767).astype("<i2").tobytes())
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", raw, "-af", J["fx"], "-ar", "44100", "-ac", "1", f"{J['outdir']}/{it['id']}.wav"], check=True)
    json.dump(tim, open(f"{J['outdir']}/{it['id']}.json", "w"))
    print(json.dumps({"id": it["id"], "sec": round(pos-0.26, 3), "phrases": len(tim)}), flush=True)
