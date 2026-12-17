"""Habituation after the behavioural rules of Rankin et al. 2009 (PMID 18854219): response decrement with repeated stimulation, spontaneous recovery,
faster with frequent stimulation, stimulus specificity, weaker stimuli habituate more, dishabituation by a strong other stimulus.
gain(cid, t) in [floor, 1] multiplies a candidate's workspace value (`compete(prior=lambda c: gain-1)`). Stdlib only. Spec: docs/BIO_GWT_SPEC.md."""
import math
try:
    import mgd_overlay_live as _OL          # accepted loop overlays; default = unchanged
except ImportError:
    class _OL:
        get = staticmethod(lambda organ, key, default=None, **kw: default)


class Habituation:
    def __init__(self, a=0.35, tau_rec=30.0, dishab=0.6, floor=0.05):
        self.a, self.tau_rec, self.dishab, self.floor = _OL.get("bio", "hab_a", a), _OL.get("bio", "hab_tau", tau_rec), dishab, floor
        self.h = {}  # cid -> (habituation level 0..1 at time t_last, t_last)

    def _level(self, cid, t):
        h, t0 = self.h.get(cid, (0.0, t))
        return h * math.exp(-max(0.0, t - t0) / self.tau_rec)

    def gain(self, cid, t):
        return max(self.floor, 1.0 - self._level(cid, t))

    def present(self, cid, t, strength=1.0):
        g = self.gain(cid, t)
        h = self._level(cid, t)
        s = min(1.0, max(0.0, strength))
        self.h[cid] = (h + self.a * (1.5 - s) * (1.0 - h), t)
        return g

    def dishabituate(self, t, strength):
        k = 1.0 - self.dishab * min(1.0, max(0.0, strength))
        for cid in list(self.h):
            self.h[cid] = (self._level(cid, t) * k, t)

    def snapshot(self):
        return {"h": {c: list(v) for c, v in self.h.items()}}

    def restore(self, d):
        self.h = {c: (v[0], v[1]) for c, v in d.get("h", {}).items()}
