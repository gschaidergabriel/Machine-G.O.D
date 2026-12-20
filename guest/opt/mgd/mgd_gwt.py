#!/usr/bin/env python3
"""Machine God GWT: Python port of OMEGA's Go Global Workspace (omega_gwt_{competition,attribution,credit,gap,registry}.go).
Competition (4 hurdles), content attribution + soft credit as the teaching signal, gap prior, lane/class registry.
Spec and what was skipped: docs/GWT_PORT.md. Constants are copied from the Go source. State: table mgd_gwt_kv in the guest unified.db.
Mode off|shadow|active, default shadow (compute + record, inject nothing)."""
import functools, hashlib, json, math, os, re, sqlite3, threading, time

# ---------------------------------------------------------------- constants (Go values)
WEIGHT_RELEVANCE, WEIGHT_NOVELTY, WEIGHT_LEARNED = 0.70, 0.10, 0.20
try:
    import mgd_overlay_live as _OL          # accepted loop overlays (docs/72h/LOOP.md); without overlay every get() returns its default
except ImportError:                          # organ file shipped alone: behaviour unchanged
    class _OL:
        get = staticmethod(lambda organ, key, default=None, **kw: default)

RELATIVE_THRESHOLD, FLOOR, MIN_COVERED_WORDS, EIGEN_MIN, OFFER_MAX = 0.50, 0.08, 2, 0.30, 3
ALPHA_UP, ALPHA_DOWN, DECAY, LEARN_MIN = 0.30, 0.15, 0.98, 0.02
NOVELTY_K, NOVELTY_WINDOW = 0.6, 50
SHORT_WORD_MAX, STEM_THRESHOLD, INNER_THRESHOLD = 4, 6, 5
ATTR_MIN_NULL, ATTR_RING_MAX, ATTR_RECENT_MAX, ATTR_QUANTILE, ATTR_BOOSTS_MAX = 20, 256, 50, 0.95, 256
CREDIT_WINDOW, CREDIT_REVERT_FRAC, CREDIT_MIN_BASELINE, CREDIT_SHARPEN, CREDIT_KEEP_MIN = 60, 0.60, 0.05, 2.0, 0.15
SURPRISE_MAX, PAYLOAD_MAX = 4096, 600
PARAMS = {"alpha_up": ALPHA_UP, "alpha_down": ALPHA_DOWN, "decay": DECAY, "learn_min": LEARN_MIN, "credit_keep_min": CREDIT_KEEP_MIN,
          "novelty_window": NOVELTY_WINDOW, "gap_ignorance_w": 0.0, "gap_surprise_w": 0.0, "gap_staleness_w": 0.0}  # gen0: gap prior is identity

# ---------------------------------------------------------------- words
_STOP = set(("""aber alle allem allen aller alles also andere anderem anderen anderer anderes
auch auf aus bei beim bin bist bitte damit dann darf das dass dem den der des
deshalb dich die dies diese diesem diesen dieser dieses dir doch dort du durch
ein eine einem einen einer eines einfach er es etwa etwas euch fuer fur gab
geben gibt hab habe haben hat hatte hier ich ihm ihn ihnen ihr ihre im in ist
kann kein keine koennen konnen mach machen man mehr mein mich mir mit muss
musst nach nicht noch nur ob oder ohne sehr sein seine sich sie sind so soll
sollen sondern ueber uber um und uns unser unter viel vom von vor waere ware
war waren was wann warum weil welche welchem welchen welcher welches wenn wer
werden wie wieder wir wird wo wurde wurden zu zum zur zwar""" + " " + """about after all also and any are because been but can could did does for from
get has have her him his how into its just may more most not now off once only
other our out over please she should some such than that the their them then
there these they this those very was were what when where which while who why
will with would you your""").split())
_WORD = re.compile(r"[a-z0-9_-]{3,}")
_FOLD = {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}


def fold(s):
    s = (s or "").lower()
    for a, b in _FOLD.items():
        s = s.replace(a, b)
    return s


def content_words(text):
    seen, out = set(), []
    for w in _WORD.findall(fold(text)):
        for c in [w] + [p for p in re.split(r"[-_]", w) if len(p) >= 3]:
            if c in _STOP or c in seen:
                continue
            seen.add(c)
            out.append(c)
    return out


def token_set(text):
    return set(content_words(text))


_DE_MARK = ("ung", "heit", "keit", "schaft", "lich", "isch", "chen", "lein", "sch", "tz", "pf", "ae", "oe", "ue")
_EN_SUFFIX = ("ing", "ness", "ment", "able", "ible", "ful", "ous", "ity", "ize", "ise", "ally", "ship", "ed", "ly")
_EN_WORDS = set("""system memory file files answer question model models prompt candidate
candidates score value state store data test tests code error config setting settings server client
network report result results user users task tasks goal goals turn turns time day week month
budget cost token tokens flag flags default channel event events signal signals learn learned
context source sources window ring world work works working list path paths run runs build""".split())


