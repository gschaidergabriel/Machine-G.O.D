"""GRF self-model, data layer: numeric features of the system's own recent state from a unified.db (docs/GRF_SELF_MODEL.md).
Numbers only: no row text ever leaves this module (aktion_log.inp is used only as length()). Missing tables give 0 features and a flag.
Stdlib only. Functional state, no claim about inner experience."""
import json
import math
import os
import random
import sqlite3
import time
from pathlib import Path

SELF = ["grid_n", "grid_abstain", "grid_ratio", "grid_entropy", "grid_agree", "act_n", "act_ok", "act_tools", "agenda_result", "confidence_self"]
WORLD = ["ret_n", "ret_konf", "ret_age", "ws_n", "emb_p0", "emb_p1", "emb_p2", "emb_p3"]
USER = ["user_n", "user_len", "hour_sin", "hour_cos"]
X = SELF + WORLD


def connect(path, write=False):
    if write:
        return sqlite3.connect(path, timeout=5)
    return sqlite3.connect("file:%s?mode=ro" % path, uri=True, timeout=5)


def has(c, table):
    return c.execute("select 1 from sqlite_master where type='table' and name=?", (table,)).fetchone() is not None


_PROJ = {}


def _proj(dim):
    if dim not in _PROJ:
        r = random.Random(1337)
        _PROJ[dim] = [[r.gauss(0.0, 1.0) for _ in range(dim)] for _ in range(4)]
    return _PROJ[dim]


def emb_features(c):
    """Mean of the newest 16 embeddings, seeded Gaussian projection to 4 dims, L2-normalised. [0]*4 when absent."""
    if not has(c, "udb_nvidia_embedding"):
        return [0.0] * 4
    vecs = []
    for (js,) in c.execute("select embedding_json from udb_nvidia_embedding order by id desc limit 16"):
        try:
            v = json.loads(js)
            if v and (not vecs or len(v) == len(vecs[0])):
                vecs.append(v)
        except (TypeError, ValueError):
            continue
    if not vecs:
        return [0.0] * 4
    d = len(vecs[0])
    mean = [sum(v[i] for v in vecs) / len(vecs) for i in range(d)]
    p = [sum(row[i] * mean[i] for i in range(d)) for row in _proj(d)]
    n = math.sqrt(sum(x * x for x in p)) or 1.0
    return [x / n for x in p]


