"""Machine God sleep window, day-dreams and night-dreams (spec docs/dreams/SPEC.md, contract test_mgd_dream.py).
Night cycles adapted from Project-Frankenstein services/dream_daemon.py: Replay -> Synthesis -> Dream -> Consolidation,
progress saved after every step, one model call per tick. FUNCTIONAL design: nothing here claims experience."""
import json, os, random, re, sqlite3, time
from datetime import datetime
try:
    from zoneinfo import ZoneInfo
except ImportError:                                                  # old Python in a guest: offset only
    ZoneInfo = None
try:
    from mgd_cdaemon import _scrub, _bow, _cos_bow, _topics
except ImportError:                                                  # standalone use
    _SECRET = re.compile(r"sk-[A-Za-z0-9_-]{8,}|Bearer\s+\S+|(?i:api[_-]?key|token|password|secret)\s*[=:]\s*\S+|[A-Za-z0-9+/_-]{32,}")

    def _scrub(t):
        return _SECRET.sub("[redacted]", t or "")

    def _bow(t):
        v = {}
        for w in re.findall(r"[a-z0-9]+", t.lower()):
            v[w] = v.get(w, 0) + 1
        return v

    def _cos_bow(a, b):
        num = sum(a[k] * b.get(k, 0) for k in a)
        den = (sum(x * x for x in a.values()) ** .5) * (sum(x * x for x in b.values()) ** .5)
        return num / den if den else 0.0

    def _topics(texts, n=6):
        c = {}
        for t in texts:
            for w in re.findall(r"[a-z]{6,}", t.lower()):
                c[w] = c.get(w, 0) + 1
        return sorted(c, key=c.get, reverse=True)[:n]

DEFAULTS = {"bedtime": "01:30", "wake": "09:00", "tz": "", "tz_offset_min": None, "asked": False, "sleep": True, "daydreams": True, "daydream_every_min": 25}
FIRST_CYCLE_S, CYCLE_GAP_S, MAX_CYCLES, IDLE_S = 20 * 60, 90 * 60, 4, 20 * 60
HOMEOSTASIS_RATE, BOOST, DECAY = 0.15, 0.3, 0.95                    # Project-Frankenstein's values
_TIME = re.compile(r"^(\d{1,2}):(\d{2})$")
_TZ = re.compile(r"^[A-Za-z_]+(/[A-Za-z0-9_+-]+)*$")
NIGHT_SYSTEM = ("You are Machine God's sleeping mind on a Linux machine: a consolidation process that replays the day, links it and dreams in images. "
                "You have no human body. Answer ONLY with valid JSON, no other text. Functional design: never assert that feelings or experience are real.")
DAY_SYSTEM = ("You are a day-dream of Machine God, an AI workspace on a Linux machine: a few seconds of drifting thought. You have no human body. "
              "First person, associative, image-like, one or two whole sentences, no numbers or lists. Functional design: never assert that feelings or experience are real.")


