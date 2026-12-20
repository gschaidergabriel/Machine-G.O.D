"""Multimedia studio: exact-size export, video from frames, validation, guest routing. Real ffmpeg (skipped when absent)."""
import base64, os, shutil, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.dirname(__file__))
import pytest
import mgd_mediahost as X
import mgd_imagehost as H
import mgd_image as G

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


def png(td, name, size="320x200", src="testsrc"):
    p = os.path.join(td, name)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "%s=s=%s" % (src, size), "-frames:v", "1", p], check=True)
    return p


def b64(p):
    return base64.b64encode(open(p, "rb").read()).decode()


def wait(jid):
    for _ in range(600):
        c, r = H.job(jid)
        if r["status"] != "running":
            return r
        time.sleep(0.1)
    raise AssertionError("job stuck")


def test_parse_size_even_presets_and_limits():
    assert X.parse_size({"w": 1001, "h": 333, "fit": "contain"}) == (1000, 332, "contain")
    assert X.parse_size({"preset": "4k"}, vid=True) == (3840, 2160, "cover")
    for bad, vid in (({"w": 9000, "h": 100}, False), ({"w": 5000, "h": 3000}, True), ({"w": 8, "h": 100}, False), ({"preset": "nope"}, False),
                     ({"w": "x", "h": 1}, False), ({"w": 100, "h": 100, "fit": "stretch"}, False)):
        with pytest.raises(ValueError):
            X.parse_size(bad, vid)


def test_plan_rejects_bad_video_requests():
    assert X.plan("video", {"frames_b64": []})[1]
    assert X.plan("video", {"frames_b64": ["AAAA"]})[1]
    assert X.plan("generate", {"prompt": "x"}) == (None, None)


@needs_ffmpeg
def test_export_exact_size_and_upscale_flag():
    with tempfile.TemporaryDirectory() as td:
        a = png(td, "a.png", "1024x1024")
        for (w, h, fit) in ((1500, 500, "contain"), (600, 1000, "cover"), (4000, 2000, "cover")):
            err, up = X.export_image(a, os.path.join(td, "o.png"), w, h, fit)
            assert err is None and X.probe_size(os.path.join(td, "o.png")) == (w, h)
            assert up == (w > 1024 or h > 1024)


@needs_ffmpeg
def test_video_job_exact_size_duration_and_codec():
    with tempfile.TemporaryDirectory() as td:
        a, b = png(td, "a.png", "512x512"), png(td, "b.png", "640x360", "smptebars")
        c, r = H.start("video", {"frames_b64": [b64(a), b64(b)], "size": {"w": 480, "h": 270}, "secs": 1, "fps": 24})
        assert c == 200, r
        out = wait(r["job"])
        assert out["status"] == "done" and out["mime"] == "video/mp4", out
        mp4 = os.path.join(td, "v.mp4")
        open(mp4, "wb").write(base64.b64decode(out["image_b64"]))
        info = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height,duration", "-of", "csv=p=0", mp4],
                              capture_output=True, text=True).stdout.strip().split(",")
        assert info[:3] == ["h264", "480", "270"] and 1.5 < float(info[3]) < 3.5, info


@needs_ffmpeg
def test_generate_with_size_resamples_result():
    with tempfile.TemporaryDirectory() as td:
        a = png(td, "a.png", "300x300")
        c, r = H.start("generate", {"prompt": "x", "size": {"preset": "banner"}}, runner=lambda k, b, i: (a, None))
        out = wait(r["job"])
        assert out["status"] == "done" and out["size"] == "1500x500" and out["upscaled"] is True


def test_guest_video_needs_frames_from_drawer():
    assert G.start("video", {"frames": ["nope"], "size": {"preset": "hd"}})[0] == 400
    assert G.start("video", {"frames": []})[0] == 400
    assert G.start("resize", {"parent": "nope"})[0] == 400
