#!/usr/bin/env python3
"""mgd-immune: neural immune system of the EntityOS guest. Port of ~/.claude/star/immunsystem.py (itself a port of the
Project-Frankenstein neural_immune service, without the ML nets: deterministic on purpose).
Kept: CircuitBreaker FSM CLOSED -> OPEN -> HALF_OPEN with decorrelated jitter backoff and open_count, restart waves by tier,
per-service pause marker (also inside restart()), kill switch file, escalation after N opens with its own cooldown, one
correlated 'kombi' escalation instead of N single ones, escalation in a background thread (never blocks the tick),
SIGUSR1 = immediate tick, sqlite WAL state.
Changed: registry = the guest units; units are probed (systemctl + tcp/http); escalation = `claude -p` through the
omnipool as user mg. SHADOW by default (plan only); the file STATE/ARMED switches to armed (acceptEdits).
Runs as root under systemd. Usage: mgd-immune.py [einmal|status]"""
import json
import logging
import os
import random
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
try:
    import mgd_immune_link as link   # P2: guest half of the one immune entity (docs/IMMUNE_ENTITY.md)
except Exception:
    link = None
import time
import urllib.request

FAST = os.environ.get("MGD_IMMUNE_FAST") == "1"
STATE = os.environ.get("MGD_IMMUNE_DIR") or "/home/mg/.machine-god/immune"
SYSTEMCTL = os.environ.get("MGD_IMMUNE_SYSTEMCTL", "systemctl")
CHECK_INTERVAL_S = 10
FAILURE_THRESHOLD = 5
PROBE_WINDOW_SECONDS = 1 if FAST else 30
BASE_COOLDOWN = 0.2 if FAST else 3.0
MAX_COOLDOWN = 1.0 if FAST else 120.0
START_GRACE_S = 1 if FAST else 120   # a unit that systemd started less than this ago may still be booting: its probe failing is not a failure (measured: first tick restarted the GUI 72 ms after start)
ESKALATIONS_SCHWELLE = 3
ESKALATIONS_COOLDOWN_S = 3600
KORRELATIONS_SCHWELLE = 3
SERVICE_REGISTRY = {
    "mgd-net.service": {"tier": 0, "critical": False},    # observe only: restarting the network/mount is unsafe
    "mgd-data.service": {"tier": 0, "critical": False},
    "mgd-omni.service": {"tier": 1, "critical": True, "probe": "tcp:127.0.0.1:8799"},
    "mgd-gui.service": {"tier": 2, "critical": True, "probe": "http:http://127.0.0.1:8851/health"},
}
os.makedirs(os.path.join(STATE, "pause"), exist_ok=True)
os.makedirs(os.path.join(STATE, "plans"), exist_ok=True)
os.chmod(STATE, 0o755)
if os.geteuid() == 0:  # the GUI (user mg) must be able to drop the drill file here
    for _d in (STATE, os.path.join(STATE, "pause"), os.path.join(STATE, "plans")):
        os.chown(_d, 1000, 1000)
HALT = os.path.join(STATE, "AUS")
ARMED = os.path.join(STATE, "ARMED")
DRILL = os.path.join(STATE, "drill")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                    handlers=[logging.StreamHandler(), logging.FileHandler(os.path.join(STATE, "immune.log"))])
LOG = logging.getLogger("immune").info


