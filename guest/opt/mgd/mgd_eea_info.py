#!/usr/bin/env python3
"""Separate measurement channels of the FRANKENSTEIN EEA v1.0 spec (11.5, paper section 7): transfer entropy, PID synergy (Williams-Beer I_min), effective information,
causal emergence, mixed finite differences, permutation null model. Discrete data, bits, plug-in estimators, stdlib only.
DIAGNOSTICS ONLY: a high value here is never 'verified functional emergence'. Tests: test_mgd_eea_info.py."""
import math, random
from collections import Counter


def _h(counts, n):
    return -sum(c / n * math.log2(c / n) for c in counts.values() if c)


def entropy_bits(seq):
    seq = list(seq)
    return _h(Counter(seq), len(seq)) if seq else 0.0


def mutual_info(x, y):
    x, y = list(x), list(y)
    return entropy_bits(x) + entropy_bits(y) - entropy_bits(list(zip(x, y))) if x else 0.0


def transfer_entropy(x, y, z=None):
    """TE x->y (| z), history 1, plug-in: sum p(y1,y0,x0,z0) log2 p(y1|y0,x0,z0) / p(y1|y0,z0)"""
    n = len(y) - 1
    if n <= 0:
        return 0.0
    zz = z if z is not None else [0] * len(y)
    full = Counter((y[t + 1], y[t], x[t], zz[t]) for t in range(n))
    cond_xy = Counter((y[t], x[t], zz[t]) for t in range(n))
    nxt = Counter((y[t + 1], y[t], zz[t]) for t in range(n))
    cond_y = Counter((y[t], zz[t]) for t in range(n))
    te = 0.0
    for (y1, y0, x0, z0), c in full.items():
        te += c / n * math.log2((c / cond_xy[(y0, x0, z0)]) / (nxt[(y1, y0, z0)] / cond_y[(y0, z0)]))
    return max(0.0, te)


def _spec(x, y, v):
    """specific information I(X; Y=v) = sum_x p(x|v) log2 p(v|x)/p(v)"""
    n = len(y)
    px, pxy = Counter(x), Counter(zip(x, y))
    pv = sum(1 for t in y if t == v) / n
    return sum(c / (n * pv) * math.log2((c / px[a]) / pv) for (a, b), c in pxy.items() if b == v)


def pid(x1, x2, y):
    n = len(y)
    py = Counter(y)
    red = sum(c / n * min(_spec(x1, y, v), _spec(x2, y, v)) for v, c in py.items())
    i1, i2, i12 = mutual_info(x1, y), mutual_info(x2, y), mutual_info(list(zip(x1, x2)), y)
    return {"redundancy": red, "unique1": i1 - red, "unique2": i2 - red, "synergy": i12 - i1 - i2 + red}


def _kl(p, q):
    return sum(a * math.log2(a / b) for a, b in zip(p, q) if a > 0)


def effective_information(T):
    """EI under a uniform intervention distribution: mean KL(T_i || mean row), bits"""
    n = len(T)
    avg = [sum(T[i][j] for i in range(n)) / n for j in range(len(T[0]))]
    return sum(_kl(row, avg) for row in T) / n


def causal_emergence(T, partition):
    macro = [[sum(T[i][j] for j in b) for b in partition] for a in partition for i in a]
    rows, k = [], 0
    for a in partition:
        rows.append([sum(macro[k + m][c] for m in range(len(a))) / len(a) for c in range(len(partition))])
        k += len(a)
    mi, ma = effective_information(T), effective_information(rows)
    return {"ei_micro": mi, "ei_macro": ma, "delta_ei": ma - mi}


def mixed_difference(f, x, i, j, d):
    def at(di, dj):
        v = list(x)
        v[i] += di
        v[j] += dj
        return f(v)
    return (at(d, d) - at(d, 0) - at(0, d) + at(0, 0)) / (d * d)


def with_null(est, args, n_perm=100, seed=0):
    """estimate + permutation null of the first argument (estimator config and sample count recorded)"""
    rng = random.Random(seed)
    e = est(*args)
    a = list(args[0])
    null = []
    for _ in range(n_perm):
        rng.shuffle(a)
        null.append(est(a, *args[1:]))
    null.sort()
    p95 = null[min(len(null) - 1, int(0.95 * len(null)))]
    return {"estimate": e, "null_mean": sum(null) / len(null), "null_p95": p95, "p_value": (1 + sum(1 for v in null if v >= e)) / (1 + n_perm),
            "n": len(args[0]), "n_perm": n_perm, "estimator": getattr(est, "__name__", "lambda")}
