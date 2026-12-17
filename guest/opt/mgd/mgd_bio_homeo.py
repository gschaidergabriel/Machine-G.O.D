"""Homeostatic plasticity and sleep-like consolidation for the GWT boost table.
Synaptic scaling toward an activity set-point that preserves relative strengths (Turrigiano 1998 PMID 9495341; Turrigiano 2008 PMID 18984155; Zenke & Gerstner 2017 PMID 28093557),
sleep downscaling (Tononi & Cirelli 2014 PMID 24411729), replay of surprising episodes interleaved with old ones (Wilson & McNaughton 1994 PMID 8036517; Buzsaki 2015 PMID 26135716;
McClelland et al. 1995 PMID 7624455; Diekelmann & Born 2010 PMID 20046194), two-process sleep regulation (Borbely 1982 PMID 7185792).
Process C is only a sinusoid here, not data. Stdlib only. Spec: docs/BIO_GWT_SPEC.md."""
import math


def synaptic_scale(boosts, target_mean, rate=0.5, cap=1.0):
    if not boosts:
        return {}
    m = sum(boosts.values()) / len(boosts)
    if m <= 0:
        return dict(boosts)
    f = 1.0 + rate * (target_mean / m - 1.0)
    return {k: min(cap, max(0.0, v * f)) for k, v in boosts.items()}


def shy_downscale(boosts, factor=0.8, prune_below=0.02):
    out = {k: v * factor for k, v in boosts.items()}
    return {k: v for k, v in out.items() if v >= prune_below}


class SleepPressure:
    def __init__(self, s_max=1.0, rise=0.02, fall=0.15, thresh=0.6):
        self.s_max, self.rise, self.fall, self.thresh, self.value = s_max, rise, fall, thresh, 0.0

    def add_activity(self, n=1):
        for _ in range(int(n)):
            self.value += self.rise * (1.0 - self.value / self.s_max) * self.s_max

    def sleep_step(self):
        self.value *= 1.0 - self.fall

    def due(self, hour=None):
        t = self.thresh if hour is None else self.thresh * (1.0 - 0.25 * math.cos(2 * math.pi * (hour - 3.0) / 24.0))
        return self.value >= t

    def snapshot(self):
        return {"value": self.value}

    def restore(self, d):
        self.value = d["value"]


def replay_schedule(episodes, k, rng):
    """Pick k distinct episodes: one quarter uniformly from the older half (interleaving), the rest by priority |rpe|+0.05 (surprise-weighted)."""
    n = min(k, len(episodes))
    if n <= 0:
        return []
    old = episodes[: len(episodes) // 2]
    picked = rng.sample(old, min(max(1, n // 4), len(old))) if old else []
    ids = {id(e) for e in picked}
    rest = [e for e in episodes if id(e) not in ids]
    while len(picked) < n and rest:
        e = rng.choices(rest, weights=[abs(x.get("rpe", 0.0)) + 0.05 for x in rest])[0]
        picked.append(e)
        rest = [x for x in rest if x is not e]
    return picked


def dream_gate(entries, min_n=4, forget_prec=0.25, compress_prec=0.45):
    """Keep / compress / forget by per-entry evidence (n, rewarded), after the idea of the Project-Frankenstein Dream Daemon consolidation gate
    (fixed rule here, the daemon uses a learned gate). Returns (new_entries, counts). Entries with n < min_n are kept (not enough evidence)."""
    out, c = {}, {"keep": 0, "compress": 0, "forget": 0}
    for k, e in entries.items():
        n = e.get("n", 0)
        prec = (e.get("rewarded", 0) / n) if n else 1.0
        if n >= min_n and prec < forget_prec:
            c["forget"] += 1
            continue
        if n >= min_n and prec < compress_prec:
            e = dict(e, boost=e["boost"] * 0.5)
            c["compress"] += 1
        else:
            c["keep"] += 1
        out[k] = e
    return out, c