class ImmunDB:
    def __init__(self, path=os.path.join(STATE, "immune.db")):
        self.c = sqlite3.connect(path, timeout=10.0, check_same_thread=False)
        self.c.execute("PRAGMA journal_mode=WAL")
        self.c.execute("PRAGMA busy_timeout=10000")
        self.c.execute("CREATE TABLE IF NOT EXISTS circuit_states (service TEXT PRIMARY KEY, state TEXT, failure_count INTEGER, "
                       "cooldown_until REAL, last_delay REAL, open_count INTEGER DEFAULT 0)")
        self.c.execute("CREATE TABLE IF NOT EXISTS incidents (ts REAL, service TEXT, event TEXT, detail TEXT)")
        self.c.execute("CREATE TABLE IF NOT EXISTS eskalationen (schluessel TEXT PRIMARY KEY, letzte_ts REAL)")
        self.c.commit()
        os.chmod(path, 0o644)
        self.lock = threading.Lock()

    def kann_eskalieren(self, key, cooldown_s=ESKALATIONS_COOLDOWN_S):
        r = self.c.execute("SELECT letzte_ts FROM eskalationen WHERE schluessel=?", (key,)).fetchone()
        return not r or time.time() - r[0] >= cooldown_s

    def markiere_eskaliert(self, key):
        with self.lock:
            self.c.execute("INSERT INTO eskalationen VALUES (?,?) ON CONFLICT(schluessel) DO UPDATE SET letzte_ts=excluded.letzte_ts",
                           (key, time.time()))
            self.c.commit()

    def save(self, svc, state, fails, cool, delay, opens):
        with self.lock:
            self.c.execute("INSERT INTO circuit_states VALUES (?,?,?,?,?,?) ON CONFLICT(service) DO UPDATE SET state=excluded.state, "
                           "failure_count=excluded.failure_count, cooldown_until=excluded.cooldown_until, last_delay=excluded.last_delay, "
                           "open_count=excluded.open_count", (svc, state, fails, cool, delay, opens))
            self.c.commit()

    def load(self, svc):
        r = self.c.execute("SELECT state, failure_count, cooldown_until, last_delay, open_count FROM circuit_states WHERE service=?", (svc,)).fetchone()
        return dict(zip(("state", "failure_count", "cooldown_until", "last_delay", "open_count"), r)) if r else None

    def log_incident(self, svc, event, detail=""):
        with self.lock:
            self.c.execute("INSERT INTO incidents VALUES (?,?,?,?)", (time.time(), svc, event, detail))
            self.c.commit()
        ev = link.event_for(svc, event, detail) if link else None
        if ev:   # the same event into the one entity's host DB (spooled if the host is away); never blocks the immune loop
            threading.Thread(target=link.send, args=("/event", ev), daemon=True).start()

    def recent(self, n=20):
        rows = self.c.execute("SELECT ts, service, event, detail FROM incidents ORDER BY ts DESC LIMIT ?", (n,)).fetchall()
        return [dict(zip(("ts", "service", "event", "detail"), r)) for r in rows]


CLOSED, OPEN, HALF_OPEN = "closed", "open", "half_open"


class CircuitBreaker:
    def __init__(self, service, db, base_delay=BASE_COOLDOWN):
        self.service, self._db, self._base = service, db, base_delay
        self.state, self.failure_count, self.cooldown_until = CLOSED, 0, 0.0
        self.last_delay, self.open_count, self._probe_start = base_delay, 0, None
        s = db.load(service)
        if s:
            self.state, self.failure_count, self.cooldown_until = s["state"], s["failure_count"], s["cooldown_until"]
            self.last_delay, self.open_count = s["last_delay"], s["open_count"] or 0
            if self.state == HALF_OPEN:
                self._probe_start = time.time()

    def _save(self):
        self._db.save(self.service, self.state, self.failure_count, self.cooldown_until, self.last_delay, self.open_count)

    def _transition(self, new):
        old, self.state = self.state, new
        self._save()
        LOG("[%s] circuit %s -> %s (failures=%d opens=%d)" % (self.service, old, new, self.failure_count, self.open_count))

    def record_failure(self):
        """True when this call opened the circuit."""
        self.failure_count += 1
        if (self.state == CLOSED and self.failure_count >= FAILURE_THRESHOLD) or self.state == HALF_OPEN:
            self._open()
            return True
        return False

    def record_success(self):
        if self.state == HALF_OPEN:
            if self._probe_start and time.time() - self._probe_start >= PROBE_WINDOW_SECONDS:
                self._close()
        elif self.state == CLOSED and self.failure_count > 0:
            self.failure_count -= 1
            if self.failure_count == 0:
                self._save()

    def allows_restart(self):
        if self.state == CLOSED:
            return True
        if self.state == OPEN and time.time() >= self.cooldown_until:
            self._probe_start = time.time()
            self._transition(HALF_OPEN)
            return True
        return False

    def _open(self):
        delay = min(MAX_COOLDOWN, random.uniform(self._base, max(self._base, self.last_delay * 3)))  # decorrelated jitter
        self.cooldown_until, self.last_delay = time.time() + delay, delay
        self.open_count += 1
        self._probe_start = None
        self._transition(OPEN)

    def _close(self):
        self.failure_count, self.cooldown_until, self.last_delay, self.open_count, self._probe_start = 0, 0.0, self._base, 0, None
        self._transition(CLOSED)


