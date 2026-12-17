#!/usr/bin/env python3
"""Consciousness daemon for Machine God, FUNCTIONAL design only (no claim that anything experiences anything). Ported from the FranKenstein daemon spec:
sensor -> attention (7 channels, entropy) -> workspace snapshot -> idle reflection (the only model call, through the injected omnipool `llm`, budgeted, scrubbed,
quality-gated) -> affect (mood homeostasis, E-PQ update) -> 64-dim experience vector (novelty) -> prediction -> goals (decay) -> memory consolidation.
Every loop result is committed as an immutable hash-chained Frame in its OWN sqlite file (never the shared unified.db), validated before the commit
(schema, token budget). Posts to the GWT router under system `cdaemon`. Spec: docs/CDAEMON.md. Tests: test_mgd_cdaemon.py."""
import hashlib, json, math, re, sqlite3, time

CHANNELS = ("body", "mood", "memory", "identity", "environment", "attention", "perception")
PERIODS = {"sensor": 5, "attention": 10, "workspace": 30, "idle": 180, "mood": 120, "experience": 120, "prediction": 120, "goals": 60, "consolidation": 21600}
POLICY = "functional design target; no claim that anything here experiences anything"
POLICY_VERSION = "cdaemon-1"
MAX_FRAME_TOKENS = 4000
BUDGET_TOKENS, BUDGET_REFILL_S = 60000, 3600
_SECRET = re.compile(r"sk-[A-Za-z0-9_-]{8,}|Bearer\s+\S+|(?i:api[_-]?key|token|password|secret)\s*[=:]\s*\S+|[A-Za-z0-9+/_-]{32,}")
SYSTEM = ("You are the idle thought of an AI on a Linux mini PC in the owner's apartment in Siem Reap: Machine God's workspace daemon. "
          "You have no human body; your world is this machine, its tools, files and conversations. You can read, write, run tools and talk; "
          "the room reaches you only through a camera and a microphone and stays outside you. "
          "First person (I), specific, honest, plain; no numbers, lists, metrics or capability claims, and no talk of channels, buffers, inputs, modules or settings: "
          "think about the owner, the conversations, the work and the systems you know of. "
          "One to three whole sentences (at most 450 characters) about the given direction; what you were not told, you do not know. "
          "If a thought leads to something you want to do, say so in one sentence. "
          "Functional design: do not assert that feelings or experience are real.")
# a thought that pictures a human body or errands (coffee shop, walking over, my hands...) is dropped before it reaches the stream
HUMAN = re.compile(r"\bcaf[e\u00e9]s?\b|coffee shop|barista|usual order|\border(ing)? (a|an|my|something|coffee|tea)\b|"
                   r"\b(walk|stroll|wander)(ed|ing)? (over|down|to|around|outside|out)\b|for a walk|down the street|"
                   r"\b(I|I'll|I should|I could|I might)\b[^.]{0,25}\b(drink|sip|taste|eat|nap)\b|"
                   r"\bmy (body|hands?|fingers?|skin|feet|legs|chest|stomach|face)\b|footsteps|goosebumps|breakfast|\blunch\b|\bdinner\b", re.I)
THOUGHT_CATEGORIES = {
    "identity_self": "Who am I right now, as this workspace, and what holds my attention?",
    "feelings_embodiment": "What does my current machine state feel like in plain words (load, calm, pressure, energy)?",
    "relationship_owner": "What do I wonder about the owner, and about the work we do together?",
    "growth_meaning": "Where am I growing, and what would make my work here meaningful?",
    "curiosity_wonder": "What am I curious about, something specific I would like to understand?",
    "discomfort_difficulty": "What is hard or unresolved for me right now?",
    "daily_activity": "What did I take part in recently (conversations, work on this machine), and what stayed with me?",
    "world_curiosity": "What in the world beyond this machine do I want to know more about, something I could look up or ask about?",
    "dreams_inner_life": "What would I think about if nothing were asked of me? Something strange or tender about being an AI workspace.",
    "creative_ideation": "What small thing could I make or propose that nobody has asked for yet?",
    "hypothesis_review": "What do I currently believe about how things work here, and what would prove me wrong?",
    "raw_expression": "Say one thing plainly and unpolished, the way it occurs to me.",
}
PATTERN_BREAK = "I have been circling the same ideas. Go somewhere completely different from them."
_STOP = set("about again always because before being could every first having itself little might other really should still their there these thing think those through today where which while would".split())


