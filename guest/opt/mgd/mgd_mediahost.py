#!/usr/bin/env python3
"""MGD host side of the multimedia studio: exact-resolution export of images and video made from still frames (ffmpeg, stdlib only).

Runs on the HOST next to mgd_imagehost. Nothing here talks to ChatGPT or the network; it only turns files the guest sent into other files.
Honest limits: ChatGPT images come in a few native sizes, so any other size is a resample (the result says "upscaled" when it grew).
There is no AI video generator in this stack: a video is built from still frames (each one made or opened in the studio) with Ken Burns motion and crossfades.
"""
import os
import shutil
import subprocess

MAX_IMG_SIDE = 8192
MAX_VID_W, MAX_VID_H = 3840, 2160
MAX_FRAMES = 12
MAX_SECS = 60.0
MAX_OUT = 48 * 1024 * 1024
PRESETS = {"hd": (1280, 720), "fullhd": (1920, 1080), "2k": (2560, 1440), "4k": (3840, 2160), "square": (1080, 1080),
           "portrait": (1080, 1920), "story": (1080, 1920), "banner": (1500, 500)}


def ffmpeg():
    return os.environ.get("MGD_FFMPEG") or shutil.which("ffmpeg")


def parse_size(spec, vid=False):
    """spec: {w,h,fit} or {preset,fit}. -> (w, h, fit) with even sides, or raises ValueError with a readable reason."""
    if not isinstance(spec, dict):
        raise ValueError("size must be an object")
    if spec.get("preset"):
        if spec["preset"] not in PRESETS:
            raise ValueError("unknown size preset")
        w, h = PRESETS[spec["preset"]]
    else:
        try:
            w, h = int(spec.get("w")), int(spec.get("h"))
        except (TypeError, ValueError):
            raise ValueError("width and height must be whole numbers")
    w, h = w - w % 2, h - h % 2
    if w < 16 or h < 16:
        raise ValueError("size is below 16 px")
    if vid and w * h > MAX_VID_W * MAX_VID_H or vid and max(w, h) > MAX_VID_W:
        raise ValueError("video is limited to 3840x2160 pixels (either orientation)")
    if not vid and (w > MAX_IMG_SIDE or h > MAX_IMG_SIDE):
        raise ValueError("images are limited to %d px per side" % MAX_IMG_SIDE)
    fit = spec.get("fit") or "cover"
    if fit not in ("cover", "contain"):
        raise ValueError("fit must be cover or contain")
    return w, h, fit


def fit_filter(w, h, fit):
    if fit == "contain":
        return "scale=%d:%d:force_original_aspect_ratio=decrease:flags=lanczos,pad=%d:%d:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1" % (w, h, w, h)
    return "scale=%d:%d:force_original_aspect_ratio=increase:flags=lanczos,crop=%d:%d,setsar=1" % (w, h, w, h)


def _run(argv, timeout):
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stderr or "")[-500:]
    except subprocess.TimeoutExpired:
        return 3, "timeout after %ss" % timeout
    except OSError as e:
        return 127, str(e)


