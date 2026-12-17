"""GRF part 1, self_model: a small linear-Gaussian VAE over the system's own standardised state vector (Kingma & Welling 2014, arXiv:1312.6114),
trained online one SGD step per observation, plus an EMA latent z_self(t). Reconstruction error before the update = surprise about itself (functional
quantity, not a report of experience). F = recon + beta*KL is the free-energy proxy used by valence (Friston 2010, doi:10.1038/nrn2787).
sleep_replay fine-tunes on a replay ring + historical windows and reports held-out loss before/after. Stdlib only. Spec: docs/GRF_SELF_MODEL.md."""
import math
import random
import time


def _clip(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


class SelfModel:
    def __init__(self, d, k=4, lr=0.02, beta=0.1, alpha=0.2, seed=7, ring_cap=512):
        r = random.Random(seed)
        s = 1.0 / math.sqrt(d)
        self.d, self.k, self.lr, self.beta, self.alpha, self.ring_cap = d, k, lr, beta, alpha, ring_cap
        self.Wm = [[r.gauss(0, s) for _ in range(d)] for _ in range(k)]
        self.Wv = [[r.gauss(0, s * 0.1) for _ in range(d)] for _ in range(k)]
        self.bm, self.bv = [0.0] * k, [-1.0] * k
        self.Wd = [[r.gauss(0, 1.0 / math.sqrt(k)) for _ in range(k)] for _ in range(d)]
        self.bd = [0.0] * d
        self.z_self, self.z_var = [0.0] * k, [1.0] * k
        self.ring, self.n, self.seed = [], 0, seed
        self.rng = random.Random(seed + 1)

    def encode(self, x):
        mu = [sum(w * v for w, v in zip(self.Wm[j], x)) + self.bm[j] for j in range(self.k)]
        lv = [_clip(sum(w * v for w, v in zip(self.Wv[j], x)) + self.bv[j], -6.0, 4.0) for j in range(self.k)]
        return mu, lv

    def decode(self, z):
        return [sum(w * v for w, v in zip(self.Wd[i], z)) + self.bd[i] for i in range(self.d)]

    def loss(self, x):
        mu, lv = self.encode(x)
        xh = self.decode(mu)
        recon = sum((a - b) ** 2 for a, b in zip(x, xh)) / self.d
        kl = 0.5 * sum(m * m + math.exp(l) - l - 1.0 for m, l in zip(mu, lv)) / self.k
        return recon, kl

    def train(self, x):
        """One SGD step on recon + beta*KL with the reparameterisation trick. Gradients clipped to [-1, 1]."""
        mu, lv = self.encode(x)
        eps = [self.rng.gauss(0, 1) for _ in range(self.k)]
        sd = [math.exp(0.5 * l) for l in lv]
        z = [m + s * e for m, s, e in zip(mu, sd, eps)]
        xh = self.decode(z)
        gx = [2.0 * (a - b) / self.d for a, b in zip(xh, x)]
        gz = [sum(self.Wd[i][j] * gx[i] for i in range(self.d)) for j in range(self.k)]
        for i in range(self.d):
            for j in range(self.k):
                self.Wd[i][j] -= self.lr * _clip(gx[i] * z[j], -1.0, 1.0)
            self.bd[i] -= self.lr * _clip(gx[i], -1.0, 1.0)
        for j in range(self.k):
            gm = gz[j] + self.beta * mu[j] / self.k
            gl = gz[j] * eps[j] * 0.5 * sd[j] + self.beta * 0.5 * (math.exp(lv[j]) - 1.0) / self.k
            for i in range(self.d):
                self.Wm[j][i] -= self.lr * _clip(gm * x[i], -1.0, 1.0)
                self.Wv[j][i] -= self.lr * _clip(gl * x[i], -1.0, 1.0)
            self.bm[j] -= self.lr * _clip(gm, -1.0, 1.0)
            self.bv[j] -= self.lr * _clip(gl, -1.0, 1.0)

    def step(self, x):
        recon, kl = self.loss(x)  # surprise is measured BEFORE learning from x
        self.train(x)
        mu, _ = self.encode(x)
        for j in range(self.k):
            dz = mu[j] - self.z_self[j]
            self.z_self[j] += self.alpha * dz
            self.z_var[j] = max(1e-3, (1 - self.alpha) * self.z_var[j] + self.alpha * dz * dz)
        self.ring.append(list(x))
        if len(self.ring) > self.ring_cap:
            self.ring = self.ring[-self.ring_cap:]
        self.n += 1
        return {"z_mu": [round(v, 6) for v in mu], "z_self": [round(v, 6) for v in self.z_self], "z_var": [round(v, 6) for v in self.z_var],
                "recon_loss": round(recon, 6), "kl": round(kl, 6), "F": round(recon + self.beta * kl, 6), "n": self.n}

    def sleep_replay(self, vectors, epochs=3, budget_s=30.0):
        """Offline replay: deterministic 80/20 split, train on 80 % for up to `epochs` passes within budget_s, report held-out loss before/after."""
        data = [list(v) for v in vectors if len(v) == self.d]
        if len(data) < 5:
            return {"n": len(data), "skipped": "too few vectors"}
        held = data[::5]
        train = [v for i, v in enumerate(data) if i % 5]
        def hl():
            return sum(self.loss(v)[0] for v in held) / len(held)
        before, t0, done = hl(), time.monotonic(), 0
        order = list(range(len(train)))
        for _ in range(epochs):
            self.rng.shuffle(order)
            for i in order:
                if time.monotonic() - t0 > budget_s:
                    break
                self.train(train[i])
                done += 1
            if time.monotonic() - t0 > budget_s:
                break
        after = hl()
        return {"n": len(data), "held_out": len(held), "updates": done, "loss_before": round(before, 6), "loss_after": round(after, 6),
                "seconds": round(time.monotonic() - t0, 2)}

    def snapshot(self):
        return {k: getattr(self, k) for k in ("d", "k", "lr", "beta", "alpha", "Wm", "Wv", "bm", "bv", "Wd", "bd", "z_self", "z_var", "ring", "n", "seed")}

    def restore(self, s):
        for k, v in s.items():
            setattr(self, k, v)
        self.rng = random.Random(self.seed + 1 + self.n)
