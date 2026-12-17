"""mgd_grid_v2.py -- GRIDv2x: improved GRID10 v2 engine for Machine God (draft from Paket B, docs/72h/GRIDV2.md).
Drop-in for grid_v2.GridV2Engine: step(signals|None) -> dict(winner, abstain, observed, max_score, thresh, score), to_json()/from_json().
Changes vs v2 (each measured alone, see GRIDV2.md hypothesis table): sigma warm-up (alpha=max(0.02,1/(n+1))), cold-start threshold boost, symmetric offset
(offset_weight 1.0), small z-floor in the score only (z_eps 0.01), materiality (|change| >= 0.08), baseline hold for one outlier step + 2-step evidence + full rebaseline,
abstain threshold 5.0 (instead of 4.0). Pure python (no clock, no I/O) with an OPTIONAL bit-identical Rust hot path (ctypes, libgridv2rs.so; env MGD_GRIDV2_LIB or
/opt/mgd/lib or ./lib). Without the library the python path runs (same result, ~90x slower: p50 ~7 us vs 0.08 us). Not wired anywhere: switching is the supervisor's job."""
import ctypes
import math
import os

CELLS = ["G%d" % i for i in range(1, 11)]
NC = 10
G7 = "G7"
DEFAULT = dict(alpha_base=0.10, alpha_burst=0.60, burst_k=3.0, alpha_sigma=0.02, z_floor=0.03, offset_weight=1.0, zabs=5.0, goal_bias=0.15, lam=0.7, gain=1.0,
               fatigue_alpha=0.5, recency_rate=0.1, cold_k=2.0, cold_n=30.0, z_eps=0.01, mat=0.08, hold_k=3.0, hold_n=1, acc_k=2, ret_win=0, ret_tol=0.25, ret_time_s=0.0)
# GRIDV2b: 'v2xd' = v2x + Pulsende-Erkennung (ret_win=4): kehrt ein Signal innerhalb von ret_win Schritten nach einer Rebaseline auf die alte Basis zurueck, wird sofort neu gesetzt
# (kein Halten, keine 2-Schritt-Evidenz -> kein Doppelalarm beim Puls-Ende). Default bleibt 'v2x' (unveraendert).
# GRIDV2c: 'v2xd_t' = v2xd mit zeitbasiertem Rueckkehrfenster (ret_time_s Sekunden, step(signals, t=Zeit)); nur Python, nur Option (kein Standard, keine Rust-Parity).
VARIANTS = {"v2x": {}, "v2xd": {"ret_win": 4}, "v2xd_t": {"ret_win": 4, "ret_time_s": 720.0}}
RUST_MODE = {"v2x": 1, "v2xd": 2}
FORMAT = "GRID10-v2x"
STATE_LEN = 84          # Layout der Rust-Bibliothek ohne Pulsende-Zustand; neue Bibliothek: gv2_state_len() == 104 (pb, age bei 84..103)
_ARR = ("base", "sigma", "cells", "rec", "zsum", "cnt", "sgn", "blk", "pb", "age")  # (+ "tpb" nur als Option ret_time_s)


def _clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def _find_lib():
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (os.environ.get("MGD_GRIDV2_LIB"), "/opt/mgd/lib/libgridv2rs.so", os.path.join(here, "lib", "libgridv2rs.so"),
              os.path.join(here, "..", "..", "..", "gridv2", "bin", "libgridv2rs.so")):
        if p and os.path.exists(p):
            try:
                lib = ctypes.CDLL(p)
                lib.gv2_new.restype = ctypes.c_void_p
                lib.gv2_new.argtypes = [ctypes.c_int]
                lib.gv2_step.restype = ctypes.c_int
                lib.gv2_step.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
                lib.gv2_free.argtypes = [ctypes.c_void_p]
                lib.gv2_get_state.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
                lib.gv2_set_state.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
                try:
                    lib.gv2_state_len.restype = ctypes.c_int
                    lib._slen = lib.gv2_state_len()
                except AttributeError:
                    lib._slen = 84  # older library: no ret_win support
                return lib
            except Exception:
                continue
    return None


_LIB = None
_LIB_TRIED = False


def rust_lib():
    global _LIB, _LIB_TRIED
    if not _LIB_TRIED:
        _LIB_TRIED = True
        _LIB = _find_lib()
    return _LIB


def _fresh():
    return dict(init=False, steps=0, nobs=0, last=-1, base=[0.0] * NC, sigma=[0.0] * NC, cells=[0.0] * NC, rec=[0.0] * NC,
                zsum=[0.0] * NC, cnt=[0] * NC, sgn=[0] * NC, blk=[0] * NC, pb=[0.0] * NC, age=[10 ** 6] * NC, tpb=[-1e18] * NC)