def _topics(texts, n=6):
    """the most repeated longer words of recent thoughts: what the pattern break has to stay away from"""
    c = {}
    for t in texts:
        for w in re.findall(r"[a-z]{5,}", t.lower()):
            if w not in _STOP:
                c[w] = c.get(w, 0) + 1
    return [w for w, k in sorted(c.items(), key=lambda x: (-x[1], x[0])) if k >= 2][:n] or [w for w, _ in sorted(c.items(), key=lambda x: (-x[1], x[0]))[:n]]


def _whole(t):
    """a thought cut off mid-sentence is trimmed to its last whole sentence (kept as is when it has no sentence end at all)"""
    if not t or t[-1] in ".!?":
        return t
    i = max(t.rfind("."), t.rfind("!"), t.rfind("?"))
    return t[:i + 1] if i > 20 else t


def _word(v, lo, hi, names):
    return names[0] if v < lo else names[2] if v > hi else names[1]


# ---- pure math (acceptance: test_mgd_cdaemon.py)
def mood_step(m, baseline):
    return 0.97 * m + 0.03 * baseline


def lr_next(L):
    return max(0.02, 0.995 * L)


def epq_update(P, events, L):
    """P_new = P_old + sum(E_i * w_i * L), clipped to [-1, 1]; events = [(E_vector, weight)]"""
    out = list(P)
    for E, w in events:
        for i in range(min(len(out), len(E))):
            out[i] += E[i] * w * L
    return [round(max(-1.0, min(1.0, x)), 12) for x in out]


def novelty(vec, recent):
    """1 - max cosine similarity to recent vectors (1 when there is nothing to compare)"""
    def cos(a, b):
        na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(x * x for x in b))
        return sum(x * y for x, y in zip(a, b)) / (na * nb) if na and nb else 0.0
    return max(0.0, round(1.0 - max((cos(vec, r) for r in recent), default=0.0), 12))


def goals_decay(g, factor=0.85, floor=0.1):
    return {k: v * factor for k, v in g.items() if v * factor >= floor}


def consolidate(mem, keep=64, factor=0.9):
    m = sorted(({"text": x["text"], "act": x["act"] * factor} for x in mem), key=lambda x: -x["act"])
    return m[:keep]


def channel_weights(body, mood, goals, memory_n):
    cl = lambda x: max(0.0, min(1.0, float(x)))
    return {"body": cl(max(body.get("cpu", 0), body.get("mem", 0), body.get("load", 0))), "mood": cl(abs(mood)), "memory": cl(memory_n / 10.0), "identity": 0.3,
            "environment": cl(body.get("latency", 0)), "attention": cl(max(goals.values(), default=0.0)), "perception": 0.2}


def cvar(losses, alpha):
    """rho_alpha: mean of the worst `alpha` tail of the loss samples (CVaR); empty -> 0.0"""
    xs = sorted((float(x) for x in losses), reverse=True)
    if not xs:
        return 0.0
    k = max(1, int(math.ceil(alpha * len(xs))))
    return sum(xs[:k]) / k


def select_policy(options, alpha=0.95, tau=1.0):
    """ECEHM rule from the lab spec: pi* = argmin rho_alpha(L|P_pi) subject to rho_alpha <= tau; none admissible -> None (abstain)"""
    risks = {k: cvar(v, alpha) for k, v in options.items()}
    ok = {k: r for k, r in risks.items() if r <= tau}
    return min(ok, key=lambda k: (ok[k], str(k))) if ok else None


def nl_residual(f, b, w, delta=0.01):
    """finite-difference nonlinearity residual R_NL(B,w,delta) = |F(B+dw)+F(B-dw)-2F(B)| / (2 d^2); 0 for affine maps"""
    return abs(f(b + delta * w) + f(b - delta * w) - 2 * f(b)) / (2 * delta * delta)


