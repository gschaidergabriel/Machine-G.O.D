"""Error rate with honest statistics. rate = FAILURES / (pass+fail); 'unknown' outcomes are counted apart."""
import math
from typing import Dict, List, Tuple


def wilson(fails: int, n: int, z: float = 1.96) -> Tuple[float, float]:
    """Two-sided Wilson score interval for the failure share. n == 0 -> (0.0, 1.0)."""
    if n <= 0:
        return (0.0, 1.0)
    p = fails / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def n_needed(target: float = 0.02, z: float = 1.96) -> int:
    """Smallest n with ZERO failures whose Wilson upper bound is below target (0.02 -> 189).
    The one-sided rule of three would say 150; with this two-sided interval 150 zero-failure tasks give hi=0.025."""
    n = 1
    while wilson(0, n, z)[1] >= target:
        n += 1
    return n


def summarize(outcomes: List[str], target: float = 0.02) -> Dict:
    n_pass, n_fail = outcomes.count("pass"), outcomes.count("fail")
    n = n_pass + n_fail
    lo, hi = wilson(n_fail, n)
    if n == 0:
        verdict = "keine_daten"
    elif lo >= target:
        verdict = "ueber_ziel"
    elif hi < target:
        verdict = "belegt_unter_ziel"
    else:
        verdict = "unbelegt"
    return {"n_pass": n_pass, "n_fail": n_fail, "n_unknown": len(outcomes) - n, "n": n,
            "rate": (n_fail / n) if n else 0.0, "ci_lo": lo, "ci_hi": hi,
            "n_needed": n_needed(target), "verdict": verdict}
