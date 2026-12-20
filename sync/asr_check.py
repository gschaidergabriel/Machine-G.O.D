# run with ~/omega-voice/venv/bin/python: asr_check.py video.mp4 "normalized script text" -> JSON {recall, eh, repeats}
# Speech QC for the video pipeline: transcribes the finished video and compares it with the script (short12: kokoro said "Eh." for FTX/DAOs/24/7).
import json, re, subprocess, sys, tempfile
v, script = sys.argv[1], sys.argv[2]; w = tempfile.mktemp(suffix=".wav")
subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", v, "-vn", "-ac", "1", "-ar", "16000", w], check=True)
o = subprocess.run(["/opt/whisper/bin/whisper-cli", "-m", "/opt/whisper/models/ggml-small.bin", "-l", "en", "-t", "4", "-nt", "-np", "-f", w], capture_output=True, text=True, check=True).stdout
heard = re.findall(r"[a-z']+", o.lower()); want = re.findall(r"[a-z']+", script.lower())
rec = sum(1 for x in want if x in set(heard)) / max(len(want), 1)
rep = sum(1 for a, b in zip(heard, heard[1:]) if a == b and a not in ("that", "had"))
print(json.dumps({"recall": round(rec, 2), "eh": sum(1 for x in heard if x in ("eh", "uh", "um", "ah")), "repeats": rep}))
