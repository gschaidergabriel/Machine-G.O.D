import os
import subprocess
import tempfile

def split_chapters(seconds, max_chapter=240):
    if seconds < 60:
        raise ValueError("seconds must be at least 60")
    n = (seconds + max_chapter - 1) // max_chapter  # ceil division
    max_n = seconds // 60
    if n > max_n:
        raise ValueError("cannot split into chapters of at least 60")
    base = seconds // n
    extra = seconds % n
    chapters = []
    for i in range(n):
        chapters.append(base + (1 if i < extra else 0))
    return chapters

def join(paths, out):
    """concat clips (re-encoded so differing clips join cleanly) into out"""
    with tempfile.TemporaryDirectory() as d:
        lst = os.path.join(d, "list.txt")
        with open(lst, "w") as f:
            for p in paths: f.write("file '%s'\n" % os.path.abspath(p).replace("'", "'\\''"))
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "44100", "-b:a", "128k", "-movflags", "+faststart", out], check=True, timeout=1800)
