"""Inflammation-like resolution and tolerance for alert streams (Medzhitov 2008 PMID 18650913; Tracey 2002 PMID 12490958; Rankin 2009 PMID 18854219; engineering reading only).
Module `mgd_bio_resolve.py`: Resolver with inflammation level I, tolerance trace T, active flag. Stdlib only, deterministic. Spec: docs/BIO_GWT_SPEC.md."""
import math


class Resolver:
    def __init__(
        self,
        tau_i: float = 5.0,
        tau_t: float = 60.0,
        tol: float = 0.5,
        res: float = 3.0,
        k: float = 0.2,
        hi: float = 1.5,
        lo: float = 0.5,
        quiet: float = 0.3,
    ):
        self.tau_i = tau_i
        self.tau_t = tau_t
        self.tol = tol
        self.res = res
        self.k = k
        self.hi = hi
        self.lo = lo
        self.quiet = quiet
        self.I = 0.0  # inflammation level
        self.T = 0.0  # tolerance trace
        self.active = False

    def step(self, s: float) -> dict:
        s = float(s)

        # (1) decay = exp(-1/tau_i), or exp(-res/tau_i) when s < quiet (active resolution = faster return)
        if s < self.quiet:
            decay = math.exp(-self.res / self.tau_i)
        else:
            decay = math.exp(-1.0 / self.tau_i)

        # (2) I = I*decay + s - k*max(0, I - 1.0); I >= 0
        self.I = self.I * decay + s - self.k * max(0.0, self.I - 1.0)
        if self.I < 0.0:
            self.I = 0.0

        # (3) T += (I - T)/tau_t
        self.T += (self.I - self.T) / self.tau_t

        # (4) eff = I - tol*T
        eff = self.I - self.tol * self.T

        # (5) event logic
        event = None
        if not self.active and eff >= self.hi:
            event = "alert"
            self.active = True
        elif self.active and eff <= self.lo:
            event = "resolved"
            self.active = False

        return {"event": event, "eff": eff, "I": self.I, "T": self.T}

    def reset(self):
        self.I = 0.0
        self.T = 0.0
        self.active = False

    def snapshot(self) -> dict:
        return {"I": self.I, "T": self.T, "active": self.active}

    def restore(self, d: dict):
        self.I = d["I"]
        self.T = d["T"]
        self.active = d["active"]
