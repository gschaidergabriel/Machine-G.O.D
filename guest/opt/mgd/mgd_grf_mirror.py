"""GRF mirror: online ridge regression z_self ~ z_user and KL divergence (Friston 2010 free-energy; Bishop 2006 PRML).
z_user = encoder of standardised user part (3 dims). z_self|user: online ridge regression (lr 0.05).
D_KL(N(mu_s, var_s) || N(mu_s|u, var_resid)) per diagonal Gaussian, summed over k; var_resid floor 1e-3. Always >= 0.
Stdlib only. Functional state, no claim about inner experience."""
import json
import math
import random


def _clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


class Mirror:
    def __init__(self, k=4, du=4, seed=0):
        self.k = k
        self.du = du
        self.z_user_dim = 3

        r = random.Random(seed)
        self._enc = [[r.gauss(0.0, 1.0) for _ in range(du)] for _ in range(self.z_user_dim)]
        self._w = [[0.0 for _ in range(self.z_user_dim)] for _ in range(k)]
        self._var_resid = [1.0 for _ in range(k)]
        self._resid_m2 = [0.0 for _ in range(k)]
        self._resid_n = 0
        self.lr = 0.05

    def _encode(self, u):
        z = [0.0] * self.z_user_dim
        for i in range(self.z_user_dim):
            s = 0.0
            row = self._enc[i]
            for j in range(self.du):
                s += row[j] * u[j]
            z[i] = s
        return z

    def _predict(self, z_user):
        out = [0.0] * self.k
        for i in range(self.k):
            s = 0.0
            wi = self._w[i]
            for j in range(self.z_user_dim):
                s += wi[j] * z_user[j]
            out[i] = s
        return out

    def step(self, u, z_self, z_var):
        if len(u) != self.du:
            raise ValueError(f"u must have length {self.du}")
        if len(z_self) != self.k or len(z_var) != self.k:
            raise ValueError(f"z_self and z_var must have length {self.k}")

        z_user = self._encode(u)
        z_pred = self._predict(z_user)

        for i in range(self.k):
            err = z_self[i] - z_pred[i]
            for j in range(self.z_user_dim):
                self._w[i][j] += self.lr * err * z_user[j]

        self._resid_n += 1
        for i in range(self.k):
            err = z_self[i] - z_pred[i]
            # EMA from the prior 1.0 (not a running mean): a single tiny first residual must not collapse the variance to the floor
            self._var_resid[i] += 0.05 * (err * err - self._var_resid[i])
            self._var_resid[i] = max(self._var_resid[i], 1e-3)

        kl = 0.0
        for i in range(self.k):
            mu_s = z_self[i]
            var_s = max(z_var[i], 1e-6)
            mu_p = z_pred[i]
            var_p = self._var_resid[i]
            kl += 0.5 * (math.log(var_p / var_s) + (var_s + (mu_s - mu_p) ** 2) / var_p - 1.0)
        kl = max(0.0, kl)

        return {"z_user": z_user, "z_self_given_user": z_pred, "kl": kl}

    def snapshot(self):
        return {
            "k": self.k,
            "du": self.du,
            "enc": self._enc,
            "w": self._w,
            "var_resid": self._var_resid,
            "resid_m2": self._resid_m2,
            "resid_n": self._resid_n,
        }

    def restore(self, d):
        self.k = int(d["k"])
        self.du = int(d["du"])
        self._enc = [[float(v) for v in row] for row in d["enc"]]
        self._w = [[float(v) for v in row] for row in d["w"]]
        self._var_resid = [float(v) for v in d["var_resid"]]
        self._resid_m2 = [float(v) for v in d["resid_m2"]]
        self._resid_n = int(d["resid_n"])
