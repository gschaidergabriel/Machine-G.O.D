"""Mechanical acceptance checks for the video-pipeline improvements. usage: improve.py NAME"""
import sys, os, subprocess, tempfile, re
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pipeline as P
g = sys.argv[1]
def sh(*a): return subprocess.run(a, capture_output=True, text=True)
if g == "failloud":
    P.ask_pool = lambda *a, **k: ("", "boom")
    try:
        P.make_plan({"id": "t"} if False else type("J", (), {"id": "t", "emit": lambda *a, **k: None})(), "x. y. z.", "explainer", 30, "af_heart")
        print("NO_RAISE")
    except P.PlanError as e:
        print("FAILLOUD_OK", str(e)[:60])
elif g == "wps":
    assert 3.0 <= P.WPS <= 3.6, P.WPS
    for st in ("interdimensional", "explainer", "noir", "trailer"):
        assert 2.3 <= P.wps(st) <= 3.8, st  # measured per style (3.6/2.9/2.5/2.7), one global constant was wrong
        assert str(P.target_words(st, 60)) in P.pool_prompt("x", st, 60), st
    plan = {"style": "noir", "beats": [{"vo": " ".join(["w"] * 25)}]}
    assert abs(P.est_seconds(plan) - 10.55) < 1.0, P.est_seconds(plan)
    print("WPS_OK")
elif g == "longform":
    import longform as L
    ch = L.split_chapters(1200, 240)
    assert sum(ch) == 1200 and max(ch) <= 240 and len(ch) >= 5 and min(ch) >= 60, ch
    d = tempfile.mkdtemp(); fs = []
    for i in range(2):
        f = f"{d}/c{i}.mp4"; fs.append(f)
        sh("ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=320x180:d=2:r=25", "-f", "lavfi", "-i", "sine=d=2", "-shortest", "-pix_fmt", "yuv420p", "-c:a", "aac", f)
    out = f"{d}/o.mp4"; L.join(fs, out)
    print("LONGFORM_OK" if abs(P.dur(out) - 4.0) < 0.4 else "BAD_DUR %s" % P.dur(out))
elif g == "loud":
    d = tempfile.mkdtemp(); i = f"{d}/q.wav"; o = f"{d}/n.wav"
    sh("ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=f=300:d=6", "-af", "volume=-30dB", i)
    P.normalize_loudness(i, o)
    r = sh("ffmpeg", "-i", o, "-af", "ebur128", "-f", "null", "-"); m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    v = float(m[-1]); print("LOUD_OK" if -18 <= v <= -14 else f"BAD_LUFS {v}")
elif g == "cap":
    import studio, inspect
    s = inspect.getsource(studio)
    print("CAP_OK" if not re.search(r"min\(\s*600|600\)", s) or "3600" in s else "CAP_600")
