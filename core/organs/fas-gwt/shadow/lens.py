"""Cognitive emergent lens (shadow only, no authority): geometric pooling of layer distributions + bounded reentry to a fixed point.
Every layer gives a distribution p_j over the SAME candidate space (index 0 = WAIT) and a confidence c_j in [0,1].
Collapse (a resolved focus) needs a sealed discriminator PASS and exactly one survivor; otherwise status is UNKNOWN."""
import math

EPS = 1e-9


def _norm(v):
    s = sum(v)
    return [x / s for x in v]


def pool(ps, cs, w, beta=1.):
    """p ~ prod_j (p_j+eps)^(w_j*c_j): a confident layer with weight shapes the focus, an unconfident one drops out (exponent 0 = flat)."""
    k = len(ps[0])
    logp = [sum(beta * wj * cj * math.log(pj[i] + EPS) for pj, cj, wj in zip(ps, cs, w)) for i in range(k)]
    m = max(logp)
    return _norm([math.exp(x - m) for x in logp])


def reentry(p, w, M, alpha=.2, tol=1e-12, max_iter=200):
    """q' = (1-alpha) p + alpha * sum_j w_j M_j q with column-stochastic M_j: L1-contraction factor alpha, so the fixed point is unique."""
    q = list(p)
    for i in range(max_iter):
        mix = [sum(wj * sum(Mj[r][c] * q[c] for c in range(len(q))) for wj, Mj in zip(w, M)) for r in range(len(q))]
        q2 = _norm([(1 - alpha) * a + alpha * b for a, b in zip(p, mix)])
        res = sum(abs(a - b) for a, b in zip(q, q2)); q = q2
        if res < tol:
            break
    return q, res


def js(a, b):
    m = [(x + y) / 2 for x, y in zip(a, b)]
    kl = lambda u, v: sum(x * math.log2((x + EPS) / (y + EPS)) for x, y in zip(u, v) if x > 0)
    return (kl(a, m) + kl(b, m)) / 2


def step(ps, cs, w, M=None, evidence=None, alpha=.2, beta=1.):
    """-> ShadowFocus dict: focus index, q, per-layer disagreement (JS bits), residual, status.
    evidence = {"pass": bool, "survivors": int} from a sealed discriminator; absent -> UNKNOWN (majority/recurrence never resolves)."""
    w = _norm(list(w))
    p = pool(ps, cs, w, beta)
    k = len(p)
    M = M or [[[1. if r == c else 0. for c in range(k)] for r in range(k)] for _ in ps]  # identity reentry unless layers declare coupling
    q, res = reentry(p, w, M, alpha)
    focus = max(range(k), key=q.__getitem__)
    resolved = bool(evidence and evidence.get("pass") and evidence.get("survivors") == 1)
    return {"focus": focus, "q": q, "disagreement": [js(pj, q) for pj in ps], "residual": res,
            "status": "RESOLVED" if resolved else "UNKNOWN", "authority": "none", "live_writes": 0}


class Controller:
    """Entropy steering of shadow logits (log p - .2 r)/T + b*1_WAIT. Every 32 events, after two consecutive out-of-band readings T moves by .05;
    b moves -0.1 after three WAITs with an eligible check, +0.1 when no check has positive utility. T in [.6,1.6], b in [-1,1]."""
    def __init__(self):
        self.T, self.b, self.r, self.bad, self.wait_streak, self.t = 1., 0., None, 0, 0, 0

    def logits(self, p):
        self.r = self.r or [0.] * len(p)
        return [(math.log(x + EPS) - .2 * ri) / self.T + (self.b if i == 0 else 0.) for i, (x, ri) in enumerate(zip(p, self.r))]

    def observe(self, focus_idx, eligible_check, util_positive, kind):
        self.t += 1
        self.r = [.9 * ri + (1. if i == focus_idx else 0.) for i, ri in enumerate(self.r or [0.] * (focus_idx + 1))]
        self.wait_streak = self.wait_streak + 1 if (focus_idx == 0 and eligible_check) else 0
        if self.wait_streak >= 3:
            self.b = max(-1., self.b - .1); self.wait_streak = 0
        elif not util_positive and focus_idx == 0:
            self.b = min(1., self.b + .1)
        if self.t % 32 == 0:
            out = kind in ("monopoly", "noise")
            self.bad = self.bad + 1 if out else 0
            if self.bad >= 2:
                self.T = min(1.6, self.T + .05) if kind == "monopoly" else max(.6, self.T - .05)


class Calibrator:
    """Online per-layer calibration of the self-declared confidence: c_eff = c * max(0, (acc - chance) / (1 - chance)), acc = EMA of the layer's
    top pick matching the known outcome (chance = 1/(K-1) over the non-WAIT candidates). A layer that is no better than chance gets weight 0 (flat), never a guess."""
    def __init__(self, n_layers, k, rate=.05):
        self.acc, self.chance, self.rate = [1. / (k - 1)] * n_layers, 1. / (k - 1), rate

    def apply(self, cs):
        return [c * max(0., (a - self.chance) / (1 - self.chance)) for c, a in zip(cs, self.acc)]

    def update(self, tops, truth):
        self.acc = [(1 - self.rate) * a + self.rate * (t == truth) for a, t in zip(self.acc, tops)]
