#!/usr/bin/env python3
"""mgd_fasgwt_debounce (FAS2): input debounce BEFORE the FAS-GWT. Stdlib only, pure logic, no I/O, no clock of its own (time is passed in).
The live shadow (docs/72h/FAS-GWT.md, LIVE-AUSWERTUNG) showed: FAS floods (37.7 broadcasts / 100 posts), 96.7 % of the broadcasts repeat an already sent signal, because a few
kinds (cdaemon.reflection ...) change their text with every post, the router lets them through and every post shifts the field. This module decides per accepted post whether FAS
gets it. Rules, in this order (first hit wins):
  1. sig < sig_min and not a veto kind                      -> drop 'below_sig'
  2. first sight of (kind,key), concept change vs the last FED one, or severity rise >= sev_jump  -> FEED (a state change is news)  [veto kinds: also fed when sig < sig_min]
  3. same normalised content hash as the last FED one of (kind,key) within `window` s -> drop 'dedup_hash'   (value equal, or text equal after digits/space/case normalisation)
  4. same concept, less than `gap` s since the last FED post of this KIND (any key)     -> drop 'throttle'
  5. otherwise FEED (same state, but a long time has passed).
Parameters (registered in fasgwt/prereg_fas2.json BEFORE the run): sig_min, window, gap, sev_jump."""
import hashlib, re

VETO_KINDS = ("immune.unit_down", "omni.backend", "kanal.ausfall", "amygdala.alarm")
DEFAULTS = dict(sig_min=0.3, window=900.0, gap=900.0, sev_jump=0.2)    # P0, registered default; calibration grid in prereg_fas2.json
MAX_KEYS = 400
_num, _ws = re.compile(r"\d+(?:[.,]\d+)?"), re.compile(r"\s+")


def content_hash(text="", value=None):
    """hash of the post's content: the value if one is given, else the text with numbers -> '#', lower case, collapsed blanks (so 'load 3.1' and 'load 4.7' are the same content)"""
    s = str(value) if value is not None else _ws.sub(" ", _num.sub("#", str(text or "").lower())).strip()
    return hashlib.sha1(s.encode("utf-8", "replace")).hexdigest()[:12]


def params_hash(p):
    return hashlib.sha1(repr(sorted(p.items())).encode()).hexdigest()[:10]


class Debounce:
    def __init__(self, **p):
        self.p = dict(DEFAULTS)
        self.p.update({k: float(v) for k, v in p.items() if k in DEFAULTS})
        self.last = {}          # (kind,key) -> dict(h, t, concept, sev)  of the last FED post
        self.kind_t = {}        # kind -> t of the last fed post
        self.counts = {}

    @classmethod
    def from_env(cls, spec):
        """'sig_min=0.3,window=900,gap=900,sev_jump=0.2' (MGD_FASGWT_DEBOUNCE_PARAMS); bad entries are ignored"""
        p = {}
        for part in str(spec or "").split(","):
            if "=" in part:
                k, v = part.split("=", 1)
                try:
                    p[k.strip()] = float(v)
                except ValueError:
                    pass
        return cls(**p)

    def decide(self, kind, key, text="", value=None, sev=0.0, sig=0.0, concept="", t=0.0):
        """-> (feed: bool, reason: str, content_hash: str). Records the post as 'fed' when feed is True."""
        h = content_hash(text, value)
        sev, sig, t = float(sev or 0.0), float(sig if sig is not None else 1.0), float(t)
        lk, p = (kind, key), self.p
        prev = self.last.get(lk)
        veto = kind in VETO_KINDS
        if sig < p["sig_min"] and not veto:
            return self._out(False, "below_sig", h)
        if prev is None:
            return self._feed(lk, kind, h, t, concept, sev, "first")
        if concept != prev["concept"] or sev - prev["sev"] >= p["sev_jump"]:
            return self._feed(lk, kind, h, t, concept, sev, "state_change")
        if sig < p["sig_min"]:
            return self._out(False, "below_sig", h)
        if h == prev["h"] and t - prev["t"] < p["window"]:
            return self._out(False, "dedup_hash", h)
        if t - self.kind_t.get(kind, -1e18) < p["gap"]:
            return self._out(False, "throttle", h)
        return self._feed(lk, kind, h, t, concept, sev, "elapsed")

    def _feed(self, lk, kind, h, t, concept, sev, why):
        self.last[lk] = {"h": h, "t": t, "concept": concept, "sev": sev}
        self.kind_t[kind] = t
        if len(self.last) > MAX_KEYS:
            for k in sorted(self.last, key=lambda k: self.last[k]["t"])[:len(self.last) - MAX_KEYS]:
                del self.last[k]
        return self._out(True, why, h)

    def _out(self, feed, reason, h):
        self.counts[reason] = self.counts.get(reason, 0) + 1
        return feed, reason, h