def probe_size(path):
    """(w, h) of an image file via ffprobe, or None."""
    fp = shutil.which("ffprobe")
    if not fp:
        return None
    try:
        p = subprocess.run([fp, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", path],
                           capture_output=True, text=True, timeout=20)
        w, h = p.stdout.strip().split(",")[:2]
        return int(w), int(h)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def export_image(src, dst, w, h, fit):
    """Resample src to exactly w x h (PNG). -> (error or None, upscaled bool)"""
    ff = ffmpeg()
    if not ff:
        return "ffmpeg is not installed on this host.", False
    before = probe_size(src)
    rc, err = _run([ff, "-y", "-v", "error", "-i", src, "-vf", fit_filter(w, h, fit), "-frames:v", "1", dst], 120)
    if rc or not os.path.isfile(dst):
        return "ffmpeg could not resize the image (exit %s): %s" % (rc, err.strip()), False
    return None, bool(before and (w > before[0] or h > before[1]))


def make_video(frames, dst, w, h, fit="cover", fps=30, secs=3.0, motion="zoom", fade=0.6):
    """Still frames -> H.264 mp4 of exactly w x h. secs = seconds per frame. -> error text or None"""
    ff = ffmpeg()
    if not ff:
        return "ffmpeg is not installed on this host."
    n = len(frames)
    fade = min(fade, secs / 2) if n > 1 else 0
    frames_per = int(round((secs + fade) * fps))
    argv, chains = [ff, "-y", "-v", "error"], []
    for i, f in enumerate(frames):
        argv += ["-loop", "1", "-framerate", str(fps), "-t", "%.3f" % (secs + fade), "-i", f]
        base = fit_filter(w * 2, h * 2, fit) if motion == "zoom" else fit_filter(w, h, fit)
        if motion == "zoom":
            base += ",zoompan=z='1+0.18*on/%d':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=%dx%d:fps=%d" % (frames_per, w, h, fps)
        chains.append("[%d:v]%s,format=yuv420p[v%d]" % (i, base, i))
    last = "v0"
    for i in range(1, n):
        chains.append("[%s][v%d]xfade=transition=fade:duration=%.3f:offset=%.3f[x%d]" % (last, i, fade, i * secs, i))
        last = "x%d" % i
    argv += ["-filter_complex", ";".join(chains), "-map", "[%s]" % last, "-r", str(fps), "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
             "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-fs", str(MAX_OUT), dst]
    rc, err = _run(argv, 900)
    if rc or not os.path.isfile(dst) or os.path.getsize(dst) < 1000:
        return "ffmpeg could not build the video (exit %s): %s" % (rc, err.strip())
    if os.path.getsize(dst) >= MAX_OUT:
        return "The video reached the %d MB limit and was cut off. Use fewer frames, a lower resolution or a shorter length." % (MAX_OUT // 1048576)
    return None


def _png_or_jpeg(b):
    return isinstance(b, (bytes, bytearray)) and (b[:4] == b"\x89PNG" or b[:3] == b"\xff\xd8\xff") and 0 < len(b) <= 20 * 1024 * 1024


def plan(kind, body):
    """Validate a resize/video request, or the optional `size` of generate/edit. -> (plan dict | None, error text | None)"""
    import base64
    try:
        if kind == "video":
            w, h, fit = parse_size(body.get("size") or {"preset": "fullhd"}, True)
            raw = body.get("frames_b64")
            if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_FRAMES:
                return None, "a video needs 1 to %d frames" % MAX_FRAMES
            frames = [base64.b64decode(x, validate=True) for x in raw]
            if not all(_png_or_jpeg(f) for f in frames):
                return None, "every frame must be a PNG or JPEG under 20 MB"
            fps, secs = int(body.get("fps") or 30), float(body.get("secs") or 3)
            if not 12 <= fps <= 60 or not 0.5 <= secs <= MAX_SECS or secs * len(frames) > MAX_SECS:
                return None, "fps must be 12-60 and the whole video at most %d s" % MAX_SECS
            motion = body.get("motion") or "zoom"
            if motion not in ("zoom", "none"):
                return None, "motion must be zoom or none"
            return {"w": w, "h": h, "fit": fit, "fps": fps, "secs": secs, "motion": motion, "frames": frames}, None
        if body.get("size"):
            w, h, fit = parse_size(body["size"])
            return {"w": w, "h": h, "fit": fit}, None
        return None, None
    except (ValueError, TypeError) as e:
        return None, str(e) or "bad request"


def finish_image(path, p, td):
    """Resample the studio result to the planned size. -> (path, error, upscaled)"""
    dst = os.path.join(td, "sized.png")
    err, up = export_image(path, dst, p["w"], p["h"], p["fit"])
    return (None if err else dst), err, up


def build_video(p, td):
    """-> (mp4 path, error)"""
    paths = []
    for i, data in enumerate(p["frames"]):
        fp = os.path.join(td, "f%02d.img" % i)
        with open(fp, "wb") as f:
            f.write(data)
        paths.append(fp)
    dst = os.path.join(td, "out.mp4")
    err = make_video(paths, dst, p["w"], p["h"], p["fit"], p["fps"], p["secs"], p["motion"])
    return (None if err else dst), err
