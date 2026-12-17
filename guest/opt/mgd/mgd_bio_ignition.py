"""Ignition: leaky competing accumulators with recurrent self-excitation, global lateral inhibition and slow adaptation.
Borrowed (engineering, not a claim about experience): a nonlinear all-or-none threshold with reverberation (Dehaene et al. 1998 PMID 9826734,
2003 PMID 12829797; Del Cul 2007 PMID 17896866), evidence integration by mutual inhibition (Wong & Wang 2006 PMID 16436619; Desimone & Duncan 1995 PMID 7605061),
metastable dwell then release (Tognoli & Kelso 2014 PMID 24411730). Adaptation gives a finite dwell time: no ignition at stimulus offset is kept
(Cogitate 2025 PMID 40307561 challenges that GNWT prediction). Stdlib only, deterministic per seed. Spec: docs/BIO_GWT_SPEC.md."""
import math
import random


def _f(x, c=0.5, s=0.08):
    z = (x - c) / s
    return 1.0 / (1.0 + math.exp(-max(-50.0, min(50.0, z))))


class Ignition:
    def __init__(self, k_leak=0.25, w_self=0.25, beta=0.6, theta=0.7, tau_adapt=50.0, g_adapt=0.3, gamma=0.25, noise=0.0, seed=0, x_max=1.5):
        self.k, self.w, self.beta, self.theta = k_leak, w_self, beta, theta
        self.tau, self.g, self.gamma, self.noise, self.x_max = tau_adapt, g_adapt, gamma, noise, x_max
        self.rng = random.Random(seed)
        self.x, self.a = {}, {}

    def reset(self):
        self.x, self.a = {}, {}

    def step(self, inputs):
        ids = sorted(set(self.x) | set(inputs))
        fx = {i: _f(self.x.get(i, 0.0)) for i in ids}
        tot = sum(fx.values())
        nx, na, now = {}, {}, []
        for i in ids:
            xi, ai = self.x.get(i, 0.0), self.a.get(i, 0.0)
            u = self.gamma * max(0.0, float(inputs.get(i, 0.0))) + self.w * fx[i] - self.beta * (tot - fx[i]) - self.g * ai
            if self.noise:
                u += self.gamma * self.rng.gauss(0.0, self.noise)  # noise is on the input scale
            xn = min(self.x_max, max(0.0, xi - self.k * xi + u))
            an = ai + (fx[i] - ai) / self.tau
            if xi < self.theta <= xn:
                now.append(i)
            if xn > 1e-3 or an > 1e-3 or i in inputs:
                nx[i], na[i] = xn, an
        self.x, self.a = nx, na
        rate = {i: v * _f(v) for i, v in nx.items()}  # reported activity is a firing-rate-like readout of the potential: ~0 below threshold, ~v above
        active = sorted((i for i in nx if nx[i] >= self.theta), key=lambda i: -rate[i])
        return {"x": rate, "active": active, "ignited_now": now}

    def snapshot(self):
        return {"x": dict(self.x), "a": dict(self.a), "rng": list(self.rng.getstate()[1]) + [self.rng.getstate()[2]]}

    def restore(self, d):
        self.x, self.a = dict(d["x"]), dict(d["a"])
        r = d["rng"]
        self.rng.setstate((3, tuple(r[:-1]), r[-1]))
