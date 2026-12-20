"""Acceptance checks for Hollywood-style soundscape. usage: sound.py NAME"""
import sys, os, re, subprocess, tempfile, hashlib
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
g = sys.argv[1]
def sh(*a): return subprocess.run(a, capture_output=True, text=True)
def dur(p): return float(sh("ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p).stdout)
def meanvol(p): return float(re.findall(r"mean_volume: (-?[\d.]+)", sh("ffmpeg", "-i", p, "-af", "volumedetect", "-f", "null", "-").stderr)[-1])
def centroid(p):
    r = sh("ffmpeg", "-i", p, "-af", "aspectralstats=measure=centroid,ametadata=print:file=-", "-f", "null", "-").stdout
    v = [float(x) for x in re.findall(r"centroid=([\d.]+)", r)]; return sum(v) / len(v)
if g == "beds":
    import soundscape as S
    names = ["rain", "wind", "city", "space", "forest", "ocean", "fire", "cave", "crowd", "desert", "tension"]
    assert set(names) <= set(S.AMBIENCE), sorted(S.AMBIENCE)
    d = tempfile.mkdtemp(); sig = set(); cen = {}
    for n in names:
        o = f"{d}/{n}.wav"; S.render_ambience(n, 7.0, o)
        assert abs(dur(o) - 7.0) < 0.15, (n, dur(o))
        m = meanvol(o); assert -45 < m < -8, (n, m)
        sig.add(hashlib.md5(open(o, "rb").read()).hexdigest()); cen[n] = centroid(o)
    assert len(sig) == len(names), "beds identical"
    assert cen["wind"] < cen["rain"], cen
    print("BEDS_OK")
elif g == "stingers":
    import soundscape as S
    need = ["impact", "boom", "braam", "swell", "stinger", "subdrop", "reverse_cymbal", "tick", "heartbeat", "glass"]
    assert set(need) <= set(S.CINEMA_SFX), sorted(S.CINEMA_SFX)
    d = tempfile.mkdtemp()
    for n in need:
        o = f"{d}/{n}.wav"; S.render_sfx(n, o); assert 0.2 < dur(o) < 8, (n, dur(o)); assert meanvol(o) > -50, n
    print("STINGERS_OK")
elif g == "schema":
    import pipeline as P
    plan = P.normalize({"title": "t", "beats": [{"vo": "a b c", "kind": "title", "heading": "H", "ambience": "rain", "sfx": "braam"},
                                                {"vo": "d e", "kind": "bullets", "heading": "H2", "ambience": "bogus", "sfx": "nope"}]}, "explainer", "af_heart")
    b = plan["beats"]
    assert b[0]["ambience"] == "rain" and b[0]["sfx"] == "braam" and b[1]["ambience"] == "none" and b[1]["sfx"] == "none", b
    p = P.pool_prompt("x", "explainer", 60); assert "ambience" in p and "braam" in p
    print("SCHEMA_OK")
elif g == "mix":
    import pipeline as P, tempfile, wave, struct
    d = tempfile.mkdtemp(); os.makedirs(f"{d}/voice")
    sh("ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=f=220:d=3", "-ac", "1", "-ar", "44100", f"{d}/voice/b0.wav")
    plan = {"style": "explainer", "beats": [{"id": "b0", "len": 4.0, "voice_sec": 3.0, "sfx": "braam", "cut": "hard", "ambience": "rain"},
                                           {"id": "b1", "len": 4.0, "voice_sec": 0, "sfx": "none", "cut": "fade", "ambience": "wind"}]}
    os.makedirs(f"{d}/voice", exist_ok=True); sh("cp", f"{d}/voice/b0.wav", f"{d}/voice/b1.wav")
    t = P.make_audio(plan, d)
    a = f"{d}/ambience.wav"; assert os.path.exists(a) and abs(dur(a) - t) < 0.3, "ambience.wav missing/wrong length"
    assert meanvol(a) > -45
    print("MIX_OK")
