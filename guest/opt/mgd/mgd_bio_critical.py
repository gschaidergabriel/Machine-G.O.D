"""Criticality-tuned gain control (Beggs & Plenz 2003 PMID 14657176; Deco & Jirsa 2012 PMID 22399758 for the "operate near the critical point" idea; engineering reading only, no claim about brains).
Branching(window=200): observe(n_active) appends active-unit counts; sigma() = branching-ratio estimate over the last window steps (None until 10 informative steps).
GainControl(target=1.0, rate=0.05, lo=0.3, hi=3.0): update(sigma_hat) -> gain, with gain *= exp(rate*(target - sigma_hat)) clipped to [lo, hi]; reset/snapshot/restore. Stdlib only. Spec: docs/BIO_GWT_SPEC.md."""
import math
from collections import deque


class Branching:
    def __init__(self, window=200):
        self.window = window
        self._history = deque(maxlen=window)

    def observe(self, n_active):
        """Append the number of active units for this step."""
        self._history.append(float(n_active))

    def sigma(self):
        """Branching-ratio estimate: sum(A[t+1] for t with A[t]>0) / sum(A[t] for t with A[t]>0) over the last window steps.
        Returns None until at least 10 informative steps (A[t] > 0)."""
        if len(self._history) < 2:
            return None
        # Find transitions where A[t] > 0
        informative_steps = 0
        num = 0.0
        den = 0.0
        # Iterate through pairs (t, t+1)
        for i in range(len(self._history) - 1):
            a_t = self._history[i]
            if a_t > 0:
                informative_steps += 1
                den += a_t
                num += self._history[i + 1]
        if informative_steps < 10:
            return None
        if den == 0:
            return None
        return num / den

    def snapshot(self):
        return {"history": list(self._history)}

    def restore(self, d):
        self._history = deque(d["history"], maxlen=self.window)

    def reset(self):
        self._history.clear()


class GainControl:
    def __init__(self, target=1.0, rate=0.05, lo=0.3, hi=3.0):
        self.target = target
        self.rate = rate
        self.lo = lo
        self.hi = hi
        self._gain = 1.0

    def update(self, sigma_hat):
        """Update gain: gain *= exp(rate * (target - sigma_hat)), clipped to [lo, hi]."""
        if sigma_hat is not None:
            self._gain *= math.exp(self.rate * (self.target - sigma_hat))
            # Clip to [lo, hi]
            if self._gain < self.lo:
                self._gain = self.lo
            elif self._gain > self.hi:
                self._gain = self.hi
        return self._gain

    def reset(self):
        self._gain = 1.0

    def snapshot(self):
        return {"gain": self._gain}

    def restore(self, d):
        self._gain = d["gain"]