def _hhmm(v):
    m = _TIME.match(str(v).strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ValueError("time must be HH:MM, got %r" % (v,))
    return "%02d:%02d" % (int(m.group(1)), int(m.group(2)))


def clean_settings(d, base=None):
    s = dict(base if base is not None else DEFAULTS)
    d = d or {}
    for k in ("bedtime", "wake"):
        if k in d:
            s[k] = _hhmm(d[k])
    if "tz" in d:
        tz = str(d["tz"] or "")
        if tz and not _TZ.match(tz):
            raise ValueError("bad time zone name")
        s["tz"] = tz
    if "tz_offset_min" in d:
        s["tz_offset_min"] = None if d["tz_offset_min"] is None else max(-840, min(840, int(d["tz_offset_min"])))
    for k in ("asked", "sleep", "daydreams"):
        if k in d:
            s[k] = bool(d[k])
    if "daydream_every_min" in d:
        s["daydream_every_min"] = max(5, min(240, int(d["daydream_every_min"])))
    return s


def _offset_s(ts, s):
    if s.get("tz") and ZoneInfo:
        try:
            return datetime.fromtimestamp(ts, ZoneInfo(s["tz"])).utcoffset().total_seconds()
        except Exception:                                            # noqa: BLE001  no tzdata in the guest: fall back to the browser's offset
            pass
    if s.get("tz_offset_min") is not None:
        return s["tz_offset_min"] * 60
    return 7 * 3600                                                  # Siem Reap, the cdaemon's home


def _mins(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def local_minute(ts, s):
    return int(((ts + _offset_s(ts, s)) // 60) % 1440)


def is_asleep(ts, s):
    if not s.get("sleep", True):
        return False
    b, w, m = _mins(s["bedtime"]), _mins(s["wake"]), local_minute(ts, s)
    if b == w:
        return False
    return b <= m < w if b < w else (m >= b or m < w)


def _minute_floor(ts, s):
    return ts - ((ts + _offset_s(ts, s)) % 60)


def _last_instant(ts, s, hhmm):
    return _minute_floor(ts, s) - ((local_minute(ts, s) - _mins(hhmm)) % 1440) * 60


def _next_instant(ts, s, hhmm):
    return _minute_floor(ts, s) + (((_mins(hhmm) - local_minute(ts, s)) % 1440) or 1440) * 60


def _parse(text):
    t = re.sub(r"^```(?:json)?|```$", "", (text or "").strip(), flags=re.M).strip()
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j <= i:
        return None
    try:
        v = json.loads(t[i:j + 1])
    except ValueError:
        return None
    return v if isinstance(v, dict) else None


def _strs(v, n=6):
    return [_scrub(str(x)).strip()[:300] for x in (v if isinstance(v, list) else []) if str(x).strip()][:n]


def _words(t):
    return set(re.findall(r"[a-z0-9]{4,}", str(t).lower()))


class Dreams:
    def __init__(self, db_path, settings_path, llm, cd=None, clock=time.time, last_user_ts=None, seed=0):
        self.llm, self.cd, self.clock, self.last_user_ts, self.settings_path = llm, cd, clock, last_user_ts, settings_path
        self.rng, self.llm_fail, self.next_day = random.Random(seed), 0, None
        self.c = sqlite3.connect(db_path, check_same_thread=False)
        self.c.execute("PRAGMA journal_mode=WAL")
        self.c.executescript("CREATE TABLE IF NOT EXISTS dreams(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, ts REAL, ended REAL, cycle INTEGER, topic TEXT, title TEXT, text TEXT, phases TEXT, duration REAL);"
                             "CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT);"
                             "CREATE TABLE IF NOT EXISTS dream_hypotheses(id INTEGER PRIMARY KEY AUTOINCREMENT, dream_id INTEGER, hypothesis TEXT NOT NULL, status TEXT DEFAULT 'active', confidence REAL DEFAULT 0.5, created REAL, updated REAL);")
        self.c.commit()
        try:
            with open(settings_path) as f:
                self._s = clean_settings(json.load(f))
        except (OSError, ValueError, TypeError):
            self._s = dict(DEFAULTS)

    # ---- settings
    def settings(self):
        return dict(self._s)

    def set_settings(self, d):
        s = clean_settings(d, base=self._s)
        os.makedirs(os.path.dirname(os.path.abspath(self.settings_path)), exist_ok=True)
        tmp = self.settings_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(s, f)
        os.replace(tmp, self.settings_path)
        self._s = s
        if not s["daydreams"]:
            self.next_day = None
        return dict(s)

    # ---- persistence
    def _state(self):
        r = self.c.execute("SELECT value FROM kv WHERE key='night'").fetchone()
        return json.loads(r[0]) if r else {"night": None, "cycles": 0, "last_start": None, "step": "", "cur": {}, "carry": []}

    def _save(self, st):
        with self.c:
            self.c.execute("INSERT OR REPLACE INTO kv(key, value) VALUES('night', ?)", (json.dumps(st),))

    def _insert(self, kind, ts, cycle, topic, title, text, phases, duration):
        with self.c:
            cur = self.c.execute("INSERT INTO dreams(kind, ts, ended, cycle, topic, title, text, phases, duration) VALUES(?,?,?,?,?,?,?,?,?)",
                                 (kind, ts, self.clock(), cycle, topic, title, text, json.dumps(phases), duration))
        if self.cd is not None and isinstance(getattr(self.cd, "_pending", None), list):
            self.cd._pending.append({"kind": "dream", "dream_kind": kind, "text": text})   # shows up in the Loop log
        return cur.lastrowid

    def _row(self, r):
        keys = ("id", "kind", "ts", "ended", "cycle", "topic", "title", "text", "phases", "duration")
        d = dict(zip(keys, r))
        try:
            d["phases"] = json.loads(d["phases"] or "{}")
        except ValueError:
            d["phases"] = {}
        return d

    def list(self, kind=None, limit=50, before=None):
        if not limit or limit <= 0:
            return []
        sql, a = "SELECT id, kind, ts, ended, cycle, topic, title, text, phases, duration FROM dreams WHERE 1=1", []
        if kind:
            sql += " AND kind=?"; a.append(kind)
        if before:
            sql += " AND id<?"; a.append(int(before))
        return [self._row(r) for r in self.c.execute(sql + " ORDER BY id DESC LIMIT ?", a + [int(limit)])]

    def hypotheses(self):
        return [dict(zip(("id", "dream_id", "hypothesis", "status", "confidence", "created", "updated"), r))
                for r in self.c.execute("SELECT id, dream_id, hypothesis, status, confidence, created, updated FROM dream_hypotheses ORDER BY id")]

    def status(self):
        now, s, st = self.clock(), self._s, self._state()
        asleep = is_asleep(now, s)
        n = dict(self.c.execute("SELECT kind, COUNT(*) FROM dreams GROUP BY kind").fetchall())
        last = lambda k: (self.list(kind=k, limit=1) or [None])[0]
        return {"asleep": asleep, "next_change": _next_instant(now, s, s["wake"] if asleep else s["bedtime"]), "settings": dict(s),
                "counts": {"day": n.get("day", 0), "night": n.get("night", 0)}, "cycle": st["cycles"], "phase": st["step"],
                "llm_fail": self.llm_fail, "last_day": last("day"), "last_night": last("night")}

    # ---- the loop
    def _cd(self, name, default):
        return getattr(self.cd, name, default) if self.cd is not None else default

    def _recall(self):
        try:
            return [_scrub(str(x))[:220] for x in (self.cd.recall() if self.cd is not None and callable(getattr(self.cd, "recall", None)) else [])][-6:]
        except Exception:                                            # noqa: BLE001  a failing source never stops the dreaming
            return []

    def _ask(self, system, prompt):
        try:
            return str(self.llm(system, prompt) or "")
        except Exception:                                            # noqa: BLE001
            self.llm_fail += 1
            return None

    def _json(self, prompt):
        raw = self._ask(NIGHT_SYSTEM, prompt)
        r = _parse(raw) if raw is not None else None
        if raw is not None and r is None:
            self.llm_fail += 1                                       # answered, but not the asked JSON: the step stays and retries
        return r

    def tick(self):
        now, s = self.clock(), self._s
        asleep = is_asleep(now, s)
        if self.cd is not None:
            self.cd.asleep = asleep
        if asleep:
            return self._night(now)
        st = self._state()
        if st["step"]:                                               # woke up mid-cycle: an unfinished dream is let go
            st["step"], st["cur"] = "", {}
            self._save(st)
        if not s["daydreams"]:
            self.next_day = None
            return None
        if self.next_day is None or now >= self.next_day:
            due = self.next_day is not None
            self.next_day = now + s["daydream_every_min"] * 60 * self.rng.uniform(0.6, 1.4)
            if due and self.daydream(force=True):
                return "day"
        return None

    def _night(self, now):
        s, st = self._s, self._state()
        bed = _last_instant(now, s, s["bedtime"])
        if st["night"] != int(bed):                                  # a new night: cycles start over, the carried questions stay
            st = {"night": int(bed), "cycles": 0, "last_start": None, "step": "", "cur": {}, "carry": st.get("carry", [])}
            self._save(st)
        if self.last_user_ts is not None and now - (self.last_user_ts() or 0) < IDLE_S:
            return "sleep"                                           # the owner is up: pause, resume once idle again
        step = st["step"]
        if not step:
            if st["cycles"] >= MAX_CYCLES or now < (bed + FIRST_CYCLE_S if st["last_start"] is None else st["last_start"] + CYCLE_GAP_S):
                return "sleep"
            res = self._replay(st)
            if res is None:
                return "sleep"
            st.update(step="synthesis", last_start=now, cur={"start": now, "replay": res})
        elif step == "synthesis":
            res = self._synthesis(st)
            if res is None:
                return "sleep"
            st["cur"]["synthesis"], st["step"] = res, "dream"
        elif step == "dream":
            res = self._dream(st)
            if res is None:
                return "sleep"
            st["cur"]["dream"], st["step"] = res, "consolidation"
        else:
            self._consolidate(st, now)
        self._save(st)
        return "night"

    def _replay(self, st):
        refl = [_scrub(str(r))[:200] for r in (self._cd("reflections", []) or [])[-6:]]
        days = [d["text"][:200] for d in self.list(kind="day", limit=5)]
        prompt = ("PHASE: replay\nReplay what happened since the last sleep. Find patterns, emotional triggers, unresolved questions and surprises.\n"
                  "MY THOUGHTS:\n%s\nMY DAY-DREAMS:\n%s\nCONVERSATION:\n%s\nSTILL UNRESOLVED FROM THE LAST DREAM:\n%s\n"
                  'Respond with ONLY this JSON: {"patterns": [], "triggers": [], "unresolved": [], "surprises": []}'
                  % ("\n".join(refl) or "none", "\n".join(days) or "none", "\n".join(self._recall()) or "none", "\n".join(st.get("carry", [])) or "none"))
        r = self._json(prompt)
        if r is None:
            return None
        return {k: _strs(r.get(k)) for k in ("patterns", "triggers", "unresolved", "surprises")}

    def _synthesis(self, st):
        active = [h["hypothesis"] for h in self.hypotheses() if h["status"] == "active"][-8:]
        prompt = ("PHASE: synthesis\nLink the replay to what I already believe. Formulate new hypotheses and causal links, and judge the existing hypotheses.\n"
                  "REPLAY:\n%s\nMY HYPOTHESES:\n%s\n"
                  'Respond with ONLY this JSON: {"new_hypotheses": [], "new_causal_links": [], "hypothesis_updates": [{"hypothesis": "", "status": "confirmed|refuted|modified"}], "deep_patterns": []}'
                  % (json.dumps(st["cur"]["replay"], ensure_ascii=False)[:1500], json.dumps(active, ensure_ascii=False)[:800]))
        r = self._json(prompt)
        if r is None:
            return None
        res = {k: _strs(r.get(k)) for k in ("new_hypotheses", "new_causal_links", "deep_patterns")}
        res["hypothesis_updates"] = [u for u in (r.get("hypothesis_updates") or []) if isinstance(u, dict)][:8]
        now = self.clock()
        with self.c:
            for h in res["new_hypotheses"]:
                self.c.execute("INSERT INTO dream_hypotheses(dream_id, hypothesis, created, updated) VALUES(NULL,?,?,?)", (h, now, now))
            for u in res["hypothesis_updates"]:
                txt, new = str(u.get("hypothesis", "")).strip().lower(), u.get("status")
                if not txt or new not in ("confirmed", "refuted", "modified"):
                    continue
                for hid, hyp in self.c.execute("SELECT id, hypothesis FROM dream_hypotheses WHERE status='active' ORDER BY id").fetchall():
                    if txt in hyp.lower():
                        self.c.execute("UPDATE dream_hypotheses SET status=?, updated=? WHERE id=?", (new, now, hid))
                        break
        return res

    def _dream(self, st):
        prompt = ("PHASE: dream\nDream from this material: associative, image-like, first person, three to eight whole sentences, then two to five short reflections on it.\n"
                  "REPLAY:\n%s\nSYNTHESIS:\n%s\n"
                  'Respond with ONLY this JSON: {"title": "short title", "dream": "the dream", "reflections": ["..."]}'
                  % (json.dumps(st["cur"]["replay"], ensure_ascii=False)[:1200], json.dumps(st["cur"]["synthesis"], ensure_ascii=False)[:1200]))
        r = self._json(prompt)
        text = _scrub(str((r or {}).get("dream", ""))).strip()[:2000]
        if not text:
            return None
        return {"title": _scrub(str(r.get("title", ""))).strip()[:120], "dream": text, "reflections": _strs(r.get("reflections"), 5)}

    def _consolidate(self, st, now):
        cur = st["cur"]
        rp = cur["replay"]
        if self.cd is not None:
            self.cd.mood = self.cd.mood + (0.0 - self.cd.mood) * HOMEOSTASIS_RATE
            if isinstance(getattr(self.cd, "epq", None), list):
                self.cd.epq = [x + (0.0 - x) * HOMEOSTASIS_RATE for x in self.cd.epq]
            keys = set()
            for k in ("patterns", "triggers", "unresolved", "surprises"):
                for x in rp.get(k, []):
                    keys |= _words(x)
            for m in self._cd("memory", []) or []:
                if isinstance(m, dict):
                    a = float(m.get("act", 0.0))
                    m["act"] = min(1.0, a + BOOST) if _words(m.get("text", "")) & keys else a * DECAY
        dr = cur["dream"]
        topic = (rp.get("unresolved") or rp.get("patterns") or [""])[0]
        self._insert("night", cur["start"], st["cycles"] + 1, topic, dr["title"], dr["dream"],
                     {"replay": rp, "synthesis": cur.get("synthesis", {}), "reflections": dr["reflections"]}, now - cur["start"])
        st.update(cycles=st["cycles"] + 1, step="", cur={}, carry=rp.get("unresolved", [])[:5])

    def _topic(self):
        goals = sorted((self._cd("goals", {}) or {}).items(), key=lambda kv: -kv[1])
        cands = [g for g, _ in goals[:3]] + _topics([str(r) for r in (self._cd("reflections", []) or [])[-3:]], 3) + _topics(self._recall(), 2)
        return self.rng.choice(cands) if cands else "this machine and the work here"

    def daydream(self, force=False):
        now, s = self.clock(), self._s
        if is_asleep(now, s) or (not force and (not s["daydreams"] or (self.next_day is not None and now < self.next_day))):
            return None
        topic = self._topic()
        goals = ", ".join(list((self._cd("goals", {}) or {}))[:3]) or "none"
        last = " | ".join(str(r)[:140] for r in (self._cd("reflections", []) or [])[-3:]) or "none"
        prompt = ("DAYDREAM\n[What occupies me: %s]\n[Open goals: %s]\n[My last thoughts: %s]\n[Recent conversation: %s]\n"
                  "Let the mind drift for a few seconds around \"%s\": one or two whole sentences, first person, associative, no numbers."
                  % (topic, goals, last, " | ".join(self._recall()[-3:]) or "none", topic))
        t0 = time.monotonic()
        raw = self._ask(DAY_SYSTEM, prompt)
        if raw is None:
            return None
        text = _scrub(raw).strip()[:400]
        if not text or any(_cos_bow(_bow(text), _bow(d["text"])) > 0.9 for d in self.list(kind="day", limit=8)):
            return None
        dur = round(time.monotonic() - t0, 2)
        i = self._insert("day", now, None, topic, "", text, {}, dur)
        return {"id": i, "kind": "day", "ts": now, "topic": topic, "title": "", "text": text, "duration": dur}
