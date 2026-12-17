"""Allostatic predictor for body-state signals (load, memory, disk): regulate by forecasting need, not by reacting to a threshold
(Craig 2002 PMID 12154366; Sterling 2012 PMID 21684297; Seth 2013 PMID 24126130), with a precision-weighted prediction error z (Rao & Ballard 1999 PMID 10195184;
Friston 2010 PMID 20068583). Holt linear trend; `eta` = steps until the forecast crosses `limit` (None beyond `horizon`). Stdlib only. Spec: docs/BIO_GWT_SPEC.md."""
import math


class Allostat:
    def __init__(self, alpha=0.4, beta=0.2, horizon=5, limit=1.0, z_alert=3.0, var_rate=0.05):
        self.alpha, self.beta, self.horizon, self.limit, self.z_alert, self.var_rate = alpha, beta, horizon, limit, z_alert, var_rate
        self.level = self.trend = None
        self.var = 1e-4

    def observe(self, x):
        x = float(x)
        if self.level is None:
            self.level, self.trend = x, 0.0
            return {"pred": x, "err": 0.0, "z": 0.0, "eta": 0 if x >= self.limit else None, "alert": x >= self.limit}
        pred = self.level + self.trend
        err = x - pred
        z = err / math.sqrt(self.var + 1e-12)
        self.var += self.var_rate * (err * err - self.var)
        lvl = self.level
        self.level = self.alpha * x + (1 - self.alpha) * (lvl + self.trend)
        self.trend = self.beta * (self.level - lvl) + (1 - self.beta) * self.trend
        eta = 0 if self.level >= self.limit else (math.ceil((self.limit - self.level) / self.trend) if self.trend > 0 else None)
        if eta is not None and eta > self.horizon:
            eta = None
        return {"pred": self.level + self.trend, "err": err, "z": z, "eta": eta, "alert": eta is not None}

    def snapshot(self):
        return {"level": self.level, "trend": self.trend, "var": self.var}

    def restore(self, d):
        self.level, self.trend, self.var = d["level"], d["trend"], d["var"]
