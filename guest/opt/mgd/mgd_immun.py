#!/usr/bin/env python3
"""mgd_immun: the COMPLETE immune system inside Machine God (core). Spec and inventory: docs/umzug/immun-komplett.md; acceptance: test_mgd_immun.py (written first).

What it is: the host immune system (~/immun/immun.py: check -> allowlisted repair -> ticket -> learn, plus the checkers of ~/self-integration/werkzeug/) cut for the guest.
The checkers live in mgd_immun_pruefer.py (REGISTRY). This module is the frame around them:
  * every checker returns (status, detail, kennzahl[, daten]); status = ok | warn | rot | unmessbar; a crashing checker becomes `unmessbar` with the exception TYPE (absturzmeldung.py:
    a dead watcher must not look like a healthy silent one); three unmessbar in a row open an incident;
  * a bad result becomes an INCIDENT only after `confirm` consecutive runs (no flapping reports); ONE message per incident and ONE on recovery, a reminder at most once a day (dauerrot.py);
  * repair ladder = allowlisted playbooks, ordered by a learned score (successes+1)/(attempts+2) like immun.py; SHADOW by default (only `geplant` rows), the file <flags>/ARMED arms it,
    <flags>/AUS halts everything; max 3 restarts per unit and hour; when nothing helps a TICKET (json) is written;
  * messages go to an OUTBOX (table); the host doctor (bin/mgd-doktor) forwards them to Telegram once; the guest itself never sends anything outside;
  * the common status (status.json) joins the checkers with the two older immune systems (mgd-immune supervisor, gwt-immune) as parts of ONE picture: GET /api/immun;
  * requests (<flags>/anfragen/*.json: tick, unit_neustart (allowlist), klartext_quittieren, status, antwort) come from the GUI process (user mg) and are executed by the root thread inside mgd-immune.py;
    the host doctor reaches them over the GUI port with a derived token (HMAC of the DB-bridge token, nothing new to provision). A request is DATA: verb and unit are checked against allowlists.
  * `ruf()` = "repair me from outside": a flag (rate-limited, scrubbed) that the host doctor reads; no command ever travels in it.
Own DB `immun.db` on the brain disk (survives image rebuilds). No prompts, no payloads, no secrets stored (everything scrubbed)."""
import hashlib
import hmac
import json
import os
import re
import sqlite3
import stat
import subprocess
import threading
import time

SCHEMA = "MGD_IMMUN/v1"
OK, WARN, ROT, UNMESSBAR = "ok", "warn", "rot", "unmessbar"
MAX_RESTARTS_H = 3
NOTIFY_GAP_S = 1800
REQ_MAX_BYTES = 8192
RUF_GAP_S = 600
ANSAGE_NACH_S = 1800          # yellow / unmessbar incidents are announced only after they have lasted this long
VERBS_DOKTOR = ("tick", "unit_neustart", "klartext_quittieren", "status", "antwort")

SECRET_RE = re.compile(r"sk-[A-Za-z0-9_\-]{12,}|gh[pousr]_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_\-]{30,}|nvapi-[A-Za-z0-9_\-]{20,}|xox[abp]-[A-Za-z0-9\-]{20,}"
                       r"|(?i:\b(?:passwor[dt]|passwd|token|secret|api[_-]?key|key)\b\s*[=:]\s*\S+)")


def scrub(text, n=300):
    return SECRET_RE.sub("[x]", str(text))[:n]


def doktor_token(db_token):
    """derived channel token: HMAC-SHA256(db bridge token, "mgd-doktor-v1"); both sides know the db token already, nothing new is provisioned, the value is never printed"""
    return hmac.new(db_token.encode(), b"mgd-doktor-v1", hashlib.sha256).hexdigest()


def token_ok(given, expected):
    return bool(given) and bool(expected) and isinstance(given, str) and hmac.compare_digest(given.encode(), expected.encode())