def is_english_token(w):  # simple heuristic, as in Go (German markers win over English)
    if w in _EN_WORDS:
        return True
    if len(w) < 5 or any(g in w for g in _DE_MARK):
        return False
    return w.endswith(_EN_SUFFIX) or "th" in w or "wh" in w or "ght" in w


def _word_start(word, hay):  # \b or after a -/_ ; re.ASCII = Go's ASCII \b
    return re.search(r"(?:\b|[a-z0-9]*[_-])" + re.escape(word), hay, re.ASCII) is not None


def covers(word, hay):
    """Three tiers (donor _deckt); English tokens never stem-trimmed when attribution is on."""
    if not word:
        return False
    if attribution_on() and is_english_token(word):
        if len(word) < SHORT_WORD_MAX:
            return re.search(r"\b" + re.escape(word) + r"\b", hay, re.ASCII) is not None
        return _word_start(word, hay)
    if len(word) < SHORT_WORD_MAX:
        return re.search(r"\b" + re.escape(word) + r"\b", hay, re.ASCII) is not None
    if len(word) < STEM_THRESHOLD:
        return _word_start(word, hay)
    stem = word[:-2]
    return _word_start(stem, hay) if len(stem) < INNER_THRESHOLD else stem in hay


def relevance(payload, words):
    hay = fold(payload)
    if not words or not hay.strip():
        return 0.0, 0
    n = sum(1 for w in words if covers(w, hay))
    if len(words) >= MIN_COVERED_WORDS and n < MIN_COVERED_WORDS:
        return 0.0, n
    return n / len(words), n


def eigenanteil(payload, words):
    own = content_words(payload)
    if not own:
        return 0.0
    asked = set(words)
    return sum(1 for w in own if w not in asked) / len(own)


def novelty(cid, recent):
    return 1.0 if recent is None else 1.0 / (1.0 + NOVELTY_K * recent.get(cid, 0))


def boost_key(word, cid):
    return word + "\x00" + cid


def learned(cid, words, boosts):
    if not boosts or not words:
        return 0.0
    vs = [boosts[boost_key(w, cid)] for w in words if boost_key(w, cid) in boosts]
    return sum(vs) / len(vs) if vs else 0.0


def weights(has_history, has_learned):
    r, n, l = WEIGHT_RELEVANCE, WEIGHT_NOVELTY, WEIGHT_LEARNED
    if not has_history:
        r, n = r + n, 0.0
    if not has_learned:
        r, l = r + l, 0.0
    return r, n, l


def compete(cands, prompt, recent=None, boosts=None, prior=None):
    """Score every candidate, rank by value (stable), 4 hurdles, cap OFFER_MAX. Returns scored dicts in rank order."""
    words = content_words(prompt)
    wr, wn, wl = weights(bool(recent), bool(boosts))
    scored = []
    for c in cands:
        lex, _ = relevance(c.get("payload", ""), words)
        rel = max(lex, float(c.get("retrieval_relevance") or 0.0))
        nov, lrn = novelty(c["id"], recent), learned(c["id"], words, boosts)
        val = wr * rel + wn * nov + wl * lrn
        if prior is not None:
            val *= 1 + prior(c)
        scored.append({"cand": c, "relevance": rel, "lexical": lex, "novelty": nov, "learned": lrn,
                       "own": eigenanteil(c.get("payload", ""), words), "value": val, "rank": 0, "distance": 0.0, "admitted": False, "reject": ""})
    scored.sort(key=lambda s: -s["value"])  # stable
    for i, s in enumerate(scored):
        s["rank"] = i + 1
        s["reject"] = "no_relevance" if s["relevance"] <= 0 else "below_floor" if s["value"] < FLOOR else "echo" if s["own"] < EIGEN_MIN else ""
        s["admitted"] = s["reject"] == ""
    best = max([s["value"] for s in scored if s["admitted"]] or [0.0])
    for s in scored:
        if best > 0:
            s["distance"] = s["value"] / best
        if s["admitted"] and s["value"] < RELATIVE_THRESHOLD * best:
            s["admitted"], s["reject"] = False, "relative"
    k = 0
    for s in scored:
        if s["admitted"]:
            k += 1
            if k > OFFER_MAX:
                s["admitted"], s["reject"] = False, "cap"
    return scored


# ---------------------------------------------------------------- flags
_credit_override = ""


