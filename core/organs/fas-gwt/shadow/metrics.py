"""Emergence measures on observable logs (bits). Shadow only: reads receipts/logs, writes nothing live.
Z = joint proposal ids per event (WAIT is an ordinary id), Y = next recorded discriminator outcome or None (= UNKNOWN)."""
import math
from collections import Counter


def H(xs):
    n = len(xs)
    return -sum(c / n * math.log2(c / n) for c in Counter(xs).values()) if n else 0.


def cond_H(xs, given):
    """H(X|G) = H(X,G) - H(G)."""
    return H(list(zip(xs, given))) - H(given)


def total_correlation(cols):
    """TC = sum_j H(Z_j) - H(Z_J): redundancy shared between layers (bits)."""
    return sum(H(c) for c in cols) - H(list(zip(*cols)))


def mutual_info(a, b):
    return H(a) + H(b) - H(list(zip(a, b)))


def predictive_gain(z, y, alpha=1.):
    """Held-out log-loss improvement (bits/event) of P(Y|Z_t) over the marginal P(Y); chronological 50/50 split, add-alpha smoothing.
    Events whose outcome is None are UNKNOWN and skipped, never counted as success or failure."""
    pairs = [(a, b) for a, b in zip(z, y) if b is not None]
    if len(pairs) < 8:
        return None
    half = len(pairs) // 2
    tr, te = pairs[:half], pairs[half:]
    ys = sorted({b for _, b in pairs}); ky = len(ys)
    mc, cc = Counter(b for _, b in tr), {}
    for a, b in tr:
        cc.setdefault(a, Counter())[b] += 1
    gain = 0.
    for a, b in te:
        pm = (mc[b] + alpha) / (len(tr) + alpha * ky)
        c = cc.get(a, Counter()); pc = (c[b] + alpha) / (sum(c.values()) + alpha * ky)
        gain += math.log2(pc) - math.log2(pm)
    return gain / len(te)


def classify(z, y, gain_gate=0.02, window=256):
    """monopoly / noise / structured / unknown for the last `window` events (thresholds from the preregistered concept)."""
    z, y = z[-window:], y[-window:]
    if not z:
        return {"kind": "unknown"}
    occ = max(Counter(z).values()) / len(z)
    k = max(2, len(set(z)))
    h = cond_H(z[1:], z[:-1]) / math.log2(k) if len(z) > 1 else 0.
    g = predictive_gain(z, y)
    if occ > .8:
        kind = "monopoly"
    elif g is None:
        kind = "unknown"
    elif h > .65 and g <= gain_gate:
        kind = "noise"
    elif .25 <= h <= .65 and g > gain_gate:
        kind = "structured"
    else:
        kind = "mixed"
    return {"kind": kind, "occupancy": occ, "h_norm": h, "gain": g}


def measure(layer_ids, y):
    """layer_ids: list of per-layer id sequences (equal length). Returns the per-layer-set emergence report."""
    z = list(zip(*layer_ids))
    return {"H": H(z), "TC": total_correlation(layer_ids), **classify(z, y)}
