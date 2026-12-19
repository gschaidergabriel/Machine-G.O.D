import importlib.util, os, sys, numpy as np
H=os.path.expanduser("~/mgd-sprache-wt/guest/opt/mgd/voice/speechgate.py")
sp=importlib.util.spec_from_file_location("g",H); g=importlib.util.module_from_spec(sp); sp.loader.exec_module(g)
sr=16000; rng=np.random.default_rng(1); fails=0
def pcm(x): return (np.clip(x,-1,1)*32767).astype("<i2").tobytes()
def t(n): return np.arange(int(sr*n))/sr
def vowel(f0,d):  # harmonic source with formant-ish shaping, vibrato
    x=sum(np.sin(2*np.pi*f0*k*t(d)+0.0)/k for k in range(1,12)); return 0.3*x/np.abs(x).max()*np.hanning(len(x))**0.3
def check(name,x,want,lab=None):
    global fails; r=g.acoustic(pcm(x),sr); ok=r["speech"]==want and (lab is None or r["label"]==lab)
    print("PASS" if ok else "FAIL",name,r); fails+=0 if ok else 1
sp_=np.concatenate([vowel(120,.3),np.zeros(int(sr*.05)),vowel(140,.4),vowel(110,.3)])
check("speech vowels",sp_,True)
check("speech quiet",sp_*0.08,True)
burst=rng.standard_normal(int(sr*.25))*np.exp(-t(.25)*14)*0.5
check("cough burst",np.concatenate([np.zeros(2000),burst,np.zeros(2000)]),False)
check("throat clear",np.concatenate([burst,np.zeros(1500),burst*0.7,np.zeros(1500),burst*0.5]),False)
check("breath noise",rng.standard_normal(int(sr*1.2))*0.02*np.hanning(int(sr*1.2)),False)
check("silence",np.zeros(sr),False)
ok,_=g.transcript_ok("Untertitel der Amara.org-Community"); print("PASS" if not ok else "FAIL","hallu"); fails+=ok
ok,_=g.transcript_ok("Wie spät ist es?"); print("PASS" if ok else "FAIL","normal text"); fails+=not ok
ok,_=g.transcript_ok("ja ja ja ja ja ja ja ja ja ja"); print("PASS" if not ok else "FAIL","loop"); fails+=ok
print("VOICE-GATE-PASS" if not fails else "VOICE-GATE-FAIL %d"%fails); sys.exit(bool(fails))