def credit_mode():
    if _credit_override:
        return _credit_override
    m = os.environ.get("OMEGACV1_GWT_CREDIT", "").strip().lower()
    return m if m in ("off", "hard", "soft") else "soft"  # Go integ3 default; OMEGACV1_GWT_CREDIT=off is the kill switch


def set_credit_mode(m):
    global _credit_override
    _credit_override = m or ""


def attribution_on():
    return os.environ.get("OMEGACV1_GWT_ATTRIBUTION", "").strip().lower() == "on" or credit_mode() != "off"


def bus_mode(name):
    master = os.environ.get("OMEGACV1_GWT_BUS", "").strip().lower()
    if master == "off":
        return "off"
    v = os.environ.get("OMEGACV1_GWT_BUS_" + name.upper(), "").strip().lower() or master
    return "shadow" if v in ("shadow", "on") else "off"


# ---------------------------------------------------------------- bandit + attribution + soft credit
def _scale_words(state, words):
    """synaptic scaling (Turrigiano 2008), only with the live overlay gwt.scale_target: the summed boost of one word over all candidates stays <= target, relative strengths kept"""
    tgt = _OL.get("gwt", "scale_target", None)
    if not tgt:
        return
    b = state["boosts"]
    for w in words:
        pre = w + "\x00"
        ks = [k for k in b if k.startswith(pre)]
        tot = sum(b[k]["boost"] for k in ks)
        if tot > tgt:
            f = tgt / tot
            for k in ks:
                b[k]["boost"] *= f


def apply_reward(p, state, words, cid, cited, now):
    au, ad = _OL.get("gwt", "alpha_up", p["alpha_up"]), _OL.get("gwt", "alpha_down", p["alpha_down"])
    for w in words:
        e = state["boosts"].setdefault(boost_key(w, cid), {"boost": 0.0, "n": 0, "rewarded": 0, "ts": ""})
        e["boost"] += au * (1.0 - e["boost"]) if cited else -ad * e["boost"]
        e["boost"] = min(1.0, max(0.0, e["boost"]))
        e["n"] += 1
        e["rewarded"] += 1 if cited else 0
        e["ts"] = now
    _scale_words(state, words)


def apply_credit(p, state, words, cid, credit, now):
    au, ad = _OL.get("gwt", "alpha_up", p["alpha_up"]), _OL.get("gwt", "alpha_down", p["alpha_down"])
    for w in words:
        e = state["boosts"].setdefault(boost_key(w, cid), {"boost": 0.0, "n": 0, "rewarded": 0, "ts": ""})
        e["boost"] += au * credit * (1.0 - e["boost"]) - ad * (1.0 - credit) * e["boost"]
        e["boost"] = min(1.0, max(0.0, e["boost"]))
        e["n"] += 1
        e["rewarded"] += 1 if credit >= 0.5 else 0
        e["ts"] = now
    _scale_words(state, words)


def attribution(payload, answer):
    if not payload or not answer:
        return 0, 0
    n = len(payload & answer)
    return n / len(payload), n


def _p95_idx(n):
    return min(n - 1, max(0, int(ATTR_QUANTILE * n + 0.999999) - 1))


def null_p95(ring, answer):
    vals = sorted(attribution(p, answer)[0] for p in ring if p)
    return (vals[_p95_idx(len(vals))], len(vals)) if vals else (0, 0)


def set_key(s):
    return hashlib.sha256("\x00".join(sorted(s)).encode()).hexdigest()[:16]


def _idf(ring):
    df = {}
    for p in ring:
        for t in p:
            df[t] = df.get(t, 0) + 1
    n = len(ring)
    return lambda t: math.log((n + 1) / (df.get(t, 0) + 1))


def explained_score(p, answer, holders, idf):
    mass = got = 0.0
    ov = 0
    for t in p:
        w = max(0.0, idf(t))
        mass += w
        if t in answer:
            ov += 1
            got += w / max(1, holders.get(t, 1))
    return (got / mass if mass > 0 else 0), ov


