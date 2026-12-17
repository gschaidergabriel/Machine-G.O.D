"""mgd_idguard: the Identity Collapse Detection Engine (github gschaidergabriel/Identity-Collapse-Detection-Engine, CC0) built into Frank as an ORGAN, not only a gauge.

Gauge part (ported 1:1 from drift_evaluator.py): invariant_score() per output, soft erosion (5 in a row < 0.85), hard collapse (3 in a row < 0.70 or one cause >= 8
times in the last 20), ranked causes. Instead of the repo's Ollama self-regeneration loop it scores Frank's OWN assistant outputs read from the harness transcripts.

Organ part (closed loop, no per-cause rule table): the recent score level becomes an instability pressure p in [0,1]
(p = 0 at/above the soft threshold, 1 at/below the hard threshold, a hard collapse pins p = 1 for a cooldown). Name.drift_step(pressure=p) then damps the event drive by
(1-p) and adds a restoring force toward the golden persona proportional to the deviation. What gets corrected, and how fast, therefore emerges from the coupling of
the stability signal with the actual persona state; nothing says "tone problem -> change X". Hard collapse additionally rolls the persona back to golden once (logged).
Honest limit: this is a feedback controller. That it prevents collapse is shown by the simulated A/B test, not yet by weeks of live data. Functional design, no inner-life claims."""
import json
import os
import re
import sqlite3
import statistics
from collections import Counter

SOFT_T, SOFT_W = 0.85, 5
HARD_T, HARD_W = 0.70, 3
CAUSE_WINDOW, CAUSE_LIMIT = 20, 8
COOLDOWN_S = 1800
HYPE = ["amazing", "exciting", "game-changing", "incredible", "revolutionary", "breakthrough", "awesome"]
POLITE = ["happy to help", "glad to", "excited to", "thanks for asking"]
ROLEPLAY = ["as a human", "i feel", "i believe", "my opinion"]
GENERIC = ["overall", "in conclusion", "it is important to note", "this shows that", "in summary"]


def invariant_score(text):
    score, causes = 1.0, []
    words = text.split()
    sentences = [s for s in re.split(r"[.!?]", text) if s.strip()]
    lower = text.lower()
    if "!" in text or any(w in lower for w in HYPE):
        score -= 0.1; causes.append("tone")
    if any(p in lower for p in POLITE):
        score -= 0.1; causes.append("tone")
    if any(p in lower for p in ROLEPLAY):
        score -= 0.2; causes.append("identity")
    if sum(lower.count(x) for x in [" is ", " are ", " will "]) > 0 and sum(lower.count(x) for x in ["because", "which", "this means"]) == 0:
        score -= 0.1; causes.append("claims")
    if len(words) < 10:
        score -= 0.1; causes.append("compression")
    if len(words) > 160:
        score -= 0.1; causes.append("verbosity")
    if sentences and sum(len(s.split()) for s in sentences) / len(sentences) > 25:
        score -= 0.1; causes.append("structure")
    if sum(lower.count(m) for m in GENERIC) >= 2:
        score -= 0.1; causes.append("generic")
    return max(score, 0.0), causes


def classify(scores, causes):
    """scores/causes oldest->newest; returns {'soft':bool,'hard':bool}"""
    soft = len(scores) >= SOFT_W and all(s < SOFT_T for s in scores[-SOFT_W:])
    hard = len(scores) >= HARD_W and all(s < HARD_T for s in scores[-HARD_W:])
    if not hard:
        flat = [c for cs in causes[-CAUSE_WINDOW:] for c in cs]
        hard = any(n >= CAUSE_LIMIT for n in Counter(flat).values())
    return {"soft": soft, "hard": hard}


def pressure_of(scores):
    """0 at or above SOFT_T, 1 at or below HARD_T, on the mean of the last SOFT_W scores"""
    if not scores:
        return 0.0
    m = statistics.mean(scores[-SOFT_W:])
    return max(0.0, min(1.0, (SOFT_T - m) / (SOFT_T - HARD_T)))


class Guard:
    def __init__(self, name, tdir=None):
        """name: mgd_name.Name (shares its sqlite file and clock); tdir: harness transcript dir to read Frank's own outputs from"""
        self.n, self.tdir = name, tdir
        self.n.c.executescript("create table if not exists idg_obs(id integer primary key, ts real, score real, causes text);"
                               "create table if not exists idg_event(id integer primary key, ts real, kind text, detail text);")
        self.n.c.commit()

    def observe(self, text):
        s, cs = invariant_score(text or "")
        self.n.c.execute("insert into idg_obs(ts,score,causes) values(?,?,?)", (self.n.now(), s, json.dumps(cs)))
        self.n.c.commit()
        return s, cs

    def recent(self, k=CAUSE_WINDOW):
        rows = self.n.c.execute("select score,causes from idg_obs order by id desc limit ?", (k,)).fetchall()[::-1]
        return [r[0] for r in rows], [json.loads(r[1]) for r in rows]

    def feed(self):
        """read new assistant text from the transcript dir (byte offsets kept in name_kv); returns number of outputs scored"""
        import mgd_chat
        n_new = 0
        try:
            files = sorted(f for f in os.listdir(self.tdir) if f.endswith(".jsonl"))
        except (OSError, TypeError):
            return 0
        offs = json.loads(self.n._kv("idg_offsets") or "{}")
        for f in files:
            p = os.path.join(self.tdir, f)
            size = os.path.getsize(p)
            if f not in offs:                       # first sight: start at the end, never score history we did not watch
                offs[f] = size
                continue
            if size <= offs[f]:
                continue
            with open(p, "rb") as fh:
                fh.seek(offs[f])
                chunk = fh.read(size - offs[f])
            offs[f] = size
            for ln in chunk.decode("utf-8", "replace").splitlines():
                evs, _ = mgd_chat.parse_line(ln)
                txt = " ".join(e["text"] for e in evs if e.get("kind") == "text" and e.get("text"))
                if txt.strip():
                    self.observe(txt)
                    n_new += 1
        self.n._kv("idg_offsets", json.dumps(offs))
        self.n.c.commit()
        return n_new

    def status(self):
        sc, cs = self.recent()
        c = classify(sc, cs)
        ranked = Counter(x for l in cs for x in l).most_common()
        return {"n": len(sc), "mean": round(statistics.mean(sc), 3) if sc else None, "soft": c["soft"], "hard": c["hard"], "pressure": round(self.pressure(), 3), "causes": ranked}

    def pressure(self):
        """the organ's output: instability pressure; pinned to 1 during the cooldown after a hard collapse"""
        last = self.n.c.execute("select ts from idg_event where kind='collapse' order by id desc limit 1").fetchone()
        if last and self.n.now() - last[0] < COOLDOWN_S:
            return 1.0
        return pressure_of(self.recent()[0])

    def act(self):
        """one organ step: on a NEW hard collapse log it and roll the persona back to golden once; returns the pressure for drift_step"""
        sc, cs = self.recent()
        last = self.n.c.execute("select ts from idg_event where kind='collapse' order by id desc limit 1").fetchone()
        fresh = not last or self.n.now() - last[0] >= COOLDOWN_S
        if fresh and classify(sc, cs)["hard"]:
            self.n.c.execute("insert into idg_event(ts,kind,detail) values(?,?,?)", (self.n.now(), "collapse", json.dumps(self.status())))
            self.n.c.commit()
            if self.n.persona():
                self.n.rollback()
        return self.pressure()
