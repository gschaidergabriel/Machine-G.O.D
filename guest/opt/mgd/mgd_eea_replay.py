#!/usr/bin/env python3
"""Replay consolidation for the EEA (complementary learning systems, McClelland et al. 1995; offline replay, arXiv 2007.09560 'Overfitted Brain'): recorded episodes are replayed offline,
a small parameter grid is fitted on the older part and ACCEPTED only if it also beats the current setting on the held-out newer part (consolidation gate). The result is a PROPOSAL
(dict of overlay keys) for the loop; this module never writes a live file. fit(episodes, score, grid, current) -> {"accept","params","train","valid","base_valid"}.
`score(episode, params) -> float` (higher is better) is supplied by the caller (bench: ignition F1 on a recorded episode). Pure, deterministic, stdlib only."""


def _mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else 0.0


def fit(episodes, score, grid, current, min_gain=0.0, split=0.5):
    n = len(episodes)
    k = max(1, int(n * split))
    train, valid = episodes[:k], episodes[k:] or episodes[:k]
    best = None
    for p in grid:
        s = _mean(score(e, p) for e in train)
        if best is None or s > best[0] + 1e-12:
            best = (s, p)
    base_v = _mean(score(e, current) for e in valid)
    val = _mean(score(e, best[1]) for e in valid)
    return {"accept": val > base_v + min_gain + 1e-12, "params": best[1], "train": best[0], "valid": val, "base_valid": base_v}