class GridV2X:
    def __init__(self, backend="auto", variant="v2x", **cfg):
        bad = set(cfg) - set(DEFAULT)
        if bad:
            raise ValueError("unknown config: " + ", ".join(sorted(bad)))
        if variant not in VARIANTS:
            raise ValueError("unknown variant: %s" % variant)
        self.variant = variant
        self.c = dict(DEFAULT, **VARIANTS[variant], **cfg)
        self._h = None
        self.s = _fresh()
        self.max_score = 0.0
        self.thresh = 0.0
        self._scores = [0.0] * NC
        want = backend in ("auto", "rust")
        if want and not cfg and rust_lib() is not None and variant in RUST_MODE and (variant == "v2x" or rust_lib()._slen >= 104):  # the Rust build only knows the named variants
            self._h = rust_lib().gv2_new(RUST_MODE[variant])
        elif backend == "rust":
            raise RuntimeError("rust backend not available (library missing or custom config)")

    @property
    def backend(self):
        return "rust" if self._h else "python"

    def __del__(self):
        try:
            if self._h and _LIB:
                _LIB.gv2_free(self._h)
        except Exception:
            pass

    # ---- state ----
    def reset(self):
        self.s = _fresh()
        if self._h:
            self._push()

    def to_json(self):
        if self._h:
            self._pull()
        s = self.s
        return {"format": FORMAT, "init": s["init"], "steps": s["steps"], "nobs": s["nobs"], "last": s["last"],
                "base": dict(zip(CELLS, s["base"])), "sigma": dict(zip(CELLS, s["sigma"])), "cells": dict(zip(CELLS, s["cells"])),
                "recency": dict(zip(CELLS, s["rec"])), "zsum": dict(zip(CELLS, s["zsum"])), "cnt": dict(zip(CELLS, s["cnt"])),
                "sgn": dict(zip(CELLS, s["sgn"])), "blk": dict(zip(CELLS, s["blk"])), "pb": dict(zip(CELLS, s["pb"])), "age": dict(zip(CELLS, s["age"]))} | ({"tpb": dict(zip(CELLS, s["tpb"]))} if self.c["ret_time_s"] else {})

    @classmethod
    def from_json(cls, d, **cfg):
        """Also accepts the old GRID10-v2 state (no zsum/cnt/sgn/nobs): cold-start boost is skipped (nobs := steps), evidence counters start empty."""
        e = cls(**cfg)
        s = _fresh()
        s["init"], s["steps"] = bool(d["init"]), int(d["steps"])
        s["nobs"] = int(d.get("nobs", d["steps"]))
        s["last"] = int(d.get("last", -1))
        for key, jk in (("base", "base"), ("sigma", "sigma"), ("cells", "cells"), ("rec", "recency"), ("zsum", "zsum"), ("cnt", "cnt"), ("sgn", "sgn"), ("blk", "blk"), ("pb", "pb"), ("age", "age")):
            src = d.get(jk) or {}
            s[key] = [(type(s[key][0])(src.get(c, s[key][0]))) for c in CELLS]
        if d.get("tpb"):
            s["tpb"] = [float(d["tpb"].get(c, -1e18)) for c in CELLS]
        e.s = s
        if e._h:
            e._push()
        return e

    def _push(self):
        s = self.s
        n = rust_lib()._slen
        a = (ctypes.c_double * n)()
        for k, name in enumerate(_ARR[:8]):
            for i in range(NC):
                a[k * 10 + i] = float(s[name][i])
        a[80], a[81], a[82], a[83] = 1.0 if s["init"] else 0.0, float(s["steps"]), float(s["nobs"]), float(s["last"])
        if n >= 104:
            for i in range(NC):
                a[84 + i], a[94 + i] = float(s["pb"][i]), float(s["age"][i])
        rust_lib().gv2_set_state(self._h, a)

    def _pull(self):
        n = rust_lib()._slen
        a = (ctypes.c_double * n)()
        rust_lib().gv2_get_state(self._h, a)
        s = self.s
        for k, name in enumerate(_ARR[:8]):
            conv = int if name in ("cnt", "sgn", "blk") else float
            s[name] = [conv(a[k * 10 + i]) for i in range(NC)]
        s["init"], s["steps"], s["nobs"], s["last"] = a[80] != 0.0, int(a[81]), int(a[82]), int(a[83])
        if n >= 104:
            s["pb"] = [float(a[84 + i]) for i in range(NC)]
            s["age"] = [int(a[94 + i]) for i in range(NC)]

    # ---- step ----
    def step(self, signals, t=None):
        # t: optionale Beobachtungszeit in Sekunden (nur fuer die Option ret_time_s; Standard ignoriert t)
        out = {"winner": "", "max_score": 0.0, "thresh": 0.0, "score": {}, "abstain": True, "observed": signals is not None}
        if signals is not None and (not isinstance(signals, dict) or set(signals) - set(CELLS)):
            raise ValueError("expected a G1..G10 mapping or None")
        x = None if signals is None else [float(signals.get(c, 0.0)) for c in CELLS]
        if self._h:
            w, ms, th = self._step_rust(x)
            self.max_score, self.thresh = ms, th
            out.update(winner=CELLS[w] if w >= 0 else "", abstain=w < 0, max_score=ms, thresh=th)
            return out
        w = self._step_py(x, t)
        out.update(winner=CELLS[w] if w >= 0 else "", abstain=w < 0, max_score=self.max_score, thresh=self.thresh)
        if x is not None and self.s["init"]:
            out["score"] = dict(zip(CELLS, self._scores))
        return out

    def _step_rust(self, x):
        lib = rust_lib()
        o = (ctypes.c_double * 3)()
        if x is None:
            w = lib.gv2_step(self._h, None, o)
        else:
            a = (ctypes.c_double * NC)(*x)
            w = lib.gv2_step(self._h, a, o)
        return w, o[0], o[1]

    def _step_py(self, x, t=None):
        c, s = self.c, self.s
        s["steps"] += 1
        self._scores = [0.0] * NC
        if x is None:
            for i in range(NC):
                s["cells"][i] = _clamp(c["lam"] * s["cells"][i], -1.0, 4.0)
                s["rec"][i] *= 1 - c["recency_rate"]
            return -1
        x = [0.0 if v < 0.0 else 1.0 if v > 1.0 else v for v in x]
        if not s["init"]:
            s["base"] = list(x)
            s["init"] = True
            return -1
        ab, abu, bk, asg, zf = c["alpha_base"], c["alpha_burst"], c["burst_k"], c["alpha_sigma"], c["z_floor"]
        ow, fa, rr = c["offset_weight"], c["fatigue_alpha"], c["recency_rate"]
        base, sigma, rec, cnt, zsum, sgn, blk = s["base"], s["sigma"], s["rec"], s["cnt"], s["zsum"], s["sgn"], s["blk"]
        s["nobs"] += 1
        asg = max(asg, 1.0 / (s["nobs"] + 1))
        best, bs = -1, 0.0
        drive = [0.0] * NC
        sc = [0.0] * NC
        rw = c["ret_win"]
        rt = c["ret_time_s"]
        rwa = rw or rt
        for i in range(NC):
            d = x[i] - base[i]
            ad = d if d >= 0 else -d
            w = ow if d < 0 else 1.0
            sg = sigma[i] + zf
            sg_z = sigma[i] + c["z_eps"]
            sc_i = (w * ad / sg_z) * (1 - fa * rec[i])
            hold = reb = False
            zs = d / sg_z
            az = zs if zs >= 0 else -zs
            sg_now = 1 if d >= 0 else -1
            if az >= c["hold_k"] and (cnt[i] == 0 or sgn[i] == sg_now):
                cnt[i] += 1
                zsum[i] += az
                sgn[i] = sg_now
                if cnt[i] >= c["acc_k"]:
                    sa = (zsum[i] / math.sqrt(cnt[i])) * (1 - fa * rec[i])
                    if sa > sc_i:
                        sc_i = sa
                hn = c["hold_n"]
                inwin = (t - s["tpb"][i]) <= rt if (rt and t is not None) else s["age"][i] <= rw
                if rwa and d < 0 and inwin and abs(x[i] - s["pb"][i]) <= c["ret_tol"] * abs(base[i] - s["pb"][i]):
                    hn = 0  # GRIDV2b Pulsende: Rueckkehr auf die Basis vor einer frischen Rebaseline
                hold = cnt[i] <= hn
                if cnt[i] > hn:
                    cnt[i] = 0
                    zsum[i] = 0.0
                    reb = True
            else:
                cnt[i] = 0
                zsum[i] = 0.0
            if w * ad < c["mat"]:
                sc_i = 0.0
            if blk[i] > 0:
                sc_i = 0.0
                blk[i] -= 1
            sc[i] = sc_i
            drive[i] = w * ad
            if best < 0 or sc_i > bs:
                best, bs = i, sc_i
            a = abu if ad > bk * sg else ab
            if hold:
                a = 0.0
            elif reb:
                a = 1.0
            if rwa:
                if reb:
                    s["pb"][i] = base[i]
                    s["age"][i] = 0
                    s["tpb"][i] = t if t is not None else -1e18
                else:
                    s["age"][i] += 1
            base[i] += a * d
            cap = bk * sg
            if ad < cap:
                cap = ad
            sigma[i] += asg * (cap - sigma[i])
        th = c["zabs"] * (1 - c["goal_bias"] * x[6])
        th *= 1 + c["cold_k"] / (1 + s["nobs"] / c["cold_n"])
        self.max_score, self.thresh, self._scores = bs, th, sc
        win = best if bs >= th else -1
        s["last"] = win
        for i in range(NC):
            s["cells"][i] = _clamp(c["lam"] * s["cells"][i] + c["gain"] * drive[i], -1.0, 4.0)
            rec[i] += rr * ((1.0 if i == win else 0.0) - rec[i])
        return win
