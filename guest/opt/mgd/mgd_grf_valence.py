"""GRF self-model, valence part: value function V and tonic dopamine (Doya 2002; Schultz et al. 1997).
Intrinsic reward r = -(ΔF) clipped [-1,1]; TD(0) with gamma=0.9, lr=0.05; tonic_da = EMA(0.1) of 0.5+0.5*tanh(r_avg) in [0,1].
Stdlib only. Functional state, no claim about inner experience."""
import math
import random
import sqlite3


def _clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


VMAX = 10.0


class Valence:
    """
    Linear value function over concatenated [z_self, z_world4, z_goal, |z_self - z_goal|].
    TD(0) learning with gamma=0.9, lr=0.05.
    tonic_da in [0,1] via EMA of 0.5+0.5*tanh(EMA of r).
    """

    def __init__(self, k=4, seed=42):
        self.k = k
        self.gamma = 0.9
        self.lr = 0.05
        self.ema_alpha_r = 0.1  # for r_avg
        self.ema_alpha_tonic = 0.1  # for tonic_da
        self.rng = random.Random(seed)

        # feature dim: z_self(k) + z_world4(4) + z_goal(k) + |z_self-z_goal|(k) = 2k+4+k = 3k+4
        self.feat_dim = 3 * k + 4
        self.weights = [self.rng.gauss(0.0, 0.01) for _ in range(self.feat_dim)]
        self.bias = 0.0

        self.prev_F = None
        self.prev_features = None
        self.prev_V = None
        self.r_avg = 0.0  # EMA of r
        self.tonic_da = 0.5  # starts at 0.5
        self.r_pred_prev = 0.0  # V(t-1) prediction

    def _features(self, z_self, z_world4, z_goal):
        """Concatenate [z_self, z_world4, z_goal, |z_self - z_goal|]"""
        assert len(z_self) == self.k
        assert len(z_world4) == 4
        assert len(z_goal) == self.k
        diff = [abs(z_self[i] - z_goal[i]) for i in range(self.k)]
        return list(z_self) + list(z_world4) + list(z_goal) + diff

    def _value(self, features):
        """V = w^T x + b"""
        v = self.bias
        for i, x in enumerate(features):
            v += self.weights[i] * x
        return v

    def step(self, F, z_self, z_world4, z_goal, r_extra=0.0):
        """
        One TD(0) step.
        Returns: dict with keys r, delta, V, tonic_da, r_pred_prev
        """
        features = self._features(z_self, z_world4, z_goal)
        V = _clamp(self._value(features), -VMAX, VMAX)   # |r|<=1, gamma=0.9 -> |V| <= 1/(1-gamma) = 10

        # intrinsic reward: r = -(F - prev_F) clipped [-1,1]
        if self.prev_F is not None:
            r = _clamp(-(F - self.prev_F), -1.0, 1.0)
        else:
            r = 0.0  # first step, no previous F
        r = _clamp(r + float(r_extra or 0.0), -1.0, 1.0)   # world organ: reward for a world that became more predictable

        # TD error: delta = r + gamma * V(t) - V(t-1)
        if self.prev_V is not None:
            delta = r + self.gamma * V - self.prev_V
        else:
            delta = 0.0  # first step

        # TD(0) weight update using PREVIOUS features (since V(t-1) = w^T x(t-1))
        if self.prev_features is not None:   # normalised TD(0): plain lr*||x||^2 > 2 diverged (V=-2e9, laptop 2026-12-15)
            step = self.lr * delta / (1.0 + sum(x * x for x in self.prev_features))
            for i in range(self.feat_dim):
                self.weights[i] += step * self.prev_features[i]
            self.bias += step

        # Update r_avg (EMA of r)
        self.r_avg += self.ema_alpha_r * (r - self.r_avg)

        # tonic_da = EMA(0.1) of (0.5 + 0.5 * tanh(r_avg))
        target_tonic = 0.5 + 0.5 * math.tanh(self.r_avg)
        target_tonic = _clamp(target_tonic, 0.0, 1.0)
        self.tonic_da += self.ema_alpha_tonic * (target_tonic - self.tonic_da)
        self.tonic_da = _clamp(self.tonic_da, 0.0, 1.0)

        # r_pred_prev is V(t-1) for the return dict
        r_pred_prev = self.prev_V if self.prev_V is not None else 0.0

        # Store current for next step
        self.prev_F = F
        self.prev_features = features
        self.prev_V = V
        self.r_pred_prev = r_pred_prev

        return {
            "r": r,
            "delta": delta,
            "V": V,
            "tonic_da": self.tonic_da,
            "r_pred_prev": self.r_pred_prev,
        }

    @property
    def tonic(self):
        return self.tonic_da

    def snapshot(self):
        return {
            "k": self.k,
            "weights": self.weights,
            "bias": self.bias,
            "prev_F": self.prev_F,
            "prev_features": self.prev_features,
            "prev_V": self.prev_V,
            "r_avg": self.r_avg,
            "tonic_da": self.tonic_da,
            "r_pred_prev": self.r_pred_prev,
        }

    def restore(self, d):
        self.k = d["k"]
        self.weights = list(d["weights"])
        self.bias = d["bias"]
        self.prev_F = d.get("prev_F")
        self.prev_features = d.get("prev_features")
        self.prev_V = d.get("prev_V")
        self.r_avg = d.get("r_avg", 0.0)
        self.tonic_da = d.get("tonic_da", 0.5)
        self.r_pred_prev = d.get("r_pred_prev", 0.0)
        self.feat_dim = 3 * self.k + 4
        vals = list(self.weights) + [self.bias, self.prev_V or 0.0, self.r_pred_prev or 0.0]
        if not all(math.isfinite(x) for x in vals) or max(abs(x) for x in vals) > 100 * VMAX:   # heal a diverged snapshot, keep tonic/r_avg
            self.weights = [0.0] * self.feat_dim; self.bias = 0.0; self.prev_V = None; self.r_pred_prev = 0.0; self.healed = True

    def write_tonic(self, conn, tonic, now):
        """
        UPDATE dopamine_state SET tonic_da=?, updated=? WHERE id=1
        or INSERT if no row. Returns False if table missing.
        """
        try:
            cur = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='dopamine_state'")
            if not cur.fetchone():
                return False
            cur = conn.execute("SELECT 1 FROM dopamine_state WHERE id=1")
            if cur.fetchone():
                conn.execute("UPDATE dopamine_state SET tonic_da=?, updated=? WHERE id=1", (float(tonic), float(now)))
            else:
                conn.execute("INSERT INTO dopamine_state (id, tonic_da, updated) VALUES (1, ?, ?)", (float(tonic), float(now)))
            return True
        except sqlite3.Error:
            return False
