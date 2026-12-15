"""Neuromodulators as meta-parameters of learning (Doya 2002 PMID 12371507). Dopamine phasic = reward prediction error (Schultz, Dayan, Montague 1997 PMID 9054347).
ACh = expected uncertainty (running outcome variance), NE = unexpected uncertainty (a sustained signed error that the expected noise cannot explain);
unexpected uncertainty speeds learning, expected uncertainty does not (Yu & Dayan 2005 PMID 15944135; adaptive gain Aston-Jones & Cohen 2005 PMID 16022602).
alpha_scale in [0.5, 3] multiplies the GWT's alpha_up/alpha_down; gain in [0.7, 1.5] scales competition sharpness. Stdlib only. Spec: docs/BIO_GWT_SPEC.md."""


def _clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


class Neuromod:
    def __init__(self, fast=0.3, slow=0.05, ne_start=0.5, ne_max=2.0, ach0=0.1):
        self.fast, self.slow, self.ne_start, self.ne_max = fast, slow, ne_start, ne_max
        self.fm, self.ach, self.ne, self.da_tonic = 0.0, ach0, 0.0, 0.0

    def observe(self, predicted, outcome):
        rpe = float(outcome) - float(predicted)
        self.fm += self.fast * (rpe - self.fm)
        raw = abs(self.fm) / (self.ach ** 0.5 + 0.1)
        self.ne = _clamp((raw - self.ne_start) / self.ne_start, 0.0, 1.0)
        self.ach += self.slow * (rpe * rpe - self.ach)
        self.da_tonic += self.slow * (float(outcome) - self.da_tonic)
        return {"rpe": rpe, "da_phasic": _clamp(rpe, -1.0, 1.0), "ne": self.ne, "ach": self.ach, "alpha_scale": self.alpha_scale()}

    def set_tonic(self, v):
        """GRF valence (docs/GRF_SELF_MODEL.md) drives tonic dopamine from free-energy change instead of a fixed value; clamp [0, 1]."""
        self.da_tonic = _clamp(float(v), 0.0, 1.0)

    def alpha_scale(self):
        return _clamp(1.0 + self.ne_max * self.ne, 0.5, 3.0)

    def gain(self):
        return _clamp(1.0 + 0.5 * self.ne - 0.3 * min(1.0, 2.0 * self.ach), 0.7, 1.5)

    def snapshot(self):
        return {"fm": self.fm, "ach": self.ach, "ne": self.ne, "da_tonic": self.da_tonic}

    def restore(self, d):
        self.fm, self.ach, self.ne, self.da_tonic = d["fm"], d["ach"], d["ne"], d.get("da_tonic", 0.0)
