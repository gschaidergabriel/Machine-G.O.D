"""smallH bridge for API-OMNI-BRAIN (stdlib only, Python >= 3.8).

Every upstream model call of the omni brain goes through here:
* Gate: at most MAX_PARALLEL (default 20, env OMNIPOOL_MAX_PARALLEL) upstream calls at once; the rest wait up to
  QUEUE_WAIT seconds (env OMNIPOOL_QUEUE_WAIT), streams hold their slot until the stream is closed.
* Key choice: among the keys that are not resting, the one with the fewest calls in flight (random among ties),
  so 20 parallel calls spread over all keys of a provider instead of piling up on one.
* Caps: the smallH caps learner (modelcaps.py, shared cache with ask.sh) finds each model's real output limit and
  re-learns it from every answer; max_tokens is raised to the model's cap when the client sent none and lowered to
  it when the client asked for more; a retired model (HTTP 410) is skipped.
Switches: env MODELCAPS=off or file ~/.local/share/smallh/OFF-bridge disables caps AND gate behaviour falls back to
plain pass-through when OMNIPOOL_MAX_PARALLEL=0. Fail-open: any error in here never breaks a call. Keys are only passed
on to the discovery request of the caps learner; nothing here logs or returns them."""
import json
import os
import random
import threading
import time

MAX_PARALLEL = int(os.environ.get("OMNIPOOL_MAX_PARALLEL", "20") or 20)
QUEUE_WAIT = float(os.environ.get("OMNIPOOL_QUEUE_WAIT", "120") or 120)
DEFAULT_MAX = int(os.environ.get("OMNIPOOL_DEFAULT_MAX_TOKENS", "32000") or 32000)
OFF_FILE = os.path.expanduser("~/.local/share/smallh/OFF-bridge")


class Gate:
    """bounded parallelism with a waiting room; counters for status"""

    def __init__(self, limit):
        self.limit = limit
        self.active = 0
        self.waiting = 0
        self.peak = 0
        self.total = 0
        self.rejected = 0
        self._c = threading.Condition()

    def acquire(self, timeout):
        end = time.time() + timeout
        with self._c:
            self.waiting += 1
            try:
                while self.limit > 0 and self.active >= self.limit:
                    left = end - time.time()
                    if left <= 0:
                        self.rejected += 1
                        return False
                    self._c.wait(left)
                self.active += 1
                self.total += 1
                self.peak = max(self.peak, self.active)
                return True
            finally:
                self.waiting -= 1

    def release(self):
        with self._c:
            self.active = max(0, self.active - 1)
            self._c.notify()

    def snapshot(self):
        with self._c:
            return {"limit": self.limit, "active": self.active, "waiting": self.waiting, "peak": self.peak, "total": self.total, "rejected": self.rejected}


GATE = Gate(MAX_PARALLEL)
_local = threading.local()
_kl = threading.Lock()
INFLIGHT = {}
_caps_obj = [None]


class _Held:
    """a streaming response that keeps its gate slot until it is exhausted or closed"""

    def __init__(self, res):
        self._res = res
        self._done = False
        self._l = threading.Lock()

    def _free(self):
        with self._l:
            if self._done:
                return
            self._done = True
        GATE.release()

    def __iter__(self):
        try:
            for ln in self._res:
                yield ln
        finally:
            self._free()

    def close(self):
        try:
            cl = getattr(self._res, "close", None)
            if cl:
                cl()
        finally:
            self._free()

    def __getattr__(self, name):
        return getattr(self._res, name)

    def __del__(self):
        try:
            self._free()
        except Exception:  # noqa: BLE001
            pass


def run(fn, c, cands, body, stream, app, klasse):
    """gate around one beschaffe call; nested calls (e.g. the switchyard judge) pass straight through"""
    if MAX_PARALLEL <= 0 or getattr(_local, "depth", 0) > 0:
        return fn(c, cands, body, stream, app, klasse)
    if not GATE.acquire(QUEUE_WAIT):
        return None, ["smallH gate: %d parallel calls busy, waited %ds" % (GATE.limit, int(QUEUE_WAIT))]
    _local.depth = 1
    try:
        r = fn(c, cands, body, stream, app, klasse)
    except BaseException:
        GATE.release()
        raise
    finally:
        _local.depth = 0
    if stream and r and r[0] is not None:
        return (_Held(r[0]),) + tuple(r[1:])
    GATE.release()
    return r


def key_waehlen(p, m=None):
    """key choice is the key warden's (ledger, learned caps, least in flight); None if all rest"""
    from . import schluesselwart
    return schluesselwart.select(p, m)


class use_key:
    """context: count one call in flight on this key"""

    def __init__(self, tok):
        from . import core
        self.h = core.token_hash(tok)
        self.tok = tok

    def __enter__(self):
        from . import schluesselwart
        self._w = schluesselwart.benutzt(self.tok)
        self._w.__enter__()
        with _kl:
            INFLIGHT[self.h] = INFLIGHT.get(self.h, 0) + 1
        return self

    def __exit__(self, *a):
        self._w.__exit__(*a)
        with _kl:
            INFLIGHT[self.h] = max(0, INFLIGHT.get(self.h, 1) - 1)
        return False


def _on():
    return os.environ.get("MODELCAPS") != "off" and not os.path.exists(OFF_FILE)


def _caps():
    if _caps_obj[0] is None:
        from . import modelcaps
        _caps_obj[0] = modelcaps.Caps()
    return _caps_obj[0]


def plan_body(p, m, cur, tok):
    """-> (body with a learned max_tokens, plan or None). plan.dead means the model is retired: caller should skip it"""
    if not _on() or not tok:
        return cur, None
    try:
        from . import core
        est = len(json.dumps(cur.get("messages", []))) // 3 + 50
        pl = _caps().plan(p, m, core.chat_url(p) or "", est, tok)
    except Exception:  # noqa: BLE001
        return cur, None
    if pl.dead or not pl.known:
        return cur, pl
    req = cur.get("max_tokens")
    try:
        req = int(req) if req else 0
    except (TypeError, ValueError):
        req = 0
    cap = min(req, pl.max_tokens) if req else min(pl.max_tokens, DEFAULT_MAX)
    return {**cur, "max_tokens": max(1, cap)}, pl


def learn(p, m, status, text, elapsed_s, requested, est_in=0):
    """feed one answer back; returns a corrected max_tokens worth one immediate retry, else None"""
    if not _on():
        return None
    try:
        return _caps().learn(p, m, int(status), text or "", int(elapsed_s * 1000), int(requested or 0), int(est_in or 0))
    except Exception:  # noqa: BLE001
        return None


def stats():
    d = GATE.snapshot()
    with _kl:
        d["keys_in_flight"] = sum(INFLIGHT.values())
        d["keys_busy"] = sum(1 for v in INFLIGHT.values() if v > 0)
    d["caps_on"] = _on()
    d["default_max_tokens"] = DEFAULT_MAX
    return d
