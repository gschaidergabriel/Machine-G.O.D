#!/usr/bin/env python3
"""GRF organ 10 "world": a predictive model of what happens around the system (design: mgd-cft/WORLD_MODEL_PLAN.md).
Neural core in the Neuropil-v0 style: a fixed, seeded, sparse recurrent reservoir (160 tanh units, 15 incoming edges each,
spectral radius ~0.9) plus an online normalized-LMS readout that predicts the next input vector. World surprise S_w is the
prediction error relative to the persistence baseline ("nothing changes"); S_w < 1 means the model beats persistence.
A world map keeps named entities (expectation, last observation, surprise, valence at last encounter), and rare high-surprise
events are appended to episodes.jsonl. Everything here is a FUNCTIONAL, measured state; it claims no inner experience.
Stdlib only, deterministic."""
import json
import math
import os
import random

N, FAN_IN, SEED, RHO, LR = 160, 15, 4242, 0.9, 0.3
EP_CAP = 5000

# entity -> channel name prefixes / names (from mgd_grf_data X + USER plus chat channels)
ENTITIES = (("user", ("user_n", "user_len", "chat_")), ("host_activity", ("act_",)), ("router_grid", ("grid_",)),
            ("retina", ("ret_",)), ("clock", ("clock_",)), ("workspace", ("ws_",)), ("reading", ("read_", "interest_")))


def _entity_of(name):
    for ent, pre in ENTITIES:
        if any(name.startswith(p) for p in pre):
            return ent
    return None


class Reservoir:
    """Fixed sparse recurrent tanh network; only its state changes."""

    def __init__(self, dim_u, n=N, fan_in=FAN_IN, seed=SEED, rho=RHO):
        rng = random.Random(seed)
        self.n, self.dim_u = n, dim_u
        self.rec = [[(j, rng.gauss(0.0, 1.0)) for j in rng.sample(range(n), fan_in)] for _ in range(n)]
        self.win = [[rng.uniform(-0.5, 0.5) for _ in range(dim_u)] for _ in range(n)]
        lam = self._radius(rng)
        s = rho / lam if lam > 1e-9 else 1.0
        self.rec = [[(j, w * s) for j, w in row] for row in self.rec]
        self.h = [0.0] * n

    def _radius(self, rng):
        v = [rng.uniform(-1, 1) for _ in range(self.n)]
        lam = 0.0
        for _ in range(50):
            w = [sum(wt * v[j] for j, wt in row) for row in self.rec]
            lam = math.sqrt(sum(x * x for x in w)) or 1e-12
            v = [x / lam for x in w]
        return lam

    def state(self, u):
        h = self.h
        self.h = [math.tanh(sum(wt * h[j] for j, wt in row) + sum(a * b for a, b in zip(wi, u))) for row, wi in zip(self.rec, self.win)]
        return self.h