def default_cfg(home="/home/mg"):
    brain = os.path.join(home, ".brain")
    flags = os.path.join(home, ".machine-god", "immun")
    return dict(
        home=home, brain=brain, db_dir=os.path.join(brain, "immun"), flags_dir=flags, anfragen_dir=os.path.join(flags, "anfragen"),
        immune_state=os.path.join(home, ".machine-god", "immune"), gwt_flags=os.path.join(home, ".machine-god", "gwt-immune"),
        gui_base="http://127.0.0.1:8851", relay_base="http://127.0.0.1:8799", systemctl=["systemctl"],
        # expected guest units: dienst = must be active; einmal = oneshot (active, or inactive after success); optional = not judged. Source: image listing multi-user/timers.target.wants (15.12.2026)
        units={"mgd-net.service": "einmal", "mgd-data.service": "einmal", "mgd-brain.service": "einmal", "mgd-relay.service": "dienst", "mgd-status.service": "dienst",
               "mgd-gui.service": "dienst", "mgd-immune.service": "dienst", "mgd-pulse.service": "dienst", "mgd-dbd.service": "dienst", "mgd-powerkey.service": "dienst",
               "mgd-zwilling.service": "dienst", "eos-agent.service": "dienst", "mgd-kamera.service": "optional", "mgd-dbgw.service": "optional"},
        supervisor_units=["mgd-net.service", "mgd-data.service", "mgd-relay.service", "mgd-gui.service"],   # mgd-immune.py already restarts these (circuit breaker): not restarted twice
        restart_allow=["mgd-relay.service", "mgd-gui.service", "mgd-status.service", "mgd-dbd.service", "mgd-powerkey.service", "mgd-zwilling.service", "mgd-pulse.service"],
        timers={"mgd-improver.timer": 22 * 60, "mgd-loop.timer": 2 * 3600, "mgd-grf.timer": 300, "mgd-grf-sleep.timer": 86400},
        db=os.path.join(brain, "agentzero", "unified.db"), db_search=[os.path.join(home, ".claude"), os.path.join(home, ".local", "share"), os.path.join(home, "workspace")],
        settings=os.path.join(home, ".claude", "settings.json"), hook_log=os.path.join(home, ".claude", "star", "hook.log"), hook_zeit_warn_24h=60,
        proc_mounts="/proc/mounts", meminfo="/proc/meminfo", df=None, fs_root_prefix="",
        fl_dirs=["/root", "/var/lib", "/var/tmp", "/srv", "/usr/local/share", "/opt"],
        fl_ignore=["/var/lib/dpkg", "/var/lib/apt", "/var/lib/systemd", "/var/lib/pam", "/var/lib/ucf", "/var/lib/private", "/var/lib/dhcp", "/var/lib/polkit-1", "/var/lib/man-db"],
        boot_ts=None, grace_s=int(os.environ.get("MGD_IMMUN_GRACE_S", "180")), rl2_dir=os.path.join(brain, "rl2"), rl2_max_age_s=7 * 86400,
        tests=["/opt/mgd/test_mgd_immune.py", "/opt/mgd/test_mgd_gwt_immune.py", "/opt/mgd/test_mgd_immun.py"], settle_s=5.0)


