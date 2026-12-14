import glob, subprocess, time, numpy as np
W = sorted(glob.glob("/dev/shm/rs_t_*/play.wav"))[-1]
p = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "pulse", "-i", "@DEFAULT_MONITOR@", "-t", "9", "-ac", "1", "-ar", "16000", "-f", "s16le", "/dev/shm/m.raw"])
time.sleep(1.5); subprocess.run(["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", W]); p.wait()
x = np.fromfile("/dev/shm/m.raw", "<i2").astype(np.float32) / 32768
n = len(x) // 480; r = np.sqrt((x[:n * 480].reshape(n, 480) ** 2).mean(1))
print("secs", len(x) / 16000, "max", r.max().round(4), "frac>0.006", (r > 0.006).mean().round(2)); print(np.round(r[::20][:30], 3))
import os; os.remove("/dev/shm/m.raw")