def paused(unit):
    return os.path.exists(os.path.join(STATE, "pause", unit))


def probe_ok(spec):
    try:
        kind, target = spec.split(":", 1)
        if kind == "tcp":
            host, port = target.rsplit(":", 1)
            socket.create_connection((host, int(port)), timeout=3).close()
            return True
        return urllib.request.urlopen(target, timeout=3).status == 200
    except Exception:
        return False


def sysctl(*args):
    try:
        return subprocess.run([SYSTEMCTL, *args], capture_output=True, text=True, timeout=30)
    except Exception:
        return None


def is_active(unit):
    r = sysctl("is-active", unit)
    if not r or r.stdout.strip() != "active":
        return False
    spec = SERVICE_REGISTRY.get(unit, {}).get("probe")
    return probe_ok(spec) if spec else True


def unit_age_s(unit):
    """seconds since systemd started the unit (InactiveExitTimestampMonotonic, same clock as time.monotonic), None when unknown"""
    r = sysctl("show", "-p", "InactiveExitTimestampMonotonic", "--value", unit)
    try:
        us = int(r.stdout.strip())
        return time.monotonic() - us / 1e6 if us > 0 else None
    except (AttributeError, ValueError):
        return None


def starting(unit):
    """True while the unit is activating or active but younger than START_GRACE_S; a stopped or failed unit never counts as starting"""
    r = sysctl("is-active", unit)
    if not r or r.stdout.strip() not in ("active", "activating"):
        return False
    age = unit_age_s(unit)
    return age is not None and age < START_GRACE_S


def restart(unit):
    if paused(unit):  # the marker holds for every caller, not only tick()
        return False
    r = sysctl("restart", unit)
    return bool(r and r.returncode == 0)


def read_env_file(path):
    out = {}
    try:
        for line in open(path):
            if "=" in line and not line.startswith("#"):
                k, v = line.rstrip("\n").split("=", 1)
                out[k] = v
    except OSError:
        pass
    return out


