# Idle-machine latency bench for the live voice pieces (Piper medium, WORLD, faster-whisper small, Silero VAD).
# Run in a quiet window: ~/omega-voice/venv/bin/python tests/voice_bench.py   (prints JSON; compare with docs/VOICE-DESIGN.md section 3)
# Paths are this laptop's; cpu_s is process CPU time, wall_s is elapsed time.
import time, json, os, wave, numpy as np
R={}
def cpu(f):
    c0=time.process_time(); w0=time.perf_counter(); r=f(); return r, round(time.process_time()-c0,3), round(time.perf_counter()-w0,3)
from piper import PiperVoice
v=PiperVoice.load(os.path.expanduser("~/entityos-stage/voice/models/piper-de_DE-thorsten_emotional-medium/de_DE-thorsten_emotional-medium.onnx"))
list(v.synthesize("Hallo."))
s="Wenn du mich unterbrichst, höre ich sofort auf zu sprechen und warte, bis du fertig bist. Danach antworte ich dir in kurzen Sätzen."
ch,c,w=cpu(lambda: list(v.synthesize(s)))
a=np.concatenate([x.audio_int16_array for x in ch]); sr=ch[0].sample_rate; dur=len(a)/sr
R["piper_medium"]=dict(audio_s=round(dur,2),cpu_s=c,wall_s=w,cpu_rtf=round(c/dur,2),wall_rtf=round(w/dur,2))
import pyworld as pw
x=a.astype(np.float64)/32768
def world():
    f0,t=pw.dio(x,sr,frame_period=5.0); f0=pw.stonemask(x,f0,t,sr); sp=pw.cheaptrick(x,f0,t,sr); ap=pw.d4c(x,f0,t,sr); return pw.synthesize(f0*1.2,sp,ap,sr,5.0)
_,c,w=cpu(world); R["world"]=dict(audio_s=round(dur,2),cpu_s=c,wall_s=w,cpu_rtf=round(c/dur,2),wall_rtf=round(w/dur,2))
idx=np.arange(0,len(x)-1,sr/16000.0); x16=np.interp(idx,np.arange(len(x)),x).astype(np.float32)
from faster_whisper import WhisperModel
m=WhisperModel("small",device="cpu",compute_type="int8",cpu_threads=4,local_files_only=True)
list(m.transcribe(x16,language="de",beam_size=1)[0])
def tr(): sg,_=m.transcribe(x16,language="de",beam_size=1); return " ".join(g.text for g in sg)
t,c,w=cpu(tr); R["whisper_small_int8_4thr"]=dict(audio_s=round(len(x16)/16000,2),cpu_s=c,wall_s=w,cpu_rtf=round(c/(len(x16)/16000),2),wall_rtf=round(w/(len(x16)/16000),2),text=t[:80])
from faster_whisper.vad import get_speech_timestamps, VadOptions
_,c,w=cpu(lambda: get_speech_timestamps(x16,VadOptions())); R["silero_vad"]=dict(audio_s=round(len(x16)/16000,2),cpu_s=c,wall_s=w)
R["loadavg"]=os.getloadavg(); print(json.dumps(R,indent=1,ensure_ascii=False))