def features(c, t=None, W=3600.0, extra=None, emb=None, chat_path=None):
    """Raw feature dict for the window (t-W, t] plus flags. extra overrides keys (agenda_result, confidence_self); emb: precomputed 4-vector. chat_path: optional path to chat_events.jsonl (defaults to MGD_GRF_STATE or ~/.brain/grf)."""
    t = time.time() if t is None else float(t)
    lo = t - W
    f = {k: 0.0 for k in X + USER}
    flags = {}
    up, n_act = [], 0
    if has(c, "f3_grid_v2_log"):
        rows = c.execute("select legacy_winner, v2_winner, abstain, max_score, thresh from f3_grid_v2_log where ts>? and ts<=?", (lo, t)).fetchall()
        n = len(rows)
        f["grid_n"] = math.log1p(n)
        if n:
            f["grid_abstain"] = sum(1 for r in rows if r[2]) / n
            f["grid_ratio"] = sum((r[3] or 0.0) / (r[4] or 1.0) for r in rows) / n
            cnt = {}
            for r in rows:
                cnt[r[0]] = cnt.get(r[0], 0) + 1
            f["grid_entropy"] = -sum(v / n * math.log(v / n) for v in cnt.values())
            both = [r for r in rows if r[1]]
            f["grid_agree"] = (sum(1 for r in both if r[0] == r[1]) / len(both)) if both else 1.0 - f["grid_abstain"]
    else:
        flags["f3_grid_v2_log"] = "missing"
    if has(c, "aktion_log"):
        rows = c.execute("select ev, tool, ok, length(inp) from aktion_log where ts>? and ts<=?", (lo, t)).fetchall()
        n_act = len(rows)
        f["act_n"] = math.log1p(n_act)
        oks = [r[2] for r in rows if r[2] is not None]
        f["act_ok"] = (sum(1 for o in oks if o) / len(oks)) if oks else 1.0
        f["act_tools"] = math.log1p(len({r[1] for r in rows if r[1]}))
        up = [r[3] or 0 for r in rows if r[0] == "UserPromptSubmit"]
        f["user_n"] = math.log1p(len(up))
        f["user_len"] = math.log1p(sum(up) / len(up)) if up else 0.0
    else:
        flags["aktion_log"] = "missing"
        f["act_ok"] = 1.0
    # chat_events.jsonl
    flags["chat_threat"] = 0.0
    try:
        if chat_path is None:
            chat_path = Path(os.environ.get("MGD_GRF_STATE", str(Path.home() / ".brain" / "grf"))) / "chat_events.jsonl"
        else:
            chat_path = Path(chat_path)
        if chat_path.exists():
            chat_rows = []
            with open(chat_path) as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                        ts_rec = rec.get("ts")
                        if ts_rec is not None and lo < ts_rec <= t:
                            chat_rows.append(rec)
                            threat = rec.get("threat", 0)
                            if isinstance(threat, (float, int)):
                                flags["chat_threat"] = max(flags["chat_threat"], min(threat, 1.0))
                    except json.JSONDecodeError:
                        continue
            if chat_rows:
                n_chat = len(chat_rows)
                flags["chat_events"] = n_chat
                lens = list(up) + [r.get("prompt_len", 0) or 0 for r in chat_rows]
                f["user_n"] = math.log1p(len(lens))
                f["user_len"] = math.log1p(sum(lens) / len(lens))
                f["act_n"] = math.log1p(n_act + n_chat)
    except Exception:
        pass
    if has(c, "f2_retina_obs"):
        rows = c.execute("select konf from f2_retina_obs where ts>? and ts<=?", (lo, t)).fetchall()
        f["ret_n"] = math.log1p(len(rows))
        k = [r[0] for r in rows if r[0] is not None]
        f["ret_konf"] = sum(k) / len(k) if k else 0.0
        newest = c.execute("select max(ts) from f2_retina_obs where ts<=?", (t,)).fetchone()[0]
        f["ret_age"] = math.log1p(max(0.0, t - newest)) if newest else math.log1p(W * 24)
    else:
        flags["f2_retina_obs"] = "missing"
        f["ret_age"] = math.log1p(W * 24)
    if has(c, "workspace_broadcasts"):
        try:
            f["ws_n"] = math.log1p(c.execute("select count(*) from workspace_broadcasts where ts>? and ts<=?", (lo, t)).fetchone()[0])
        except sqlite3.Error:
            flags["workspace_broadcasts"] = "unreadable"
    e = emb if emb is not None else emb_features(c)
    for i in range(4):
        f["emb_p%d" % i] = e[i]
    lt = time.localtime(t)
    h = lt.tm_hour + lt.tm_min / 60.0
    f["hour_sin"], f["hour_cos"] = math.sin(2 * math.pi * h / 24), math.cos(2 * math.pi * h / 24)
    for k, v in (extra or {}).items():
        if k in f and v is not None:
            f[k] = float(v)
    return f, flags


class Std:
    """Online standardisation (Welford), clipped z-scores."""

    def __init__(self, d):
        self.n, self.mean, self.m2 = 0, [0.0] * d, [0.0] * d

    def update(self, x):
        self.n += 1
        for i, v in enumerate(x):
            dlt = v - self.mean[i]
            self.mean[i] += dlt / self.n
            self.m2[i] += dlt * (v - self.mean[i])

    def z(self, x):
        out = []
        for i, v in enumerate(x):
            var = self.m2[i] / (self.n - 1) if self.n > 1 else 1.0
            out.append(max(-5.0, min(5.0, (v - self.mean[i]) / math.sqrt(var + 1e-6))))
        return out

    def snapshot(self):
        return {"n": self.n, "mean": self.mean, "m2": self.m2}

    def restore(self, d):
        self.n, self.mean, self.m2 = int(d["n"]), list(d["mean"]), list(d["m2"])
