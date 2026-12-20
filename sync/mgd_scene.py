# Cinematic scene clip from the CC0 image library: ken-burns camera, colour grade, glitch bursts, big headline. Pure ffmpeg.
import subprocess, random, re, glob, os
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
IMGS = sorted(glob.glob(os.path.expanduser("~/mgd/outbox/assets/image/*.jpg")))
def _esc(t): return re.sub(r"([\\':%])", r"\\\1", t)
def scene(text, idx, out, wide=True, secs=8, fps=25):
    W, H = (1920, 1080) if wide else (1080, 1920)
    rnd = random.Random(idx * 7919 + 13)
    img = IMGS[(idx * 5 + rnd.randrange(3)) % len(IMGS)]
    words = re.sub(r"[^\w' $%.-]", "", text).split()
    big = " ".join(words[:4]).upper(); sub = " ".join(words[4:9]).lower(); n = secs * fps
    zp = ["zoom='1+0.0012*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'",
          "zoom='1.35-0.0012*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'",
          "zoom=1.3:x='(iw-iw/zoom)*on/%d':y='ih/2-(ih/zoom/2)'" % n,
          "zoom=1.3:x='(iw-iw/zoom)*(1-on/%d)':y='(ih-ih/zoom)*on/%d'" % (n, n)][idx % 4]
    hue = ["", ",hue=h=-40:s=1.4", ",hue=h=60:s=1.3", ",colorchannelmixer=rr=.35:gg=1.15:bb=.45"]  # last entry = Matrix green grade[(idx // 2) % 4]
    fs = 110 if wide else 80
    vf = ("scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,zoompan=%s:d=1:s=%dx%d:fps=%d,"
          "eq=brightness=-0.12:contrast=1.25:saturation=1.3%s,vignette=PI/4,noise=alls=14:allf=t,"
          "rgbashift=rh=-12:bh=12:enable='lt(mod(t\\,2.3)\\,0.18)',"
          "drawbox=x=0:y=ih*0.62:w=iw:h=ih*0.2:color=black@0.55:t=fill,"
          "drawtext=fontfile=%s:text='%s':fontsize=%d:fontcolor=white:borderw=6:bordercolor=0xff1f5a:x=(w-text_w)/2:y=h*0.67:alpha='min(1\\,t*4)',"
          "drawtext=fontfile=%s:text='%s':fontsize=34:fontcolor=0x00e5ff:x=(w-text_w)/2+4*sin(t*30):y=h*0.79:alpha='min(1\\,t*3)'"
          ) % (W * 2, H * 2, W * 2, H * 2, zp, W, H, fps, hue, FONT, _esc(big), fs, FONT, _esc(sub))
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", str(fps), "-i", img, "-t", str(secs), "-vf", vf, "-r", str(fps),
                        "-pix_fmt", "yuv420p", "-c:v", "libx264", "-threads", "6", "-preset", "veryfast", "-crf", "22", out], capture_output=True, text=True, timeout=900)
    return r.returncode, r.stderr[-300:]