class World:
    def __init__(self, dim_u, names=None):
        self.dim_u = dim_u
        self.names = list(names) if names else ["u%d" % i for i in range(dim_u)]
        self.res = Reservoir(dim_u)
        rng = random.Random(SEED + 1)
        self.proj = [[rng.gauss(0.0, 1.0) / math.sqrt(N) for _ in range(N)] for _ in range(4)]
        self.W = [[0.0] * (N + 1) for _ in range(dim_u)]
        self.x_prev = self.pred = self.u_prev = None
        self.ema_err = self.ema_persist = None
        self.n = 0
        self.ent = {}
        self.pending = []
        self.groups = {}
        for i, nm in enumerate(self.names):
            e = _entity_of(nm)
            if e:
                self.groups.setdefault(e, []).append(i)

    def step(self, u, now=None):
        u = [float(x) for x in u]
        err = persist = None
        hit = None
        if self.pred is not None:
            e = [a - p for a, p in zip(u, self.pred)]
            err = sum(x * x for x in e) / len(e)
            persist = sum((a - b) ** 2 for a, b in zip(u, self.u_prev)) / len(u)
            hit = err < persist
            nx = sum(x * x for x in self.x_prev) + 1e-6
            for i, ei in enumerate(e):   # normalized LMS on (h_prev,1) -> u
                g = LR * ei / nx
                Wi = self.W[i]
                for j, xj in enumerate(self.x_prev):
                    Wi[j] += g * xj
            a = 0.1
            self.ema_err = err if self.ema_err is None else self.ema_err + a * (err - self.ema_err)
            self.ema_persist = persist if self.ema_persist is None else self.ema_persist + a * (persist - self.ema_persist)
            self._entities(u, e, now)
        h = self.res.state(u)
        x = list(h) + [1.0]
        pred = [sum(w * xj for w, xj in zip(Wi, x)) for Wi in self.W]
        self.x_prev, self.pred, self.u_prev = x, pred, u
        self.n += 1
        w = [sum(p * hj for p, hj in zip(row, h)) for row in self.proj]
        S_w = None if err is None else max(0.0, min(5.0, err / (persist + 1e-6)))
        skill = None if not self.ema_persist else 1.0 - self.ema_err / (self.ema_persist + 1e-12)
        return {"w": w, "err": err, "persist_err": persist, "S_w": S_w, "hit": hit, "skill": skill, "n": self.n}

    def _entities(self, u, e, now):
        for ent, idx in self.groups.items():
            s = sum(e[i] ** 2 for i in idx) / len(idx)
            obs = sum(u[i] for i in idx) / len(idx)
            expv = sum(self.pred[i] for i in idx) / len(idx)
            d = self.ent.get(ent) or {"expect": expv, "obs": obs, "surprise": s, "mean_s": s, "enc": 0, "val_last": None, "first_ts": now, "last_ts": now}
            mean_prev = d["mean_s"]
            d["expect"] += 0.2 * (expv - d["expect"])
            d["obs"], d["surprise"], d["last_ts"] = obs, s, now
            d["enc"] += 1
            if d["enc"] >= 3 and s > 2.0 * mean_prev and s > 1e-6:
                lab = "%s %s expectation" % (ent.replace("_", " "), "dropped below" if obs < expv else "rose above")
                self.pending.append({"entity": ent, "surprise": round(s, 4), "label": lab})
            d["mean_s"] = mean_prev + 0.1 * (s - mean_prev)
            self.ent[ent] = d

    def log_episodes(self, now, r, regime, sd):
        """Write the high-surprise events of the last step (numbers + a short functional label) to <sd>/episodes.jsonl."""
        pend, self.pending = self.pending, []
        for p in pend:
            if p["entity"] in self.ent:
                self.ent[p["entity"]]["val_last"] = r
        if not sd or not pend:
            return 0
        path = os.path.join(sd, "episodes.jsonl")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a") as f:
            for p in pend:
                f.write(json.dumps({"ts": now, "entity": p["entity"], "surprise": p["surprise"], "valence_r": r, "regime": regime,
                                    "label": p["label"]}, separators=(",", ":")) + "\n")
        with open(path) as f:
            lines = f.readlines()
        if len(lines) > EP_CAP:
            tmp = path + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                f.writelines(lines[-EP_CAP:])
            os.replace(tmp, path)
        return len(pend)

    def entity_summary(self, top=3):
        it = sorted(self.ent.items(), key=lambda kv: -kv[1]["surprise"])[:top]
        return ["%s: expected %.2f observed %.2f (surprise %.2f)" % (k, d["expect"], d["obs"], d["surprise"]) for k, d in it]

    def snapshot(self):
        return {"h": self.res.h, "W": self.W, "x_prev": self.x_prev, "pred": self.pred, "u_prev": self.u_prev, "ema_err": self.ema_err,
                "ema_persist": self.ema_persist, "n": self.n, "ent": self.ent, "dim_u": self.dim_u}

    def restore(self, d):
        if d.get("dim_u") != self.dim_u:
            return   # channel layout changed: keep the fresh model
        self.res.h = list(d["h"])
        self.W = [list(r) for r in d["W"]]
        self.x_prev, self.pred, self.u_prev = d.get("x_prev"), d.get("pred"), d.get("u_prev")
        self.ema_err, self.ema_persist, self.n = d.get("ema_err"), d.get("ema_persist"), int(d.get("n", 0))
        self.ent = json.loads(json.dumps(d.get("ent", {})))
