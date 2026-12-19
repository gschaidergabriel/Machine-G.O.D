# /audio: procedural sound effects and music (ffmpeg only, original = free to use, license cc0) stored in ~/mgd/outbox/assets/audio with INVENTORY.json entries.
# call({"cmd":"sfx","kind":"whoosh|hit|glitch|riser|beep|alarm|pop|boom|sparkle|buzz|click|stinger"}) | {"cmd":"music","style":"dark-drone|cyber-pulse|comic-bounce|epic-trailer|news-staccato|tense-ticking","secs":60,"bpm":110,"key":55,"seed":1} | {"cmd":"list"}
import hashlib, json, subprocess
from pathlib import Path
A = Path("/home/immortal369/mgd/outbox/assets/audio"); INV = A.parent / "INVENTORY.json"
R = "exp(-{d}*mod(t,{p}))"
SFX = {  # name: (aevalsrc expression, seconds, optional extra filter)
 "whoosh": ("random(0)*sin(PI*t/0.7)", 0.7, "bandpass=f=1800:w=1.5,volume=2.5"),
 "hit": ("sin(2*PI*52*t)*exp(-7*t)+0.35*random(0)*exp(-40*t)", 0.8, "volume=1.8"),
 "boom": ("sin(2*PI*(40+30*exp(-4*t))*t)*exp(-3*t)+0.25*random(0)*exp(-8*t)", 1.6, "lowpass=f=300,volume=2.2"),
 "glitch": ("sgn(sin(2*PI*(180+900*random(1))*t))*0.25*lt(mod(t,0.07),0.035)", 0.5, ""),
 "riser": ("sin(2*PI*(200*t+300*t*t))*t/2.2+0.15*random(0)*t/2.2", 2.2, "volume=0.7"),
 "beep": ("sin(2*PI*1000*t)*0.4*lt(mod(t,0.2),0.1)", 0.6, ""),
 "alarm": ("sin(2*PI*(700+300*sgn(sin(2*PI*2*t)))*t)*0.4", 1.5, ""),
 "pop": ("sin(2*PI*(300+900*exp(-60*t))*t)*exp(-25*t)", 0.25, "volume=2"),
 "click": ("random(0)*exp(-300*t)", 0.1, "highpass=f=1500,volume=2"),
 "sparkle": ("0.3*(sin(2*PI*1568*t)*lt(t,0.1)+sin(2*PI*2093*t)*gt(t,0.1)*lt(t,0.2)+sin(2*PI*2637*t)*gt(t,0.2)*lt(t,0.3))*exp(-4*t)", 0.7, ""),
 "buzz": ("sgn(sin(2*PI*110*t))*0.3*(0.6+0.4*sin(2*PI*30*t))", 0.8, "lowpass=f=1200"),
 "stinger": ("(sin(2*PI*65.4*t)+sin(2*PI*98*t)+sin(2*PI*130.8*t))*0.25*exp(-2.5*t)+0.3*random(0)*exp(-20*t)", 2.0, "volume=1.6"),
}
def _bpm_env(bpm, d): return "exp(-%s*mod(t,%s))" % (d, round(60.0 / bpm, 4))
def music_expr(style, bpm, key):
    k, e = float(key), _bpm_env(bpm, 9)
    if style == "cyber-pulse": return "0.55*sin(2*PI*%s*t)*%s+0.12*sgn(sin(2*PI*%s*t))*(0.5+0.5*sin(2*PI*%s*t))+0.05*random(0)*%s" % (k, e, k, bpm / 60.0 * 2, _bpm_env(bpm * 2, 40))
    if style == "comic-bounce": return "0.22*sin(2*PI*%s*t)*%s+0.18*sin(2*PI*%s*t)*%s" % (k * 4, _bpm_env(bpm * 2, 7), k * 6, _bpm_env(bpm * 3, 9))
    if style == "epic-trailer": return "0.6*sin(2*PI*%s*t)*%s+0.12*sin(2*PI*%s*t)+0.12*sin(2*PI*%s*t)" % (k, _bpm_env(bpm / 2, 3), k * 1.5, k * 2)
    if style == "news-staccato": return "0.25*sgn(sin(2*PI*%s*t))*%s+0.2*sin(2*PI*%s*t)*%s" % (k * 4, _bpm_env(bpm * 2, 14), k * 6, _bpm_env(bpm, 10))
    if style == "tense-ticking": return "0.3*random(0)*%s+0.18*sin(2*PI*%s*t)*(0.7+0.3*sin(2*PI*0.2*t))+0.15*sin(2*PI*%s*t)" % (_bpm_env(bpm * 2, 80), k, k * 1.5)
    return "0.18*sin(2*PI*%s*t+sin(2*PI*0.1*t))+0.15*sin(2*PI*%s*t)+0.12*sin(2*PI*%s*t)*(0.7+0.3*sin(2*PI*0.05*t))" % (k, k * 1.5, k * 2)  # dark-drone
def _reg(path, title, kind_q):
    inv = json.loads(INV.read_text()) if INV.exists() else []; sha = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    item = {"kind": "audio", "id": "gen-" + Path(path).stem, "title": title, "license": "cc0", "creator": "generated procedurally by Machine God host (ffmpeg aevalsrc)", "source_url": "local", "url": "", "path": str(path), "sha256": sha, "q": kind_q}
    INV.write_text(json.dumps([i for i in inv if i["id"] != item["id"]] + [item], indent=1)); return item
def _run(expr, secs, af, out):
    A.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "aevalsrc='%s':s=44100:d=%s" % (expr, secs), "-af", af, "-ac", "2", str(out)], capture_output=True, text=True, timeout=300)
    return r.returncode == 0 and Path(out).is_file(), r.stderr[-200:]
def call(b):
    cmd = b.get("cmd")
    if cmd == "list": return {"ok": True, "sfx": sorted(SFX), "music_styles": ["dark-drone", "cyber-pulse", "comic-bounce", "epic-trailer", "news-staccato", "tense-ticking"], "stored": [i["title"] + " | " + i["path"] for i in (json.loads(INV.read_text()) if INV.exists() else []) if i["kind"] == "audio"]}
    if cmd == "sfx":
        kind = str(b.get("kind", ""))
        if kind not in SFX: return {"ok": False, "reason": "kind one of %s" % sorted(SFX)}
        ex, d, af = SFX[kind]; out = A / "sfx" / (kind + ".wav"); (A / "sfx").mkdir(parents=True, exist_ok=True)
        ok, err = _run(ex, d, af or "anull", out)
        return {"ok": True, "item": _reg(out, "sfx " + kind, "sound effect " + kind)} if ok else {"ok": False, "reason": err}
    if cmd == "music":
        style = str(b.get("style", "dark-drone")); secs = min(max(int(b.get("secs", 60)), 10), 300); bpm = min(max(int(b.get("bpm", 100)), 50), 200); key = float(b.get("key", 55)); seed = int(b.get("seed", 1))
        out = A / ("music-%s-%d-%d-%s.mp3" % (style, bpm, int(key), seed)); ex = music_expr(style, bpm, key)
        ok, err = _run(ex, secs, "lowpass=f=5000,aecho=0.8:0.7:500|900:0.3|0.2,volume=1.8,afade=t=in:d=2,afade=t=out:st=%d:d=3" % (secs - 3), out)
        return {"ok": True, "item": _reg(out, "music %s ambient cinematic loop %d bpm" % (style, bpm), "music " + style)} if ok else {"ok": False, "reason": err}
    return {"ok": False, "reason": "cmd sfx|music|list"}
if __name__ == "__main__": import sys; print(json.dumps(call(json.loads(sys.argv[1]))))