def _atomic(path, text, mode=0o644):
    """write via a fresh O_EXCL|O_NOFOLLOW temp name (the flags dir belongs to user mg and this code may run as root: a planted symlink must never be followed), then rename"""
    tmp = "%s.tmp%d-%d" % (path, os.getpid(), time.time_ns())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def _load(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


class FileSide:
    """what the GUI process (user mg, cannot write the root-owned DB) may do: read status.json, raise a call, queue a request, note the doctor. Only files in <flags>."""

    def __init__(self, cfg, clock=time.time):
        self.cfg, self.clock = cfg, clock
        self.flags = cfg["flags_dir"]

    def now(self):
        return self.clock()

    def _mk(self):
        for d in (self.flags, self.cfg["anfragen_dir"]):
            os.makedirs(d, exist_ok=True)
            if os.geteuid() == 0 and stat.S_ISDIR(os.lstat(d).st_mode):
                os.chown(d, 1000, 1000, follow_symlinks=False)

    def status_file(self):
        st = _load(os.path.join(self.flags, "status.json"))
        if not st:
            return {"schema": SCHEMA, "ampel": "unbekannt", "grund": "kein Immun-Status (mgd-immune noch nicht gestartet oder nicht eingespielt)", "veraltet": True}
        st["alter_s"] = round(self.now() - st.get("ts", 0), 1)
        if st["alter_s"] > 300 and st.get("mode") != "halted":
            st.update(ampel="unbekannt", veraltet=True, grund="Immun-Status veraltet (mgd-immune hängt oder ist tot)")
        st["ruf"] = _load(os.path.join(self.flags, "ruf.json"))
        st["doktor"] = _load(os.path.join(self.flags, "doktor.json")) or {"ts": None}
        return st

    def ruf(self, grund=""):
        p = os.path.join(self.flags, "ruf.json")
        old = _load(p) or {}
        if old and self.now() - old.get("ts", 0) < RUF_GAP_S:
            return {"ok": False, "grund": "zu frueh", "nr": old.get("nr", 0)}
        self._mk()
        r = {"ts": self.now(), "nr": old.get("nr", 0) + 1, "grund": scrub(grund, 200)}
        _atomic(p, json.dumps(r))
        return {"ok": True, "nr": r["nr"], "grund": r["grund"]}

    def queue(self, req):
        self._mk()
        name = "%d-%s.json" % (time.time_ns(), re.sub(r"[^a-z_]", "", str(req.get("verb", "x")))[:20])
        _atomic(os.path.join(self.cfg["anfragen_dir"], name), json.dumps(req), 0o664)
        return True

    def note_doktor(self, antwort=None):
        self._mk()
        p = os.path.join(self.flags, "doktor.json")
        d = _load(p) or {}
        d["ts"] = self.now()
        if antwort is not None:
            d["letzte_antwort"] = scrub(antwort, 300)
            d["antwort_ts"] = self.now()
        _atomic(p, json.dumps(d))

    def doktor_seen(self):
        return (_load(os.path.join(self.flags, "doktor.json")) or {}).get("ts")


def http_view(im, method, path, body, headers, expected_token):
    """the GUI endpoints: GET /api/immun, POST /api/immun/ruf|tick (X-MGD: 1), POST /api/immun/doktor (X-MGD-Doktor: derived token). Returns (code, obj)."""
    h = {k.lower(): v for k, v in (headers or {}).items()}
    body = body if isinstance(body, dict) else {}
    if method == "GET" and path == "/api/immun":
        return 200, im.status_file()
    if method != "POST":
        return 404, {"error": "unknown"}
    if path == "/api/immun/ruf":
        if h.get("x-mgd") != "1":
            return 403, {"error": "X-MGD header missing"}
        return 200, im.ruf(body.get("grund", ""))
    if path == "/api/immun/tick":
        if h.get("x-mgd") != "1":
            return 403, {"error": "X-MGD header missing"}
        im.queue({"verb": "tick", "von": "gui"})
        return 200, {"queued": True}
    if path == "/api/immun/doktor":
        if not token_ok(h.get("x-mgd-doktor"), expected_token):
            return 403, {"error": "forbidden"}
        verb = body.get("verb")
        if verb not in VERBS_DOKTOR:
            return 400, {"error": "verb not allowed"}
        req = {"verb": verb, "von": "doktor"}
        if verb == "unit_neustart":
            if body.get("unit") not in im.cfg["restart_allow"]:
                return 400, {"error": "unit not allowed"}
            req["unit"] = body["unit"]
        if verb == "antwort":
            im.note_doktor(antwort=body.get("text", ""))
            return 200, {"queued": False, "noted": True}
        im.note_doktor()
        if verb != "status":
            im.queue(req)
        return 200, {"queued": verb != "status"}
    return 404, {"error": "unknown"}


class Immun(FileSide):
    def __init__(self, db_dir, flags_dir, cfg, pruefer=None, clock=time.time, restart=None):
        cfg = dict(cfg, db_dir=db_dir, flags_dir=flags_dir)
        super().__init__(cfg, clock)
        self.db_dir = db_dir
        try:
            os.makedirs(db_dir, exist_ok=True)
        except OSError:
            self.db_dir = os.path.join(flags_dir, "db")
            os.makedirs(self.db_dir, exist_ok=True)
        self._mk()
        if pruefer is None:
            import mgd_immun_pruefer
            pruefer = mgd_immun_pruefer.REGISTRY
        self.pruefer = list(pruefer)
        self._restart = restart
        self.lock = threading.RLock()
        self.t_born = self.now()
        self.last_run = {}
        self._async, self._async_res = {}, {}
        self.playbooks = {"restart_units": self._pb_restart_units}
        self.c = sqlite3.connect(os.path.join(self.db_dir, "immun.db"), timeout=10, check_same_thread=False)
        self.c.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
            CREATE TABLE IF NOT EXISTS checks(ts REAL, name TEXT, status TEXT, detail TEXT, kennzahl REAL, ms REAL);
            CREATE TABLE IF NOT EXISTS last(name TEXT PRIMARY KEY, ts REAL, status TEXT, detail TEXT, kennzahl REAL, ms REAL, bad_n INTEGER, seit REAL);
            CREATE TABLE IF NOT EXISTS incidents(id TEXT PRIMARY KEY, ts_open REAL, ts_close REAL, name TEXT, status TEXT, detail TEXT, resolved_by TEXT);
            CREATE TABLE IF NOT EXISTS actions(ts REAL, name TEXT, playbook TEXT, verdict TEXT, ok_after INTEGER);
            CREATE TABLE IF NOT EXISTS restarts(ts REAL, unit TEXT, quelle TEXT);
            CREATE TABLE IF NOT EXISTS outbox(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, key TEXT, text TEXT);""")
        try:
            os.chmod(os.path.join(self.db_dir, "immun.db"), 0o644)
        except OSError:
            pass
        self.c.commit()

    # ---------- small state helpers
    def meta_get(self, k, default=None):
        r = self.c.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return r[0] if r else default

    def meta_put(self, k, v):
        with self.lock:
            self.c.execute("INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))
            self.c.commit()

    get = meta_get
    put = meta_put

    def armed(self):
        return os.path.exists(os.path.join(self.flags, "ARMED"))

    def halted(self):
        return os.path.exists(os.path.join(self.flags, "AUS"))

    def mode(self):
        return "halted" if self.halted() else ("armed" if self.armed() else "shadow")

    def ack_klartext(self):
        import mgd_immun_pruefer
        mgd_immun_pruefer.klartext_ack(self.cfg, self)

    # ---------- outbox / incidents / actions
    def melden(self, key, text):
        with self.lock:
            self.c.execute("INSERT INTO outbox(ts,key,text) VALUES(?,?,?)", (self.now(), key, scrub(text, 400)))
            self.c.execute("DELETE FROM outbox WHERE id <= (SELECT max(id) FROM outbox) - 200")
            self.c.commit()

    def outbox(self, since_id=0):
        rows = self.c.execute("SELECT id, ts, key, text FROM outbox WHERE id>? ORDER BY id", (since_id,)).fetchall()
        return [dict(zip(("id", "ts", "key", "text"), r)) for r in rows]

    def open_incidents(self):
        rows = self.c.execute("SELECT id, ts_open, name, status, detail FROM incidents WHERE ts_close IS NULL ORDER BY ts_open").fetchall()
        return [dict(zip(("id", "ts_open", "name", "status", "detail"), r)) for r in rows]

    def actions(self, n=50):
        rows = self.c.execute("SELECT ts, name, playbook, verdict, ok_after FROM actions ORDER BY ts DESC LIMIT ?", (n,)).fetchall()
        return [dict(zip(("ts", "name", "playbook", "verdict", "ok_after"), r)) for r in rows]

    def record_action(self, name, pb, ok, verdict=None):
        with self.lock:
            self.c.execute("INSERT INTO actions(ts,name,playbook,verdict,ok_after) VALUES(?,?,?,?,?)",
                           (self.now(), name, pb, verdict or ("geholfen" if ok else "nicht_geholfen"), 1 if ok else 0))
            self.c.commit()

    def ladder_order(self, name, pbs):
        def score(pb):
            a, s = self.c.execute("SELECT count(*), coalesce(sum(ok_after),0) FROM actions WHERE name=? AND playbook=? AND verdict IN ('geholfen','nicht_geholfen')", (name, pb)).fetchone()
            return (s + 1) / (a + 2)
        return sorted(pbs, key=lambda pb: -score(pb))        # stable: ties keep the list order

    # ---------- restarts (rate limited, shared by playbooks and requests)
    def restarts_last_hour(self, unit):
        return self.c.execute("SELECT count(*) FROM restarts WHERE unit=? AND ts>?", (unit, self.now() - 3600)).fetchone()[0]

    def do_restart(self, unit, quelle):
        if self.halted():
            return False, "AUS"
        if self.restarts_last_hour(unit) >= MAX_RESTARTS_H:
            return False, "limit"
        with self.lock:
            self.c.execute("INSERT INTO restarts(ts,unit,quelle) VALUES(?,?,?)", (self.now(), unit, quelle))
            self.c.commit()
        if self._restart:
            ok = bool(self._restart(unit))
        else:
            r = subprocess.run(list(self.cfg["systemctl"]) + ["restart", unit], capture_output=True, text=True, timeout=60)
            ok = r.returncode == 0
        return ok, "ok" if ok else "fehlgeschlagen"

    def _pb_restart_units(self, ctx, daten):
        units = [u for u in (daten or {}).get("bad_units", []) if u in self.cfg["restart_allow"] and u not in self.cfg["supervisor_units"]]
        if not units:
            return None
        did = False
        for u in units:
            ok, why = self.do_restart(u, "leiter")
            did = did or why != "limit"
        return True if did else None

    # ---------- the run
    def _normalize(self, r):
        if not isinstance(r, tuple) or len(r) < 2 or r[0] not in (OK, WARN, ROT, UNMESSBAR):
            return UNMESSBAR, "ungueltige Antwort des Pruefers", 0.0, None
        kz = r[2] if len(r) > 2 and isinstance(r[2], (int, float)) else 0.0
        return r[0], scrub(r[1]), float(kz), (r[3] if len(r) > 3 else None)

    def _run(self, p):
        t0 = time.time()
        try:
            res = self._normalize(p["fn"](self.cfg, self))
        except Exception as e:                       # absturzmeldung.py: a crash is a finding with a type, never silence and never a crash of the frame
            res = (UNMESSBAR, "absturz:%s" % type(e).__name__, 0.0, None)
        return res + ((time.time() - t0) * 1000,)

    def tick(self, force=False):
        out = {}
        with self.lock:
            if self.halted():
                self.write_status()
                return out
            for p in self.pruefer:
                due = force or self.now() - self.last_run.get(p["name"], self.t_born - p["every_s"] + p.get("first_s", 0)) >= p["every_s"]
                if p.get("async"):                         # slow checkers (the acceptance tests take minutes) run in their own thread: they must never stall the tick and the status heartbeat
                    got = self._async_res.pop(p["name"], None)
                    if due and not self.async_running(p["name"]):
                        self.last_run[p["name"]] = self.now()
                        self._async_start(p)
                    if got is None:
                        continue
                    st, det, kz, daten, ms = got
                elif not due:
                    continue
                else:
                    self.last_run[p["name"]] = self.now()
                    st, det, kz, daten, ms = self._run(p)
                self._record(p, st, det, kz, ms)
                out[p["name"]] = {"status": st, "detail": det, "kennzahl": kz}
                self._transition(p, st, det, daten)
            self._dauerrot()
            self.c.execute("DELETE FROM checks WHERE ts<?", (self.now() - 14 * 86400,))
            self.c.commit()
            self.write_status()
        return out

    def async_running(self, name):
        t = self._async.get(name)
        return bool(t and t.is_alive())

    def async_wait(self, timeout=30):
        """tests: wait until the slow checkers have finished"""
        for t in list(self._async.values()):
            t.join(timeout)

    def _async_start(self, p):
        def work():
            self._async_res[p["name"]] = self._run(p)
        t = threading.Thread(target=work, daemon=True, name="immun-" + p["name"])
        self._async[p["name"]] = t
        t.start()

    def _record(self, p, st, det, kz, ms):
        n = p["name"]
        self.c.execute("INSERT INTO checks(ts,name,status,detail,kennzahl,ms) VALUES(?,?,?,?,?,?)", (self.now(), n, st, det, kz, ms))
        r = self.c.execute("SELECT status, bad_n, seit FROM last WHERE name=?", (n,)).fetchone()
        bad = st != OK
        bad_n = (r[1] + 1 if r else 1) if bad else 0
        seit = r[2] if r and r[0] == st else self.now()
        self.c.execute("INSERT INTO last(name,ts,status,detail,kennzahl,ms,bad_n,seit) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET ts=excluded.ts, status=excluded.status, "
                       "detail=excluded.detail, kennzahl=excluded.kennzahl, ms=excluded.ms, bad_n=excluded.bad_n, seit=excluded.seit", (n, self.now(), st, det, kz, ms, bad_n, seit))
        self.c.commit()

    def _threshold(self, p, st):
        return 3 if st == UNMESSBAR else p.get("confirm", 2)

    def _transition(self, p, st, det, daten):
        n = p["name"]
        bad_n = self.c.execute("SELECT bad_n FROM last WHERE name=?", (n,)).fetchone()[0]
        inc = self.c.execute("SELECT id FROM incidents WHERE name=? AND ts_close IS NULL", (n,)).fetchone()
        if st == OK:
            if inc:
                self.c.execute("UPDATE incidents SET ts_close=?, resolved_by=? WHERE id=?", (self.now(), "selbst", inc[0]))
                self.c.commit()
                if self.meta_get("angesagt:" + inc[0]) is not None:        # recovery is only announced for an incident that was announced
                    self.melden(n, "Immun: %s wieder grün." % n)
            return
        if bad_n < self._threshold(p, st):
            return
        if not inc:
            iid = "%d-%s" % (self.now(), n)
            self.c.execute("INSERT INTO incidents(id,ts_open,name,status,detail) VALUES(?,?,?,?,?)", (iid, self.now(), n, st, det))
            self.c.commit()
            if st == ROT:                                   # red is announced at once; yellow/unmessbar only when it stays (below), so a flapping organ never reaches Telegram
                self.meldung_incident(iid, n, st, det)
        else:
            iid = inc[0]
            self.c.execute("UPDATE incidents SET status=?, detail=? WHERE id=?", (st, det, iid))
            self.c.commit()
            ts_open = self.c.execute("SELECT ts_open FROM incidents WHERE id=?", (iid,)).fetchone()[0]
            if self.meta_get("angesagt:" + iid) is None and (st == ROT or self.now() - ts_open >= ANSAGE_NACH_S):
                self.meldung_incident(iid, n, st, det)
        self._ladder(p, iid, st, det, daten)

    def meldung_incident(self, iid, n, st, det):
        self.meta_put("angesagt:" + iid, "1")
        self.melden(n, "Immun: %s %s: %s" % (n, st.upper(), det))

    def _ladder(self, p, iid, st, det, daten):
        tried = []
        for pb in self.ladder_order(p["name"], p.get("ladder", [])):
            fn = self.playbooks.get(pb)
            if not fn:
                continue
            if not self.armed():
                key = "planned:%s:%s" % (iid, pb)
                if self.meta_get(key) is None:
                    self.record_action(p["name"], pb, False, verdict="geplant")
                    self.meta_put(key, "1")
                tried.append(pb + "(geplant)")
                continue
            did = fn(self, daten)
            if did is None:
                continue
            tried.append(pb)
            time.sleep(self.cfg.get("settle_s", 5.0) if did else 0)
            st2, det2, kz2, daten2, ms2 = self._run(p)
            self.record_action(p["name"], pb, st2 == OK)
            if st2 == OK:
                self._record(p, st2, det2, kz2, ms2)
                self._transition(p, st2, det2, daten2)
                return
            break                                   # one playbook per tick: give the repair time, measure again next tick
        self._ticket(p, iid, st, det, tried)

    def _ticket(self, p, iid, st, det, tried):
        d = os.path.join(self.db_dir, "tickets")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, re.sub(r"[^A-Za-z0-9_\-]", "_", iid) + ".json")
        old = _load(path) or {}
        if not old and len(os.listdir(d)) >= 200:
            return
        t = {"id": iid, "check": p["name"], "status": st, "detail": det, "herkunft": p.get("herkunft"), "updated": self.now(), "opened": old.get("opened", self.now()),
             "tried": sorted(set(old.get("tried", []) + tried)), "modus": self.mode()}
        _atomic(path, json.dumps(t, indent=1))

    def _dauerrot(self):
        for i in self.open_incidents():
            if self.now() - i["ts_open"] < 86400:
                continue
            k = "dauerrot:" + i["name"]
            if self.now() - float(self.meta_get(k, 0)) >= 86400:
                self.meta_put(k, self.now())
                self.melden(i["name"], "Immun: %s seit %d h nicht grün: %s" % (i["name"], (self.now() - i["ts_open"]) // 3600, i["detail"]))

    # ---------- requests from the GUI side (data, not orders)
    def process_requests(self):
        d = self.cfg["anfragen_dir"]
        res = []
        try:
            names = sorted(os.listdir(d))
        except OSError:
            return res
        for n in names:
            p = os.path.join(d, n)
            try:
                s = os.lstat(p)
                if not stat.S_ISREG(s.st_mode) or s.st_size > REQ_MAX_BYTES:
                    os.unlink(p)                       # a symlink is removed itself, never followed
                    res.append({"verb": "?", "ok": False, "grund": "refused"})
                    continue
                fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW)
                with os.fdopen(fd) as f:
                    req = json.load(f)
                os.unlink(p)
            except (OSError, ValueError):
                try:
                    os.unlink(p)
                except OSError:
                    pass
                res.append({"verb": "?", "ok": False, "grund": "unlesbar"})
                continue
            res.append(self._execute(req if isinstance(req, dict) else {}))
        return res

    def _execute(self, req):
        verb = req.get("verb")
        r = {"verb": verb, "ok": False, "grund": ""}
        if req.get("von") == "doktor":
            self.note_doktor()
        if verb == "tick":
            self.tick(force=True)
            r["ok"] = True
        elif verb == "klartext_quittieren":
            self.ack_klartext()
            r["ok"] = True
        elif verb == "status":
            r["ok"] = True
        elif verb == "unit_neustart":
            u = req.get("unit")
            r["unit"] = u
            if u not in self.cfg["restart_allow"]:
                r["grund"] = "unit nicht erlaubt"
            else:
                r["ok"], r["grund"] = self.do_restart(u, req.get("von", "?"))
        else:
            r["grund"] = "verb nicht erlaubt"
        return r

    # ---------- the common status
    def status(self):
        rows = self.c.execute("SELECT name, ts, status, detail, kennzahl, bad_n, seit FROM last").fetchall()
        byname = {p["name"]: p for p in self.pruefer}
        pr, zaehl = {}, {OK: 0, WARN: 0, ROT: 0, UNMESSBAR: 0}
        ampel = "gruen"
        for name, ts, st, det, kz, bad_n, seit in rows:
            p = byname.get(name, {})
            conf = st != OK and bad_n >= self._threshold(p or {}, st)
            pr[name] = {"status": st, "detail": det, "kennzahl": kz, "ts": ts, "seit": seit, "bad_n": bad_n, "bestaetigt": conf, "herkunft": p.get("herkunft", "")}
            zaehl[st] = zaehl.get(st, 0) + 1
            if conf and st == ROT:
                ampel = "rot"
            elif conf and ampel != "rot":
                ampel = "gelb"
        for p in self.pruefer:
            if p["name"] not in pr:
                pr[p["name"]] = {"status": "neu", "detail": "noch nicht gelaufen", "kennzahl": 0, "ts": None, "seit": None, "bad_n": 0, "bestaetigt": False, "herkunft": p.get("herkunft", "")}
        if self.halted():
            ampel = "gelb"
        d = os.path.join(self.db_dir, "tickets")
        return {"schema": SCHEMA, "ts": self.now(), "mode": self.mode(), "ampel": ampel, "zaehler": zaehl, "pruefer": pr,
                "teile": {"mgd-immune": pr.get("immune_supervisor", {}).get("status"), "gwt-immune": pr.get("gwt_immune", {}).get("status"), "pruefer": len(self.pruefer)},
                "offen": [{"name": i["name"], "status": i["status"], "detail": i["detail"], "seit": i["ts_open"]} for i in self.open_incidents()],
                "tickets": len(os.listdir(d)) if os.path.isdir(d) else 0, "aktionen": self.actions(8), "meldungen": self.outbox(max(0, self._last_msg_id() - 20)),
                "ruf": _load(os.path.join(self.flags, "ruf.json")), "doktor": _load(os.path.join(self.flags, "doktor.json")) or {"ts": None}}

    def _last_msg_id(self):
        return self.c.execute("SELECT coalesce(max(id),0) FROM outbox").fetchone()[0]

    def write_status(self):
        try:
            _atomic(os.path.join(self.flags, "status.json"), json.dumps(self.status()))
        except OSError:
            pass
