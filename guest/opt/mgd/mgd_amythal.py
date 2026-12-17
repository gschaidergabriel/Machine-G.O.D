#!/usr/bin/env python3
"""mgd_amythal: optional native hot paths (Rust crate amythal, C ABI through ctypes: stdlib only, no pip) for the amygdala lexicon scan and the thalamus gate.
The Python implementations (mgd_amygdala, mgd_thalamus_gate) stay the reference and the fallback; the native library must give IDENTICAL numbers (tests: test_mgd_amythal.py, amythal/parity.py).
The library is used only when (1) it loads, (2) its generated tables have the same digest as the Python tables, (3) switch is not off.
Switches: env MGD_AMYTHAL=0|off|aus, or the flag file ~/.machine-god/amythal/AUS. Library search: env MGD_AMYTHAL_LIB, /opt/mgd/lib/libamythal.so, <this dir>/lib/libamythal.so.
Pure local calls (a shared library, nothing else leaves the process)."""
import ctypes, hashlib, os, threading

_LIB = None
_TRIED = False
_WHY = "not tried"
NCAT = 10


def tables_digest():
    import mgd_amygdala_lex as L
    import mgd_amygdala as A
    return hashlib.sha256(repr((L.LEX, A.SIG_LEX, L.NEGATORS, L.INTENSIFIERS, L.STOPWORDS, L.CONTRACTIONS)).encode()).hexdigest()[:16]


def _off():
    env = os.environ.get("MGD_AMYTHAL", "").strip().lower()
    return env in ("0", "off", "aus", "false") or os.path.exists(os.path.join(os.path.expanduser("~"), ".machine-god", "amythal", "AUS"))


def _load():
    global _LIB, _TRIED, _WHY
    if _TRIED:
        return _LIB
    _TRIED = True
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (os.environ.get("MGD_AMYTHAL_LIB", ""), "/opt/mgd/lib/libamythal.so", os.path.join(here, "lib", "libamythal.so")):
        if not p or not os.path.exists(p):
            continue
        try:
            lib = ctypes.CDLL(p)
            lib.amy_table_digest.restype = ctypes.c_char_p
            if lib.amy_table_digest().decode() != tables_digest():
                _WHY = "table digest differs (%s): regenerate with amythal/gen_lex_rs.py and rebuild" % p
                continue
            lib.amy_scan.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_int, ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_uint64)]
            lib.amy_scan.restype = ctypes.c_int
            lib.thal_new.argtypes, lib.thal_new.restype = [ctypes.c_uint32], ctypes.c_void_p
            lib.thal_free.argtypes, lib.thal_free.restype = [ctypes.c_void_p], None
            lib.thal_gate.argtypes = [ctypes.c_void_p, ctypes.c_double, ctypes.c_int, ctypes.c_double, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
            lib.thal_gate.restype = ctypes.c_int
            lib.thal_rueckkanal.argtypes, lib.thal_rueckkanal.restype = [ctypes.c_void_p, ctypes.c_uint32], ctypes.c_int
            lib.thal_habit.argtypes, lib.thal_habit.restype = [ctypes.c_void_p, ctypes.c_int], ctypes.c_double
            lib.thal_feedback.argtypes, lib.thal_feedback.restype = [ctypes.c_void_p, ctypes.c_int], ctypes.c_double
            _LIB, _WHY = lib, "loaded " + p
            break
        except (OSError, AttributeError) as e:
            _WHY = "load failed: %s" % type(e).__name__
    else:
        if _LIB is None and _WHY == "not tried":
            _WHY = "library not found"
    return _LIB


def available():
    return (not _off()) and _load() is not None


def why():
    _load()
    return "off by switch" if _off() else _WHY


_TL = threading.local()                                                      # one output buffer per thread (the GUI loop and the prompt path run concurrently)


def scan(text, signal=False):
    """-> (scores[10] in the order hostile, identity_attack, manipulation, loss_rejection, system_probe, warmth_bond, outage, security, urgent, money; 0.0 = absent, fingerprint int) or None when not available"""
    if _off() or _load() is None:
        return None
    b = (text if isinstance(text, str) else "" if text is None else str(text))[:8000].encode("utf-8", "replace")
    if not hasattr(_TL, "sc"):
        _TL.sc, _TL.fp = (ctypes.c_double * NCAT)(), ctypes.c_uint64()
    if _LIB.amy_scan(b, len(b), 1 if signal else 0, _TL.sc, ctypes.byref(_TL.fp)) != 0:
        return None
    return list(_TL.sc), _TL.fp.value


class Gating:
    """native twin of mgd_thalamus_gate.Gating (same constructor flags, same gate() result tuple)"""
    def __init__(self, erholung=True, burst_streng=True):
        lib = _load()
        if lib is None or _off():
            raise RuntimeError("native amythal not available: " + why())
        self.lib, self.h = lib, lib.thal_new((1 if erholung else 0) | (2 if burst_streng else 0))

    def __del__(self):
        try:
            self.lib.thal_free(self.h)
        except Exception:                                                     # noqa: BLE001
            pass

    def gate(self, now, modus_idx, vigilanz, sigs):
        """sigs: list of (kanal_idx, hash_u64, wert, flags) flags bit0 echtes_signal bit1 override -> (warmup, [(gain, flags)])"""
        n = len(sigs)
        k = (ctypes.c_uint8 * max(1, n))(*[s[0] for s in sigs])
        h = (ctypes.c_uint64 * max(1, n))(*[s[1] & 0xFFFFFFFFFFFFFFFF for s in sigs])
        w = (ctypes.c_double * max(1, n))(*[float(s[2]) for s in sigs])
        f = (ctypes.c_uint8 * max(1, n))(*[s[3] for s in sigs])
        og = (ctypes.c_double * max(1, n))()
        of = (ctypes.c_uint8 * max(1, n))()
        r = self.lib.thal_gate(self.h, float(now), int(modus_idx), float(vigilanz), n, k, h, w, f, og, of)
        if r < 0:
            raise ValueError("thal_gate %d" % r)
        return bool(r), [(og[i], of[i]) for i in range(n)]

    def rueckkanal(self, mask):
        self.lib.thal_rueckkanal(self.h, mask)

    def habit(self, k):
        return self.lib.thal_habit(self.h, k)

    def feedback(self, k):
        return self.lib.thal_feedback(self.h, k)
