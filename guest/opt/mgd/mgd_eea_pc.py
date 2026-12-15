#!/usr/bin/env python3
"""Predictive-coding residual as the novelty weight of the EEA (Rao & Ballard 1999, doi 10.1038/4580; Feldman & Friston 2010). The pressure q should rise on what the
predictor did NOT expect: a stimulus that repeats with a period is predicted per phase and its residual is small. Period = largest autocorrelation of the recent history.
Residual.weight(x, rate, floor) -> x_eff in [floor*x, x]. Stateful, pure (no clock, no I/O), stdlib only. Wired in mgd_eea.py only with live overlay eea.pc_rate > 0. Tests: test_mgd_overlay_live.py."""


def detect_period(h, lo=4, hi=60):
    n = len(h)
    if n < 3 * lo:
        return None
    m = sum(h) / n
    d = [v - m for v in h]
    den = sum(v * v for v in d)
    if den <= 1e-12:
        return None
    best, bl = 0.0, None
    for lag in range(lo, min(hi, n // 2) + 1):
        c = sum(d[i] * d[i - lag] for i in range(lag, n)) / den
        if c > best:
            best, bl = c, lag
    return bl if best > 0.2 else None


class Residual:
    def __init__(self, hist=200, every=10):
        self.hist, self.every, self.i, self.per, self.pred, self.h = hist, every, 0, None, {}, []

    def weight(self, x, rate=0.5, floor=0.0):
        x = float(x)
        self.h = (self.h + [x])[-self.hist:]
        if self.i % self.every == 0 or self.per is None:
            self.per = detect_period(self.h)
        out = x
        if self.per:
            k = (self.per, self.i % self.per)
            p = self.pred.get(k)
            if p is not None:
                out = max(floor * x, x - p)
            self.pred[k] = x if p is None else p + rate * (x - p)
        self.i += 1
        return out
