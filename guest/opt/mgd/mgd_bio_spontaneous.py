"""Spontaneous (default-mode-like) activity: low-rate internally driven candidate surfacing when the foreground is idle, never when busy.
Raichle 2001 PMID 11209064; engineering reading only. Stdlib only. Spec: docs/BIO_GWT_SPEC.md (B12)."""
import random


class Spontaneous:
    def __init__(self, rate=0.15, refractory=5, busy=0.8, seed=0):
        self.rate = float(rate)
        self.refractory = int(refractory)
        self.busy = float(busy)
        self._rng = random.Random(int(seed))
        self._last_emission_step = -10**9  # ensures first emission is allowed if other conditions met
        self._step = 0
        # n_recent[id] = decayed count of emissions for that id
        self._n_recent = {}

    def step(self, memory, load):
        """
        memory: dict {id: score}
        load: float in [0, 1]
        Returns id (str) or None.
        """
        # Decay n_recent by 0.9 per step (once per call)
        for k in list(self._n_recent):
            self._n_recent[k] *= 0.9
            if self._n_recent[k] < 1e-12:
                del self._n_recent[k]

        # Rule 1: emit nothing when load >= busy or within refractory steps of last emission
        if load >= self.busy or (self._step - self._last_emission_step) < self.refractory:
            self._step += 1
            return None

        # Rule 2: emit with probability rate * (1 - load)^2
        p_emit = self.rate * (1.0 - load) ** 2
        if self._rng.random() >= p_emit:
            self._step += 1
            return None

        # Rule 3: draw id with weight (score + 0.05) / (1 + n_recent[id])
        if not memory:
            self._step += 1
            return None

        weights = {}
        for cid, score in memory.items():
            n_rec = self._n_recent.get(cid, 0.0)
            weights[cid] = (float(score) + 0.05) / (1.0 + n_rec)

        # Weighted random choice
        total = sum(weights.values())
        if total <= 0:
            self._step += 1
            return None

        r = self._rng.random() * total
        cum = 0.0
        chosen = cid = None
        for cid, w in weights.items():
            cum += w
            if r <= cum:
                chosen = cid
                break
        if chosen is None:  # float rounding: r landed beyond the last cumulative sum
            chosen = cid

        # Update state
        self._last_emission_step = self._step
        self._n_recent[chosen] = self._n_recent.get(chosen, 0.0) + 1.0
        self._step += 1

        return chosen

    def reset(self):
        self._last_emission_step = -10**9
        self._step = 0
        self._n_recent = {}

    def snapshot(self):
        return {
            "last_emission_step": self._last_emission_step,
            "step": self._step,
            "n_recent": dict(self._n_recent),
            "rng_state": [self._rng.getstate()[0], list(self._rng.getstate()[1]), self._rng.getstate()[2]],  # JSON-safe (the Store persists snapshots as JSON)
        }

    def restore(self, d):
        self._last_emission_step = d["last_emission_step"]
        self._step = d["step"]
        self._n_recent = dict(d.get("n_recent", {}))
        v, internal, gauss = d["rng_state"]
        self._rng.setstate((v, tuple(internal), gauss))