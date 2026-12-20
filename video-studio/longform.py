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
    tmp_dir = os.path.join(os.getcwd(), 'tmp_dir')
    os.makedirs(tmp_dir, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', delete=False, suffix='.txt', dir=tmp_dir) as lst:
        for p in paths:
            abs_path = os.path.abspath(p)
            lst.write(f"file {abs_path}\n")
        temp_list = lst.name
    try:
        subprocess.run([
            "ffmpeg", "-y",
            "-f", "concat", "-safe", "0",
            "-i", temp_list,
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "44100",
            "-y",
            out
        ], check=True)
    finally:
        os.unlink(temp_list)