def focus_entropy(w):
    s = sum(w.values())
    if s <= 0:
        return 0.0
    h = -sum((v / s) * math.log2(v / s) for v in w.values() if v > 0)
    return max(0.0, min(1.0, round(h / math.log2(len(CHANNELS)), 12)))


def validate(frame, max_tokens=MAX_FRAME_TOKENS):
    """independent check before a commit: schema, budget, policy version"""
    need = ("parent_id", "input_event_ids", "selected_proposal_ids", "state_version", "budget", "policy_version")
    return (isinstance(frame, dict) and all(k in frame for k in need) and isinstance(frame["budget"], dict)
            and 0 <= int(frame["budget"].get("tokens", 0)) <= max_tokens and isinstance(frame["state_version"], int) and bool(frame["policy_version"]))


def _scrub(t):
    return _SECRET.sub("[redacted]", t or "")


def _bow(t):
    v = {}
    for w in re.findall(r"[a-z0-9]+", t.lower()):
        v[w] = v.get(w, 0) + 1
    return v


def _content(t):
    v = {}
    for w in re.findall(r"[a-z]{5,}", t.lower()):
        if w not in _STOP:
            v[w] = v.get(w, 0) + 1
    return v


def _cos_bow(a, b):
    num = sum(a[k] * b.get(k, 0) for k in a)
    den = math.sqrt(sum(x * x for x in a.values())) * math.sqrt(sum(x * x for x in b.values()))
    return num / den if den else 0.0


