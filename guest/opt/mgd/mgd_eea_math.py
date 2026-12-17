#!/usr/bin/env python3
"""Pure math of the FRANKENSTEIN EEA v1.0 spec (Frankenstein_EEA_Forschungspaper.pdf, sections 7-9, 11). Stdlib only, no I/O.
Functional design only: nothing here claims that anything experiences anything. Tests: test_mgd_eea_math.py."""
import math


def softmax(vals):
    if not vals:
        return []
    m = max(vals)
    e = [math.exp(v - m) for v in vals]
    s = sum(e)
    return [x / s for x in e]


def affect_weights(q, mu, x):
    """w_i = exp(q_i + mu_i.x) / sum_j exp(q_j + mu_j.x)   (8.2)"""
    return softmax([qi + sum(a * b for a, b in zip(m, x)) for qi, m in zip(q, mu)])


def ct_decay(v, factor, cycle_s, dt):
    """per-cycle decay factor -> continuous time: v * factor^(dt/cycle_s); keeps the original time constant (11.3)"""
    return v * factor ** (dt / cycle_s)


def entropy_norm(p):
    """normalized Shannon entropy in [0, 1]: -sum p ln p / ln n"""
    n = len(p)
    if n <= 1:
        return 0.0
    return min(1.0, max(0.0, -sum(x * math.log(x) for x in p if x > 0) / math.log(n)))


def entropy_rate(h_prev, h_now, dt):
    return (h_now - h_prev) / dt if dt > 0 else 0.0


def p_affect(x, x_last):
    """P_affect = ||x - x_last_broadcast||   (8.3)"""
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(x, x_last)))


def q_step(q, dt, gamma, p_info, p_aff, p_novel, learn, wts=(1.0, 1.0, 1.0)):
    """Euler step of q' = -gamma q + f(P_info, P_affect, P_novel); novelty counts only as far as it is learnable (noise triggers are avoided); q >= 0"""
    f = wts[0] * p_info + wts[1] * p_aff + wts[2] * p_novel * learn
    return max(0.0, q + dt * (-gamma * q + f))


def time_to_cross(q0, theta, gamma, f):
    """analytic first time q(t) = f/gamma + (q0 - f/gamma) e^(-gamma t) reaches theta; 0.0 if already there, None if it never does"""
    if q0 >= theta:
        return 0.0
    if gamma <= 0:
        return None if f <= 0 else (theta - q0) / f
    qs = f / gamma
    if qs <= theta:
        return None
    return -math.log((theta - qs) / (q0 - qs)) / gamma


def lyapunov(x, x0, pdiag):
    """V(x) = (x - x0)^T P (x - x0) with P diagonal   (9)"""
    return sum(p * (a - b) ** 2 for p, a, b in zip(pdiag, x, x0))


def vdot_ok(v, vdot, eps, k, e2):
    """V' <= -eps V + k ||e||^2   (9)"""
    return vdot <= -eps * v + k * e2