def soft_credits(cur, answer, null_pool):
    """Credit per current payload: explaining-away + IDF, scaled by the null median..p95. known=False: null pool too small (no update)."""
    credits, overlaps = [0.0] * len(cur), [0] * len(cur)
    idf = _idf(list(null_pool) + list(cur))
    holders = {}
    for p in cur:
        for t in p:
            holders[t] = holders.get(t, 0) + 1
    scores = []
    for i, p in enumerate(cur):
        s, overlaps[i] = explained_score(p, answer, holders, idf)
        scores.append(s)
    if len(null_pool) < ATTR_MIN_NULL:
        return credits, overlaps, False
    nvals = sorted(explained_score(r, answer, {t: holders.get(t, 0) + 1 for t in r}, idf)[0] for r in null_pool if r)
    if len(nvals) < ATTR_MIN_NULL:
        return credits, overlaps, False
    med, p95 = nvals[len(nvals) // 2], nvals[_p95_idx(len(nvals))]
    den = max(p95 - med, 1e-9)
    for i in range(len(cur)):
        if overlaps[i] >= MIN_COVERED_WORDS:
            credits[i] = min(1.0, max(0.0, (scores[i] - med) / den)) ** CREDIT_SHARPEN
    return credits, overlaps, True


class CreditMonitor:
    """Soft -> hard revert: rolling mean of admitted credit fell below 60% of its own peak."""

    def __init__(self):
        self.win, self.peak, self.tripped = [], 0.0, ""

    def observe(self, mean):
        self.win.append(mean)
        if len(self.win) > CREDIT_WINDOW:
            self.win.pop(0)
        if len(self.win) < CREDIT_WINDOW:
            return ""
        cur = sum(self.win) / len(self.win)
        self.peak = max(self.peak, cur)
        if self.peak >= CREDIT_MIN_BASELINE and cur < CREDIT_REVERT_FRAC * self.peak:
            self.tripped = "admitted-credit window mean fell below 60% of its peak"
            return self.tripped
        return ""


def _cap_boosts(boosts, mx):
    if len(boosts) <= mx:
        return
    for k in sorted(boosts, key=lambda k: (-boosts[k]["boost"], _neg(boosts[k]["ts"]), k))[mx:]:
        del boosts[k]


def _neg(ts):  # newer ts first: invert the string order
    return tuple(-ord(c) for c in ts)


# ---------------------------------------------------------------- gap prior (grf2)
class GapEvidence:
    """The three typed epistemic gaps; None = UNKNOWN (contributes nothing)."""

    def __init__(self, entries, broadcast, window, surprise):
        self.entries, self.broadcast, self.window, self.surprise = entries, broadcast, window, surprise

    def ignorance(self, cid, words):
        vs = []
        for w in words:
            e = self.entries.get(boost_key(w, cid))
            if e is None:
                continue
            a, b = 1.0 + e["rewarded"], max(1.0, 1.0 + e["n"] - e["rewarded"])
            vs.append(12 * a * b / ((a + b) * (a + b) * (a + b + 1)))
        return sum(vs) / len(vs) if vs else None

    def surprise_of(self, cid):
        return self.surprise.get(cid)

    def staleness(self, cid):
        if self.window <= 0:
            return None
        for j in range(len(self.broadcast) - 1, -1, -1):
            if self.broadcast[j] == cid:
                return (len(self.broadcast) - 1 - j) / self.window
        return 1.0 if len(self.broadcast) >= self.window else None


def gap_prior(params, ev, words, stats):
    def prior(c):
        total = 0.0
        for k, (w, get) in enumerate(((params["gap_ignorance_w"], lambda: ev.ignorance(c["id"], words)),
                                      (params["gap_surprise_w"], lambda: ev.surprise_of(c["id"])),
                                      (params["gap_staleness_w"], lambda: ev.staleness(c["id"])))):
            if w <= 0:
                continue
            v = get()
            if v is None or v != v:
                if stats is not None:
                    stats["unknown"][k] += 1
                continue
            if stats is not None:
                stats["measured"][k] += 1
            total += w * v
        return total
    return prior


# ---------------------------------------------------------------- lanes + registry
LANES = ("content", "percept", "thought", "control", "state", "veto", "rpc", "act", "audit")


def lane_competes(lane):
    return lane in ("content", "percept", "thought")


def class_lane_ok(cls, lane):
    if cls in ("", "candidate"):
        return lane_competes(lane)
    return {"state": lane == "state", "control": lane == "control", "request": lane == "rpc", "response": lane == "rpc",
            "proposal": lane == "act", "verdict": lane == "act", "event": lane in ("veto", "audit")}.get(cls, False)


def _pub(producer, lane, component, note="", prefix=False):
    return {"producer": producer, "prefix": prefix, "component": component, "lane": lane, "note": note}


# seeds: the guest's own producers (frank3_gwt.PRODUCERS); lane is a seed as in Go (a property of the kind later)
PUBLISHERS = [_pub("hook", "content", "hooks", "prompt-hook candidates"), _pub("grid", "percept", "grid", "GRID v2 shadow lane state"),
              _pub("strain", "percept", "strain", "STRAIN vector"), _pub("reflector", "thought", "reflector", "reflection lessons"),
              _pub("improver", "percept", "improver", "DB-improver probe/health regression"), _pub("retrieval", "content", "retrieval", "memory retrieval"),
              _pub("bridge", "content", "bridge", "bridge/handoff candidates"), _pub("agent", "content", "agent", "agent tool results"),
              _pub("omega", "content", "omega", "OMEGA outbox (untrusted, advisory)"), _pub("organ", "percept", "organs", "organ ticks"),
              _pub("model:", "content", "model_gateway", "validated model output; producer = model: + model id", prefix=True)]
ROUTES = {"publish": "gwt.publish() -> pending (envelope: producer, age, cost)", "extra:grid": "grid v2 shadow lane state",
          "extra:strain": "STRAIN vector", "extra:reflection": "reflector lessons", "extra:improver": "DB-improver probe/health regression",
          "extra:omega": "OMEGA outbox via wire-format inbox (untrusted, advisory)", "extra:net": "netaware change-gated environment candidate",
          "extra:grid_antrieb": "grid_antrieb warnings / offers / tone change"}
ROUTE_LANES = {"publish": "content", "extra:grid": "percept", "extra:strain": "percept", "extra:reflection": "thought", "extra:improver": "percept",
               "extra:omega": "content", "extra:net": "percept", "extra:grid_antrieb": "percept"}


class Registry:
    def __init__(self):
        self.publishers = [dict(p) for p in PUBLISHERS]
        self.routes = {r: (ROUTE_LANES[r], doc) for r, doc in ROUTES.items()}
        self.route_lanes = dict(ROUTE_LANES)
        self.kind_reg = {}

    def register_kind(self, kind, lane, cls, publishers):
        """None on success (identical re-register is a no-op), else an error string (fail closed)."""
        if not kind or not kind.strip() or any(c in kind for c in "# \t\n"):
            return "gwt kind %r: empty or contains '#' or whitespace" % kind
        if cls in ("", "candidate"):
            return "gwt kind %s: candidates are registered by producer, not by kind" % kind
        if not class_lane_ok(cls, lane):
            return "gwt kind %s: class %r cannot ride lane %s" % (kind, cls, lane)
        if not publishers:
            return "gwt kind %s: needs at least one publisher" % kind
        spec = {"kind": kind, "lane": lane, "cls": cls, "publishers": list(publishers)}
        old = self.kind_reg.get(kind)
        if old is not None:
            return None if old == spec else "gwt kind %s: already registered with a different spec" % kind
        self.kind_reg[kind] = spec
        return None

    def allows(self, kind, producer):
        k = self.kind_reg.get(kind)
        return bool(k) and producer in k["publishers"]

    def kinds(self):
        return [self.kind_reg[k] for k in sorted(self.kind_reg)]

    def publisher_for(self, producer):
        for p in self.publishers:
            if not p["prefix"] and p["producer"] == producer:
                return p
        for p in self.publishers:
            if p["prefix"] and producer.startswith(p["producer"]):
                return p
        return None

    def validate(self):
        out, seen = [], set()
        for s in self.publishers:
            if not s["producer"] or not s["component"]:
                out.append("publisher %r: producer and component are required" % s["producer"])
            elif not lane_competes(s["lane"]):
                out.append("publisher %r: candidate lane %s does not compete" % (s["producer"], s["lane"]))
            elif s["producer"] in seen:
                out.append("publisher %r registered twice" % s["producer"])
            seen.add(s["producer"])
            for o in self.publishers:
                if s["prefix"] and not o["prefix"] and o["producer"].startswith(s["producer"]):
                    out.append("publisher prefix %r shadows %r" % (s["producer"], o["producer"]))
        for r in self.routes:
            if not lane_competes(self.route_lanes.get(r, "")):
                out.append("route %r has no competing lane" % r)
        for r in self.route_lanes:
            if r not in self.routes:
                out.append("lane table names route %r that the route table does not" % r)
        for k in self.kinds():
            if not class_lane_ok(k["cls"], k["lane"]) or not k["publishers"]:
                out.append("kind %s: class %r / lane %s / publishers %d invalid" % (k["kind"], k["cls"], k["lane"], len(k["publishers"])))
        return sorted(out)


_REG = Registry()


def lane_of(cand):
    """Explicit valid lane, else the lane of the candidate's producer, else content."""
    if cand.get("lane") in LANES:
        return cand["lane"]
    p = _REG.publisher_for(cand.get("producer") or "")
    return p["lane"] if p else "content"


# ---------------------------------------------------------------- store
def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class Store:
    """Boosts, broadcast window and attribution aggregates in mgd_gwt_kv(k, v) of the guest unified.db; null ring and surprise are RAM only."""

    def __init__(self, db_path, params=None):
        self.path = db_path
        self.params = dict(PARAMS, **(params or {}))
        self.null_ring, self.null_keys, self.surprise = [], [], {}
        self.last_credit, self.last_gap = [], None
        self.monitor = CreditMonitor()
        self.registry = _REG
        self._lock = threading.RLock()
        with self._db() as c:
            c.execute("create table if not exists mgd_gwt_kv(k text primary key, v text not null)")

    def _bio_get(self):
        """Lazy bio state (docs/BIO_GWT_SPEC.md). None when MGD_BIO=off or the module cannot load: the Store then behaves exactly as before."""
        if os.environ.get("MGD_BIO", "").strip().lower() == "off":
            return None
        if getattr(self, "_bio", None) is None:
            try:
                import mgd_bio
                b = mgd_bio.Bio()
                snap = self._get("bio")
                if snap:
                    b.restore(snap)
                self._bio = b
            except Exception:
                self._bio = False
        return self._bio or None

    def _bio_save(self, b):
        try:
            self._put("bio", b.snapshot())
        except Exception:
            pass

    def _db(self):
        c = sqlite3.connect(self.path, timeout=5)
        c.execute("pragma busy_timeout=5000")
        return _Ctx(c)

    def _get(self, k, default=None):
        with self._db() as c:
            r = c.execute("select v from mgd_gwt_kv where k=?", (k,)).fetchone()
        return json.loads(r[0]) if r else default

    def _put(self, k, v):
        with self._db() as c:
            c.execute("insert into mgd_gwt_kv(k, v) values(?, ?) on conflict(k) do update set v=excluded.v", (k, json.dumps(v)))

    def _load(self):
        st = self._get("state") or {}
        st.setdefault("schema", "mgd.gwt/v1")
        st.setdefault("revision", 0)
        st.setdefault("boosts", {})
        st.setdefault("broadcast", [])
        return st

    def _save(self, st):
        st["revision"] += 1
        self._put("state", st)

    def get_state(self):
        with self._lock:
            return self._load()

    def read_for_scoring(self):
        st = self.get_state()
        recent = {}
        for i in st["broadcast"]:
            recent[i] = recent.get(i, 0) + 1
        boosts = {k: e["boost"] for k, e in st["boosts"].items() if e["boost"] >= self.params["learn_min"]}
        return recent or None, boosts or None

    def record_broadcast(self, ids):
        clean = [i.strip() for i in ids if isinstance(i, str) and i.strip()]
        if not clean:
            return
        with self._lock:
            st = self._load()
            st["broadcast"] = (st["broadcast"] + clean)[-int(self.params["novelty_window"]):]
            self._save(st)

    def _record_surprise(self, cid, e):
        if cid not in self.surprise and len(self.surprise) >= SURPRISE_MAX:
            self.surprise = {}  # crude bound: everything returns to UNKNOWN, never a fabricated value
        self.surprise[cid] = e

    def learn(self, prompt, ids, answer):
        """Legacy teaching signal: reward iff the answer literally contains the candidate id."""
        words = content_words(prompt)
        res = {"cited": [], "uncited": [], "words": len(words)}
        ids = [i.strip() for i in ids if isinstance(i, str) and i.strip()]
        if not ids or not words:
            return res
        p = self.params
        with self._lock:
            st = self._load()
            for e in st["boosts"].values():
                e["boost"] *= p["decay"]
            folded, now = fold(answer), _now()
            for cid in ids:
                cited = bool(folded) and fold(cid) in folded
                res["cited" if cited else "uncited"].append(cid)
                if p["gap_surprise_w"] > 0:
                    pred = sum(st["boosts"].get(boost_key(w, cid), {"boost": 0.0})["boost"] for w in words) / len(words)
                    self._record_surprise(cid, abs((1.0 if cited else 0.0) - pred))
                apply_reward(p, st, words, cid, cited, now)
            st["boosts"] = {k: e for k, e in st["boosts"].items() if e["boost"] >= p["learn_min"]}
            self._save(st)
        return res

    def learn_turn(self, prompt, cands, answer):
        if attribution_on():
            return self.learn_candidates(prompt, cands, answer)
        return self.learn(prompt, [c.get("id", "") for c in cands], answer)

    def learn_candidates(self, prompt, cands, answer):
        """Content-attribution teaching signal (hard: att > null p95; soft: graded credit). Unknown null => no update."""
        words = content_words(prompt)
        res = {"cited": [], "uncited": [], "words": len(words)}
        valid = [dict(c, id=c["id"].strip()) for c in cands if isinstance(c.get("id"), str) and c["id"].strip()]
        if not valid or not words:
            return res
        p = self.params
        with self._lock:
            st = self._load()
            ans = token_set(answer)
            cur = [token_set(c.get("payload", "")) for c in valid]
            cur_keys = {set_key(s) for s in cur}
            pool = [r for r, k in zip(self.null_ring, self.null_keys) if k not in cur_keys]  # a recurring candidate is not its own null
            p95, null_n = null_p95(pool, ans)
            null_known = null_n >= ATTR_MIN_NULL
            folded = fold(answer)
            soft = credit_mode() == "soft"
            cred, _, soft_known = soft_credits(cur, ans, pool) if soft else ([], [], False)
            turn = {"admitted": len(valid), "sources": {}, "used_att": 0, "used_id": 0, "unknown": 0, "null_n": null_n, "null_p95": p95}
            verdicts = []  # (id, known, used, credit)
            for i, c in enumerate(valid):
                src = (c.get("source") or "").strip() or (c["id"].split(":", 1)[0] if ":" in c["id"][1:] else "unknown")
                turn["sources"][src] = turn["sources"].get(src, 0) + 1
                id_cited = bool(folded) and fold(c["id"]) in folded
                att, ov = attribution(cur[i], ans)
                if soft and id_cited:
                    turn["used_id"] += 1
                    verdicts.append((c["id"], True, True, 1.0))
                elif soft and not soft_known:
                    turn["unknown"] += 1
                    verdicts.append((c["id"], False, False, 0.0))
                elif soft:
                    turn["used_att"] += cred[i] >= 0.5
                    verdicts.append((c["id"], True, cred[i] >= 0.5, cred[i]))
                elif id_cited:
                    turn["used_id"] += 1
                    verdicts.append((c["id"], True, True, 0.0))
                elif not null_known:
                    turn["unknown"] += 1
                    verdicts.append((c["id"], False, False, 0.0))
                else:
                    used = ov >= MIN_COVERED_WORDS and att > p95
                    turn["used_att"] += used
                    verdicts.append((c["id"], True, used, 0.0))
            any_known = any(v[1] for v in verdicts)
            if any_known:
                q, bio = p, self._bio_get()
                if bio is not None:  # neuromodulated learning rate (shadow: observe only; on: scale alpha); see docs/BIO_GWT_SPEC.md
                    try:
                        kn = [v for v in verdicts if v[1]]
                        pred = sum(sum(st["boosts"].get(boost_key(w, v[0]), {"boost": 0.0})["boost"] for w in words) / len(words) for v in kn) / len(kn)
                        sc = bio.alpha_scale()
                        if sc != 1.0:
                            q = dict(p, alpha_up=min(1.0, p["alpha_up"] * sc), alpha_down=min(1.0, p["alpha_down"] * sc))
                        bio.after_learn(pred, sum((v[3] if soft else (1.0 if v[2] else 0.0)) for v in kn) / len(kn), len(kn))
                    except Exception:
                        q = p
                for e in st["boosts"].values():
                    e["boost"] *= p["decay"]
                now = _now()
                for cid, known, used, cr in verdicts:
                    if not known:
                        continue
                    res["cited" if used else "uncited"].append(cid)
                    (apply_credit(q, st, words, cid, cr, now) if soft else apply_reward(q, st, words, cid, used, now))
                keep = p["credit_keep_min"] if soft else p["learn_min"]
                st["boosts"] = {k: e for k, e in st["boosts"].items() if e["boost"] >= keep}
            ag = st.setdefault("attribution", {"turns": 0, "admitted": 0, "used_att": 0, "used_id": 0, "unknown": 0, "sources": {}, "recent": []})
            ag["turns"] += 1
            for k in ("admitted", "used_att", "used_id", "unknown"):
                ag[k] += turn[k]
            for k, n in turn["sources"].items():
                ag["sources"][k] = ag["sources"].get(k, 0) + n
            if not turn["unknown"]:
                del turn["unknown"]
            ag["recent"] = (ag["recent"] + [turn])[-ATTR_RECENT_MAX:]
            if soft and any_known:
                known_cr = [v[3] for v in verdicts if v[1]]
                mean = sum(known_cr) / len(known_cr)
                self.last_credit = [v[3] for v in verdicts]
                ag["credit_turns"] = ag.get("credit_turns", 0) + 1
                ag["credit_sum"] = ag.get("credit_sum", 0.0) + mean
                why = self.monitor.observe(mean)
                if why:  # auto-revert soft -> hard, drop what was learned under soft
                    set_credit_mode("hard")
                    st["boosts"] = {}
                    ag["credit_reverted"] = why
            have = set(self.null_keys)
            for s in cur:  # feed the null AFTER scoring: it only ever holds other turns
                k = set_key(s)
                if k in have or not s:
                    continue
                have.add(k)
                self.null_ring.append(s)
                self.null_keys.append(k)
            self.null_ring, self.null_keys = self.null_ring[-ATTR_RING_MAX:], self.null_keys[-ATTR_RING_MAX:]
            _cap_boosts(st["boosts"], ATTR_BOOSTS_MAX)
            bio = self._bio_get()
            if bio is not None and st["boosts"]:
                try:
                    sc = bio.homeo({k: e["boost"] for k, e in st["boosts"].items()})
                    if sc is not None:
                        st["boosts"] = {k: dict(st["boosts"][k], boost=v) for k, v in sc.items() if k in st["boosts"]}
                    self._bio_save(bio)
                except Exception:
                    pass
            self._save(st)
        return res

    # ---- mode + cycle
    def mode(self):
        m = os.environ.get("MGD_GWT_MODE", "").strip().lower()
        if m in ("off", "shadow", "active"):
            return m
        return self._get("mode", "shadow")

    def set_mode(self, m):
        if m in ("off", "shadow", "active"):
            self._put("mode", m)
        return self.mode()

    def cycle(self, prompt, cands, budget_tokens=None):
        """One competition over the competing lanes. shadow: record broadcast, inject nothing; active: one 'GWT: ...' line; off: nothing."""
        mode = self.mode()
        out = {"mode": mode, "injected": False, "line": "", "selected": [], "scored": [], "excluded": {}}
        if mode == "off":
            return out
        pool = []
        for c in cands:
            lane = lane_of(c)
            if lane_competes(lane):
                pool.append(c)
            else:
                out["excluded"][lane] = out["excluded"].get(lane, 0) + 1
        recent, boosts = self.read_for_scoring()
        prior, p = None, self.params
        if p["gap_ignorance_w"] > 0 or p["gap_surprise_w"] > 0 or p["gap_staleness_w"] > 0:
            st = self.get_state()
            ev = GapEvidence(st["boosts"], st["broadcast"], int(p["novelty_window"]), dict(self.surprise))
            self.last_gap = {"measured": [0, 0, 0], "unknown": [0, 0, 0]}
            prior = gap_prior(p, ev, content_words(prompt), self.last_gap)
        bio = self._bio_get()
        if bio is not None:
            try:
                hp = bio.habit_prior()
                if hp is not None:
                    prior = (lambda c, _p=prior: (1 + (_p(c) if _p else 0.0)) * (1 + hp(c)) - 1)
            except Exception:
                pass
        scored = compete(pool, prompt, recent, boosts, prior)
        out["scored"] = scored
        if bio is not None:
            try:
                out["bio"] = bio.after_scoring(scored)
            except Exception as e:
                out["bio"] = {"error": str(e)[:80]}
        used = 0
        for s in scored:
            if not s["admitted"]:
                continue
            cost = max(1, len(s["cand"].get("payload", "")) // 4)
            if budget_tokens is not None and out["selected"] and used + cost > budget_tokens:
                break
            used += cost
            out["selected"].append(s["cand"])
        if bio is not None and out["selected"]:
            try:
                out["selected"] = bio.select(out["selected"])
                self._bio_save(bio)
            except Exception:
                pass
        if out["selected"]:
            self.record_broadcast([c["id"] for c in out["selected"]])
            if mode == "active":
                line = "GWT: " + " | ".join("[%s] %s" % (c["id"], c.get("payload", "")[:PAYLOAD_MAX].replace("\n", " ")) for c in out["selected"])
                out["line"], out["injected"] = line[:260], True
        return out

    def status(self):
        st = self.get_state()
        ag = st.get("attribution") or {}
        return {"mode": self.mode(), "registry_problems": self.registry.validate(),
                "lanes": {"all": list(LANES), "competing": [l for l in LANES if lane_competes(l)]},
                "attribution_on": attribution_on(), "credit_mode": credit_mode(),
                "state": {"broadcast": len(st["broadcast"]), "revision": st["revision"], "boosts": len(st["boosts"]),
                          "turns": ag.get("turns", 0), "used_att": ag.get("used_att", 0), "used_id": ag.get("used_id", 0),
                          "unknown": ag.get("unknown", 0), "credit_reverted": ag.get("credit_reverted", "")},
                "null_ring": len(self.null_ring), "params": dict(self.params), "last_gap": self.last_gap}


class _Ctx:
    """sqlite connection as a context manager that commits AND closes (sqlite3's own `with` only commits)."""

    def __init__(self, c):
        self.c = c

    def __enter__(self):
        return self.c

    def __exit__(self, *a):
        try:
            self.c.commit() if a[0] is None else self.c.rollback()
        finally:
            self.c.close()
