#!/usr/bin/env python3
"""OFFLINE parameter optimisation of the FRANKENSTEIN EEA v1.0 spec (11.10, paper section 9): SPSA with Rademacher perturbation, trust region + box projection P_safe,
objective J = a1 VGP + a2 S_task + a3 dEI - a4 C_compute - a5 R_repeat - a6 R_unstable, local stability check rho(J_F) < 1, promotion only with a review and a hash-addressed receipt.
Never runs against production; permissions, shutdown and safety limits are outside the optimizer (tunable()). Stdlib only. Tests: test_mgd_eea_spsa.py."""
import math
from mgd_eea_store import receipt

SAFETY = ("tau", "max_depth", "max_concurrent", "budget_tokens", "alpha", "refractory_s", "hold_s", "shutdown", "permissions")


def objective(m, a):
    return a[0] * m["vgp"] + a[1] * m["s_task"] + a[2] * m["d_ei"] - a[3] * m["compute"] - a[4] * m["repeat"] - a[5] * m["unstable"]


def rademacher(n, rng):
    return [rng.choice((-1.0, 1.0)) for _ in range(n)]


def project(theta, step, trust, lo, hi):
    """P_safe: clip the proposed STEP to the trust radius, then the new point to the box [lo, hi]"""
    norm = math.sqrt(sum(s * s for s in step))
    if norm > trust:
        step = [s * trust / norm for s in step]
    return [min(h, max(l, t + s)) for t, s, l, h in zip(theta, step, lo, hi)]


def spsa_step(J, theta, delta, eta, rng, trust, lo, hi):
    d = rademacher(len(theta), rng)
    plus = J([t + delta * di for t, di in zip(theta, d)])
    minus = J([t - delta * di for t, di in zip(theta, d)])
    g = [(plus - minus) / (2 * delta) / di for di in d]
    return project(theta, [eta * gi for gi in g], trust, lo, hi)


def _mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(len(b))) for j in range(len(b[0]))] for i in range(len(a))]


def stable(A):
    """spectral radius < 1 via ||A^64||_inf^(1/64) (exact for nilpotent: 0); sufficient local stability criterion for the discrete map"""
    P = A
    for _ in range(6):
        P = _mul(P, P)
    norm = max(sum(abs(v) for v in row) for row in P)
    return norm ** (1 / 64) < 1.0 if norm > 0 else True


def promote(theta_before, theta_after, j_before, j_after, jacobian, reviewed_by=None):
    if not reviewed_by:
        return {"ok": False, "why": "no_review"}
    if not stable(jacobian):
        return {"ok": False, "why": "unstable"}
    if j_after <= j_before:
        return {"ok": False, "why": "no_improvement"}
    return {"ok": True, "receipt": receipt("param_promotion", {"theta_before": theta_before, "theta_after": theta_after, "j_before": j_before, "j_after": j_after,
                                                              "jacobian": jacobian, "reviewed_by": reviewed_by})}


def tunable(th):
    return {k: v for k, v in th.items() if k not in SAFETY}