def escalate(db, key, units, reason):
    """Architect run: write the incident plan, then `claude -p` as user mg (plan-only in shadow mode). Never raises."""
    armed = os.path.exists(ARMED)
    stamp = "%d-%s" % (time.time(), key.replace(":", "_").replace("+", "_")[:60])
    plan = os.path.join(STATE, "plans", stamp + ".md")
    try:
        logs = ""
        for u in units:
            r = subprocess.run(["journalctl", "-u", u, "--no-pager", "-n", "40"], capture_output=True, text=True, timeout=20)
            logs += "\n### journal %s\n%s\n" % (u, r.stdout[-3000:])
        facts = "# Incident %s\nreason: %s\nunits: %s\nmode: %s\nrecent incidents: %s\n%s" % (
            key, reason, ", ".join(units), "armed" if armed else "shadow", json.dumps(db.recent(20)), logs)
        open(plan, "w").write(facts)
        prompt = ("You are the architect of a small VM (EntityOS guest). Incident facts are in %s. Find the ROOT CAUSE and propose the "
                  "smallest fix. Touch only files under /home/mg and leave the user alone unless it is unavoidable." % plan)
        env = dict(read_env_file("/etc/mgd-env"), HOME="/home/mg", PATH="/usr/local/bin:/usr/bin:/bin")
        try:
            env["ANTHROPIC_API_KEY"] = open("/home/mg/.secret/omni.key").read().strip()
        except OSError:
            pass
        mode = "acceptEdits" if armed else "plan"
        r = subprocess.run(["su", "mg", "-s", "/bin/sh", "-c", 'cd /home/mg/workspace && exec claude -p "$MGD_PROMPT" --permission-mode ' + mode],
                           env=dict(env, MGD_PROMPT=prompt), capture_output=True, text=True, timeout=600)
        open(plan[:-3] + ".answer.md", "w").write(r.stdout)
        LOG("[%s] architect rc=%s answer=%d chars" % (key, r.returncode, len(r.stdout)))
        db.log_incident(key, "architect", "rc=%s mode=%s" % (r.returncode, mode))
    except Exception as e:
        LOG("[%s] architect failed: %s" % (key, e))


# ---- the complete immune system (mgd_immun.py): the checkers of the host immune system, ported. Runs as ONE low-priority thread in this root process (it survives a dead GUI),
# SHADOW by default (own ARMED/AUS files in ~/.machine-god/immun), status in ~/.machine-god/immun/status.json -> GET /api/immun. MGD_IMMUN=0 switches the thread off.
IMMUN_HOME = os.environ.get("MGD_IMMUN_HOME") or "/home/mg"
IMMUN_INTERVAL_S = 10


def immun_make(cfg_over=None):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import mgd_immun
    cfg = mgd_immun.default_cfg(IMMUN_HOME)
    cfg.update(immune_state=STATE, systemctl=[SYSTEMCTL])
    cfg.update(cfg_over or {})
    return mgd_immun.Immun(cfg["db_dir"], cfg["flags_dir"], cfg, restart=restart)


def immun_once(cfg_over=None):
    """one full run of every checker (used by tests and by `mgd-immune.py immun`); returns the common status"""
    im = immun_make(cfg_over)
    im.tick(force=True)
    return im.status()


def immun_loop(stop=lambda: False):
    try:
        os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 10)       # the checkers must never compete with the GUI
    except (OSError, AttributeError):
        pass
    im, last_err = None, 0.0
    while not stop():
        try:
            if im is None:
                im = immun_make()
            im.process_requests()
            im.tick()
        except Exception as e:
            im = None
            if time.time() - last_err > 300:
                last_err = time.time()
                LOG("immun loop error: %s" % type(e).__name__)
        for _ in range(IMMUN_INTERVAL_S * 2):
            if stop():
                break
            time.sleep(0.5)


def immun_start(stop=lambda: False):
    if os.environ.get("MGD_IMMUN") == "0":
        return None
    t = threading.Thread(target=immun_loop, args=(stop,), daemon=True, name="immun")
    t.start()
    return t


