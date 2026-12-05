"""Spike-timing-like eligibility trace for delayed feedback: credit candidates presented shortly BEFORE the feedback, none presented at/after it.
After the causal/anti-causal timing window of Bi & Poo 1998 (PMID 9852584). Engineering reading only. Stdlib only. Spec: docs/BIO_GWT_SPEC.md (B8)."""
import math


class Trace:
    def __init__(self, tau=3.0, horizon=8):
        self.tau, self.horizon = float(tau), int(horizon)
        self.pres = []  # (t, cid)

    def present(self, cid, t):
        self.pres.append((t, cid))
        self.pres = [(a, c) for a, c in self.pres if t - a <= 4 * self.horizon]

    def credit(self, t_fb):
        w = {}
        for t, cid in self.pres:
            dt = t_fb - t
            if 0 < dt <= self.horizon:
                w[cid] = w.get(cid, 0.0) + math.exp(-dt / self.tau)
        s = sum(w.values())
        return {c: v / s for c, v in w.items()} if s > 0 else {}

    def reset(self):
        self.pres = []

    def snapshot(self):
        return {"pres": [list(x) for x in self.pres]}

    def restore(self, d):
        self.pres = [(a, c) for a, c in d["pres"]]