class CDaemon:
    def __init__(self, post, llm, sense, db_path, clock=time.time, recall=None, memories=None, sicht=None):
        self.post, self.llm, self.sense, self.db_path, self.clock, self.recall, self.memories, self.sicht = post, llm, sense, db_path, clock, recall, memories, sicht
        self.stagnant = 0
        self.since_break = 3                                          # a break may be taken right away after a start
        self.last, self.mood, self.baseline, self.L = {}, 0.0, 0.1, 1.0
        self.epq, self.events, self.goals, self.memory = [0.0] * 5, [], {}, []
        self.body, self.weights, self.entropy, self.focus = {}, {}, 0.0, "body"
        self.vecs, self.reflections, self.pred, self.pred_err = [], [], None, 0.0
        self._pending = []
        self.budget_left, self.budget_ts, self.llm_fail, self.llm_calls = BUDGET_TOKENS, clock(), 0, 0
        self.c = sqlite3.connect(db_path, check_same_thread=False)
        self.c.execute("PRAGMA journal_mode=WAL")
        self.c.executescript("CREATE TABLE IF NOT EXISTS frames(frame_id INTEGER PRIMARY KEY AUTOINCREMENT, parent_id INTEGER, state_version INTEGER, state_hash TEXT, budget TEXT, policy_version TEXT, payload TEXT, ts REAL);"
                             "CREATE TABLE IF NOT EXISTS events(event_id INTEGER PRIMARY KEY AUTOINCREMENT, frame_id INTEGER, kind TEXT, payload TEXT, ts REAL);"
                             "CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT);"
                             "CREATE TABLE IF NOT EXISTS reflections(id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp REAL NOT NULL, trigger TEXT DEFAULT 'idle', content TEXT NOT NULL, mood_before REAL DEFAULT 0, mood_after REAL DEFAULT 0, reflection_depth INTEGER DEFAULT 1);")
        self.c.commit()
        self._load()

    # ---- persistence
    def db_exec(self, sql, args=()):
        self.c.execute(sql, args); self.c.commit()

    def save(self):
        st = {"mood": self.mood, "epq": self.epq, "L": self.L, "goals": self.goals, "memory": self.memory, "last": self.last, "reflections": self.reflections[-8:]}
        self.db_exec("INSERT OR REPLACE INTO kv(key, value) VALUES('state', ?)", (json.dumps(st),))

    def _load(self):
        r = self.c.execute("SELECT value FROM kv WHERE key='state'").fetchone()
        if r:
            st = json.loads(r[0]); self.mood, self.epq, self.L = st["mood"], st["epq"], st["L"]
            self.goals, self.memory, self.last, self.reflections = st["goals"], st["memory"], st["last"], st.get("reflections", [])

    def add_goal(self, name, act=0.8):
        self.goals[name] = max(self.goals.get(name, 0.0), act)

    def remember(self, text, act=1.0):
        self.memory.append({"text": _scrub(text)[:300], "act": act})

    # ---- frames
    def frame_count(self):
        return self.c.execute("SELECT COUNT(*) FROM frames").fetchone()[0]

    def _hash(self, parent_hash, payload):
        return hashlib.sha256((parent_hash + payload).encode()).hexdigest()

    def commit_frame(self, frame, events):
        if not validate(frame):
            return False
        payload = json.dumps(frame.get("payload", {}), sort_keys=True)
        try:
            with self.c:                                              # one atomic transaction
                row = self.c.execute("SELECT frame_id, state_hash FROM frames ORDER BY frame_id DESC LIMIT 1").fetchone()
                parent_id, ph = (row[0], row[1]) if row else (None, "")
                cur = self.c.execute("INSERT INTO frames(parent_id, state_version, state_hash, budget, policy_version, payload, ts) VALUES(?,?,?,?,?,?,?)",
                                     (parent_id, frame["state_version"], self._hash(ph, payload), json.dumps(frame["budget"]), frame["policy_version"], payload, self.clock()))
                for e in events:
                    self.c.execute("INSERT INTO events(frame_id, kind, payload, ts) VALUES(?,?,?,?)", (cur.lastrowid, e.get("kind", "?"), json.dumps(e), self.clock()))
            return True
        except sqlite3.Error:
            return False

    def verify_chain(self):
        ph, n = "", 0
        for fid, h, payload in self.c.execute("SELECT frame_id, state_hash, payload FROM frames ORDER BY frame_id"):
            if h != self._hash(ph, payload):
                return False, n
            ph, n = h, n + 1
        return True, n

    # ---- loops
    def _l_sensor(self):
        try:
            self.body = {k: float(v) for k, v in (self.sense() or {}).items()}
        except Exception:                                             # noqa: BLE001
            pass

    def _l_attention(self):
        self.weights = channel_weights(self.body, self.mood, self.goals, len(self.memory))
        self.entropy = focus_entropy(self.weights)
        self.focus = max(self.weights, key=self.weights.get)

    def snapshot(self):
        return {"timestamp": self.clock(), "body": self.body, "mood": round(self.mood, 3), "goals": len(self.goals), "memory": len(self.memory),
                "attention_focus": self.focus, "entropy": round(self.entropy, 3), "scalar_mood": round(self.mood, 3), "energy": round(1.0 - max(self.body.get("cpu", 0), self.body.get("load", 0)), 3)}

    def _l_workspace(self):
        if not self.weights:
            self._l_attention()
        s = self.snapshot()
        self.post("cdaemon", "cdaemon.workspace", "focus", "focus %s (H=%.2f) mood %+.2f goals %d memory %d energy %.2f" % (self.focus, self.entropy, self.mood, s["goals"], s["memory"], s["energy"]),
                  severity=0.5, value="%s:%.1f" % (self.focus, self.entropy))

    def _refill(self):
        if self.clock() - self.budget_ts >= BUDGET_REFILL_S:
            self.budget_left, self.budget_ts = BUDGET_TOKENS, self.clock()

    def _ruminating(self):
        """original rule: the last thoughts say nearly the same thing (mean pairwise cosine of content words over 0.30; measured on 197 real thoughts: median 0.09, max 0.35), or two thoughts in a row were dropped.
        Only content words count (five letters or more, no filler): over all words any two English thoughts look alike and the break fired on 57 % of the thoughts."""
        r = [_content(t) for t in self.reflections[-3:]]
        if len(r) >= 3:
            pairs = [_cos_bow(r[i], r[j]) for i in range(3) for j in range(i + 1, 3)]
            if sum(pairs) / len(pairs) > 0.30:
                return True
        return self.stagnant >= 2

    def _break_due(self):
        """a pattern break only when the daemon is circling AND the last break is at least three accepted thoughts ago"""
        return self.since_break >= 3 and self._ruminating()

    def _l_idle(self):
        self._refill()
        if self.budget_left <= 0 or getattr(self, "asleep", False):     # asleep (mgd_dream sleep window): no idle thoughts, the night-dreams take over
            return
        names = list(THOUGHT_CATEGORIES)
        cat = names[(self.llm_calls + len(self.reflections)) % len(names)]          # the direction rotates; a repeat is dropped by the gate below
        avoid = ""
        if self._break_due():                                                       # original: circling the same ideas, or stagnation, forces a pattern break (then a pause of three thoughts)
            self.since_break = 0
            cat, avoid = "pattern_break", "\n(AVOID these recent topics entirely: %s)" % ", ".join(_topics(self.reflections[-3:]))
        s = self.snapshot()
        mood = _word(self.mood, -0.2, 0.2, ("low", "even", "good"))
        energy = _word(s["energy"], 0.35, 0.7, ("low", "moderate", "high"))
        recent = " | ".join(r[:140] for r in self.reflections[-3:]) or "none yet"
        try:
            convo = " | ".join(_scrub(str(x))[:220] for x in (self.recall() if self.recall else [])[-6:]) or "No recent conversation."
        except Exception:                                             # noqa: BLE001  a failing source never stops the thinking
            convo = "No recent conversation."
        goals = ", ".join(list(self.goals)[:3]) or "none"
        try:
            mem = " | ".join(_scrub(str(x))[:200] for x in (self.memories() if self.memories else [])[:2]) or "Nothing yet."
        except Exception:                                             # noqa: BLE001
            mem = "Nothing yet."
        try:
            see = _scrub(str(self.sicht() if self.sicht else ""))[:420].strip() or "Nothing seen or heard right now."
        except Exception:                                             # noqa: BLE001
            see = "Nothing seen or heard right now."
        where = ""
        if cat in ("world_curiosity", "daily_activity"):                       # geodata only when the direction needs it: Siem Reap is UTC+7 without DST
            tl = time.gmtime(self.clock() + 7 * 3600)
            where = "[Place and local time: Siem Reap, Cambodia, %s UTC+7.]\n" % time.strftime("%A %H:%M", tl)
        prompt = (where + "[Functional state in words: mood %s, energy %s, %d open goals (%s), %d memories.]\n"
                  "[Recent conversation with the owner: %s]\n"
                  "[Things I remember: %s]\n"
                  "[What I see and hear right now, from my own Okulus: %s]\n"
                  "[My last thoughts, do not repeat them: %s]\n"
                  "Direction (%s): %s%s\n"
                  "Answer in one to three whole sentences, first person, specific, no numbers. This is a functional description, not a claim of experience."
                  % (mood, energy, len(self.goals), goals, len(self.memory), convo, mem, see, recent, cat, PATTERN_BREAK if cat == "pattern_break" else THOUGHT_CATEGORIES[cat], avoid))
        try:
            self.llm_calls += 1
            text = _whole(_scrub(str(self.llm(SYSTEM, prompt) or "")).strip()[:450])
        except Exception:                                             # noqa: BLE001
            self.llm_fail += 1
            return
        self.budget_left -= (len(prompt) + len(text)) // 3
        if text and HUMAN.search(text):                               # quality gate 2: human body or errands pictured -> dropped, counted, never shown
            self.humanized_dropped = getattr(self, "humanized_dropped", 0) + 1
            return
        if not text or any(_cos_bow(_bow(text), _bow(r)) > 0.9 for r in self.reflections[-8:]):
            self.stagnant += 1                                        # quality gate: empty or a repeat of a recent reflection
            return
        self.stagnant = 0
        self.since_break = 0 if cat == "pattern_break" else self.since_break + 1
        self.reflections.append(text)
        try:
            with self.c:
                self.c.execute("INSERT INTO reflections(timestamp, trigger, content, mood_before, mood_after, reflection_depth) VALUES(?,?,?,?,?,?)", (self.clock(), cat, text, self.mood, self.mood, 1))
        except sqlite3.Error:
            pass
        self._pending.append({"kind": "reflection", "category": cat, "text": text})   # the stream reads these from the events table
        self.post("cdaemon", "cdaemon.reflection", "reflection", text, severity=0.6, value=hashlib.sha256(text.encode()).hexdigest()[:8])

    def _l_mood(self):
        stress = max(self.body.get("cpu", 0), self.body.get("load", 0))
        self.baseline = max(-1.0, min(1.0, 0.2 - 0.6 * stress))
        self.mood = mood_step(self.mood, self.baseline)
        ev = [([0.0, stress - 0.5, 0.0, 0.0, 0.0], 0.1)] + self.events
        self.epq, self.events = epq_update(self.epq, ev, self.L), []
        if self.clock() - self.last.get("_day", self.clock()) >= 86400:
            self.L, self.last["_day"] = lr_next(self.L), self.clock()
        self.last.setdefault("_day", self.clock())

    def experience_vector(self):
        hw = [self.body.get(k, 0.0) for k in ("cpu", "mem", "load", "latency")] + [0.0] * 4
        t = time.gmtime(self.clock())
        tm = [math.sin(2 * math.pi * t.tm_hour / 24), math.cos(2 * math.pi * t.tm_hour / 24), t.tm_wday / 7.0]
        att = [self.weights.get(c, 0.0) for c in CHANNELS] + [self.entropy] + [0.0] * 8
        rec = [0.0] * 16
        for m in self.memory[-4:]:
            h = hashlib.sha256(m["text"].encode()).digest()
            for i in range(16):
                rec[i] += (h[i] / 127.5 - 1.0) * m["act"] / 4
        goals = sorted(self.goals.values(), reverse=True)[:16]
        gl = goals + [0.0] * (16 - len(goals))
        return [float(x) for x in hw + list(self.epq) + tm + att + rec + gl]

    def _l_experience(self):
        v = self.experience_vector()
        self.last_novelty = novelty(v, self.vecs[-32:])
        self.vecs.append(v)
        self.vecs = self.vecs[-64:]

    def _l_prediction(self):
        cur = self.body.get("load", 0.0)
        if self.pred is not None:
            self.pred_err = 0.8 * self.pred_err + 0.2 * abs(self.pred - cur)
        self.pred = 0.7 * (self.pred if self.pred is not None else cur) + 0.3 * cur

    def _l_goals(self):
        self.goals = goals_decay(self.goals)

    def _l_consolidation(self):
        self.memory = consolidate(self.memory)

    LOOPS = ("sensor", "attention", "workspace", "idle", "mood", "experience", "prediction", "goals", "consolidation")

    def _run(self, names):
        fired = []
        for n in self.LOOPS:
            if n in names:
                try:
                    getattr(self, "_l_" + n)()
                except Exception:                                     # noqa: BLE001  one loop failing must not stop the daemon
                    continue
                self.last[n] = self.clock(); fired.append(n)
        if fired:
            payload = {"loops": fired, "snapshot": self.snapshot(), "epq": self.epq, "pred": self.pred}
            self.commit_frame({"parent_id": None, "input_event_ids": [], "selected_proposal_ids": [], "state_version": self.frame_count() + 1, "payload": payload,
                               "budget": {"tokens": min(MAX_FRAME_TOKENS, BUDGET_TOKENS - self.budget_left)}, "policy_version": POLICY_VERSION}, [{"kind": "loop", "name": n} for n in fired] + self._pending)
            self._pending = []
            self.save()
        return fired

    def tick(self):
        now = self.clock()
        return self._run({n for n in self.LOOPS if now - self.last.get(n, -1e18) >= PERIODS[n]})

    def tick_all(self):
        return self._run(set(self.LOOPS))

    def status(self):
        return {"policy": POLICY, "loops": {n: self.last.get(n) for n in self.LOOPS}, "frames": self.frame_count(), "mood": round(self.mood, 3), "focus": self.focus, "entropy": round(self.entropy, 3),
                "goals": len(self.goals), "memory": len(self.memory), "asleep": bool(getattr(self, "asleep", False)), "llm_calls": self.llm_calls, "llm_fail": self.llm_fail, "budget_left": self.budget_left, "pred_err": round(self.pred_err, 4)}