class Supervisor:
    def __init__(self):
        self.db = ImmunDB()
        self.breakers = {n: CircuitBreaker(n, self.db) for n in SERVICE_REGISTRY}
        self.running, self.now = True, threading.Event()
        self.busy, self.busy_lock = set(), threading.Lock()

    def escalate_async(self, key, units, reason):
        with self.busy_lock:
            if key in self.busy:
                return
            self.busy.add(key)

        def work():
            try:
                escalate(self.db, key, units, reason)
            finally:
                with self.busy_lock:
                    self.busy.discard(key)
        threading.Thread(target=work, daemon=True, name="eskalation-" + key[:30]).start()

    def write_status(self, zustaende, mode):
        st = {"ts": time.time(), "mode": mode, "dienste": zustaende,
              "open": {n: b.open_count for n, b in self.breakers.items()}, "incidents": self.db.recent(20)}
        tmp = os.path.join(STATE, "status.json.tmp")
        open(tmp, "w").write(json.dumps(st))
        os.chmod(tmp, 0o644)
        os.replace(tmp, os.path.join(STATE, "status.json"))

    def run_drill(self):
        """Test hook: a unit named in STATE/drill is stopped once, so the immune reaction can be observed."""
        try:
            unit = open(DRILL).read().strip()
            os.remove(DRILL)
        except OSError:
            return
        if unit in SERVICE_REGISTRY and SERVICE_REGISTRY[unit].get("critical"):
            LOG("[%s] DRILL: stopping once" % unit)
            self.db.log_incident(unit, "drill", "stopped by drill request")
            sysctl("stop", unit)

    def tick(self):
        mode = "armed" if os.path.exists(ARMED) else "shadow"
        if os.path.exists(HALT):
            LOG("halt file present (kill switch): no action")
            self.write_status({}, "halted")
            return {}
        self.run_drill()
        zustaende, kandidaten = {}, []
        for name, info in sorted(SERVICE_REGISTRY.items(), key=lambda kv: kv[1]["tier"]):  # restart waves by tier
            br = self.breakers[name]
            if is_active(name):
                br.record_success()
                zustaende[name] = "gruen"
                continue
            if starting(name):                      # booting: not a failure, no restart, no breaker count
                zustaende[name] = "gruen"
                continue
            if paused(name) or not info.get("critical", True):
                zustaende[name] = "gruen"
                continue
            if br.record_failure():
                self.db.log_incident(name, "circuit_open", "open_count=%d" % br.open_count)
                if br.open_count >= ESKALATIONS_SCHWELLE:
                    kandidaten.append(name)
            if br.allows_restart():
                zustaende[name] = "orange"
                ok = restart(name)
                self.db.log_incident(name, "restart", "erfolg=%s" % ok)
                LOG("[%s] restart attempt: %s" % (name, "ok" if ok else "failed"))
            else:
                zustaende[name] = "rot"
        if len(kandidaten) >= KORRELATIONS_SCHWELLE:
            if self.db.kann_eskalieren("__kombi__"):
                for k in ["__kombi__"] + kandidaten:
                    self.db.markiere_eskaliert(k)
                self.escalate_async("kombi:" + "+".join(kandidaten), kandidaten, "%d units OPEN at once: likely one common cause" % len(kandidaten))
        else:
            for n in kandidaten:
                if self.db.kann_eskalieren(n):
                    self.db.markiere_eskaliert(n)
                    self.escalate_async(n, [n], "repeatedly OPEN (%dx)" % self.breakers[n].open_count)
        self.write_status(zustaende, mode)
        return zustaende

    def run(self):
        signal.signal(signal.SIGTERM, lambda *_: setattr(self, "running", False))
        signal.signal(signal.SIGINT, lambda *_: setattr(self, "running", False))
        signal.signal(signal.SIGUSR1, lambda *_: self.now.set())
        LOG("immune system started (%d units, mode %s)" % (len(SERVICE_REGISTRY), "armed" if os.path.exists(ARMED) else "shadow"))
        immun_start(lambda: not self.running)
        while self.running:
            try:
                self.tick()
            except Exception as e:
                LOG("tick error: %s" % e)
            self.now.clear()
            for _ in range(CHECK_INTERVAL_S * 2):
                if not self.running or self.now.is_set():
                    break
                time.sleep(0.5)  # half-second slices keep drills and SIGUSR1 responsive


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg == "einmal":
        print(json.dumps(Supervisor().tick(), indent=2))
    elif arg == "status":
        print(open(os.path.join(STATE, "status.json")).read())
    elif arg == "immun":
        print(json.dumps(immun_once(), indent=1))
    else:
        Supervisor().run()
