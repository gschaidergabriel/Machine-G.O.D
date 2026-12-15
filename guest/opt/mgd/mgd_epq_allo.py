#!/usr/bin/env python3
"""Allostatic set-point shift for the EPQ (Sterling 2012; arXiv 2109.06580 for the control view): under chronic load the personality vector P is pulled toward a slowly following
set-point sp instead of staying where the load pushed it, so the response to a NEW test stimulus under chronic load does not saturate. step(P, sp, rate, tau, max_shift) -> (P', sp').
rate = 0 is the identity (organ unchanged). The set-point is bounded (|sp| <= max_shift) so it cannot absorb a real change of character; recovery is the same pull back. Pure, stdlib only.
Not wired into mgd_cdaemon.py (not my file): patch text in docs/72h/berichte/loop2-patches/cdaemon_allo.patch.txt."""


def step(P, sp, rate, tau, max_shift=1.0):
    if not rate:
        return list(P), list(sp)
    sp2 = [max(-max_shift, min(max_shift, s + tau * (p - s))) for s, p in zip(sp, P)]
    P2 = [max(-1.0, min(1.0, p - rate * (p - s))) for p, s in zip(P, sp2)]
    return P2, sp2
