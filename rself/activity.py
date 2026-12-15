"""Activity awareness: what Gabriel does on this computer, as Retina observations. Signals (all local, no content captured):
 focus app (from sichtd's fokus_app obs; Wayland titles unavailable), file saves in repos (inotify, names only counted),
 terminal input (tty atime), Claude Code session writes. Combined into 'gabriel_arbeitet_in_mir' (noisy-or, hysteresis)."""
import ctypes, os, struct, time, glob, sqlite3, select, json
from . import common

IN_CLOSE_WRITE, IN_CREATE, IN_MOVED_TO = 0x8, 0x100, 0x80
SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv", "target", "dist", "build", ".cache"}

class Saves:
    def __init__(self, roots, max_watches=3000):
        self.libc = ctypes.CDLL("libc.so.6", use_errno=True); self.fd = self.libc.inotify_init1(os.O_NONBLOCK); self.wd = {}
        self.events = []
        for r in roots:
            for d, dirs, _ in os.walk(r):
                dirs[:] = [x for x in dirs if x not in SKIP]
                if len(self.wd) >= max_watches: return
                w = self.libc.inotify_add_watch(self.fd, d.encode(), IN_CLOSE_WRITE | IN_MOVED_TO)
                if w >= 0: self.wd[w] = d
    def poll(self):
        out = []
        while select.select([self.fd], [], [], 0)[0]:
            try: buf = os.read(self.fd, 65536)
            except BlockingIOError: break
            i = 0
            while i < len(buf):
                w, mask, _, ln = struct.unpack_from("iIII", buf, i); name = buf[i + 16:i + 16 + ln].rstrip(b"\0").decode(errors="replace"); i += 16 + ln
                if name and not name.endswith((".swp", "~", ".pyc")): out.append((time.time(), self.wd.get(w, "?"), name))
        self.events += out
        self.events = [e for e in self.events if e[0] > time.time() - 900]
        return out
    def last(self): return self.events[-1][0] if self.events else 0

def terminal_input_age():
    t = 0
    for p in glob.glob("/dev/pts/[0-9]*"):
        try:
            s = os.stat(p)
            if s.st_uid == os.getuid(): t = max(t, s.st_atime)
        except OSError: pass
    return time.time() - t if t else 1e9

def claude_session_age():
    t = 0
    for p in glob.glob(os.path.expanduser("~/.claude/projects/*/*.jsonl")):
        try: t = max(t, os.stat(p).st_mtime)
        except OSError: pass
    return time.time() - t if t else 1e9

def focus_app():
    try:
        c = sqlite3.connect(common.UNIFIED, timeout=10)
        r = c.execute("SELECT ts,wert FROM f2_retina_obs WHERE art='fokus_app' ORDER BY id DESC LIMIT 1").fetchone(); c.close()
        return (time.time() - r[0], r[1]) if r else (1e9, None)
    except Exception: return (1e9, None)

def working_score(saves_age, term_age, claude_age, voice_age):
    """Noisy-or of recency-weighted signals; each signal says 'someone is working in/with the system'."""
    w = lambda age, tau, p: p * (0.5 ** (age / tau)) if age < 1e8 else 0.0
    ps = [w(saves_age, 120, 0.7), w(term_age, 90, 0.6), w(claude_age, 90, 0.8), w(voice_age, 180, 0.5)]
    s = 1.0
    for p in ps: s *= 1 - p
    return round(1 - s, 3), ps

def sample(saves, voice_age=1e9):
    saves.poll()
    sa, ta, ca = time.time() - saves.last() if saves.last() else 1e9, terminal_input_age(), claude_session_age()
    sc, parts = working_score(sa, ta, ca, voice_age)
    fa, fapp = focus_app()
    return {"score": sc, "saves_age": round(sa), "term_age": round(ta), "claude_age": round(ca), "focus_app": fapp if fa < 120 else None,
            "saves_15m": len(saves.events)}

class Tracker:
    """Hysteresis: working if score>=0.5, idle if <0.25; writes obs on change and every 10 min while working."""
    def __init__(self): self.working = False; self.last_write = 0; self.last_app = None; self.app_counts = {}
    def step(self, s):
        ev = []
        if not self.working and s["score"] >= 0.5: self.working = True; ev.append("start")
        elif self.working and s["score"] < 0.25: self.working = False; ev.append("stop")
        if ev or (self.working and time.time() - self.last_write > 600):
            common.obs(common.OWNER, "gabriel_arbeitet_in_mir", "ja" if self.working else "nein", s["score"], evid=s, key="ja" if self.working else "nein")
            self.last_write = time.time()
        if s["focus_app"] and s["focus_app"] != self.last_app:
            common.obs(common.OWNER, "aktivitaet_fokus", s["focus_app"], 0.6, evid={"via": "sichtd fokus_app"}, key=s["focus_app"]); self.last_app = s["focus_app"]
            from . import prefs                      # habit learning: a frequent app becomes a TENTATIVE preference (never confirmed without Gabriel saying so)
            self.app_counts[s["focus_app"]] = self.app_counts.get(s["focus_app"], 0) + 1
            tot = sum(self.app_counts.values()); top, n = max(self.app_counts.items(), key=lambda kv: kv[1])
            if tot >= 8 and n / tot >= 0.4: prefs.observe("frequent_app", top, round(min(0.6, n / tot), 2), f"focus {n}/{tot} samples this run")
        if s["saves_15m"] and ("save" not in getattr(self, "_s", "") or time.time() - getattr(self, "_t", 0) > 300):
            common.obs(common.OWNER, "aktivitaet_dateispeicherung", str(s["saves_15m"]), 0.8, evid={"window_s": 900, "content": "none (counts only)"}, key="saves")
            self._s, self._t = "save", time.time()
        return ev
