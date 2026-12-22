"""the GWT router weighs signals by the self (KV 'ich', mirrored by host/mgd_ich.py): a signal below the significance floor that touches what
matters to the self is delivered; without a self, or with a stale mirror, the router behaves exactly as before. Stub store, no DB."""
import copy
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mgd_gwt_router as R  # noqa: E402

NOW = 1_800_000_000.0
ICH = {"ts": NOW - 60, "wichtig": {"Andreas": {"wert": 8.0}, "Puls": {"wert": 0.2}}, "spannungen": [{"was": "meine Stimme ist nicht hörbar"}]}


class Store:
    def __init__(self, kv):
        self.kv, self._lock, self.registry = kv, threading.RLock(), None

    def mode(self):
        return "active"

    def _get(self, k, default=None):
        return copy.deepcopy(self.kv.get(k, default))

    def _put(self, k, v):
        self.kv[k] = copy.deepcopy(v)

    def cycle(self, prompt, pool, budget):
        return {"selected": list(pool), "excluded": {}, "scored": [{"cand": c} for c in pool]}

    def record_broadcast(self, ids):
        pass


def router(kv):
    r = R.Router.__new__(R.Router)
    r.store, r.clock, r.drops = Store(kv), (lambda: NOW), {}
    return r


def signal(text, sig=0.35):
    return {"seq": 1, "id": "sig:cdaemon.reflection:x", "system": "cdaemon", "kind": "cdaemon.reflection", "key": "x", "text": text, "sev": 0.3, "sig": sig,
            "lane": "thought", "t": NOW - 10, "ttl": 900, "claude": None, "rej": ""}


def kv(ich=None, text="Andreas fragt nach seiner Tasse"):
    d = {"tuning": {"claude_min_sig": 0.5}, "router": {"queue": [signal(text)]}}
    if ich is not None:
        d["ich"] = ich
    return d


def test_weight_function():
    g = R.Router.ich_gewicht
    assert g({}, "Andreas") == 1.0 and g(ICH, "nichts davon") == 1.0
    assert g(ICH, "Andreas fragt") == 1.8 and g(ICH, "Puls tick") == 1.0          # below 0.5 does not count
    assert g(ICH, "stimme nicht hörbar, lautsprecher") == 1.5                        # tension match
    assert g({"wichtig": {"x": "bad"}, "spannungen": [None]}, "x") == 1.0           # garbage tolerated
    assert g({"wichtig": {"a": 50, "b": 50, "c": 50}}, "a b c") == R.ICH_MAX        # capped


def test_self_delivers_what_matters_but_empty_self_changes_nothing(monkeypatch):
    monkeypatch.setattr(R.G, "lane_competes", lambda lane: True)
    r = router(kv(ICH))
    out = r.cycle("prompt", [], budget_chars=260)
    assert out["ich"]["aktiv"] and out["ich"]["gewichtet"] == ["sig:cdaemon.reflection:x"]
    assert r.store.kv["router"]["queue"][0]["claude"] in ("delivered", "shadow") and "Andreas" in out["line"]
    r = router(kv())
    out = r.cycle("prompt", [], budget_chars=260)
    assert not out["ich"]["aktiv"] and r.store.kv["router"]["queue"][0]["claude"] == "dropped" and out["line"] == ""


def test_stale_mirror_and_unrelated_text_are_ignored(monkeypatch):
    monkeypatch.setattr(R.G, "lane_competes", lambda lane: True)
    r = router(kv(dict(ICH, ts=NOW - 2 * R.ICH_STALE_S)))
    r.cycle("prompt", [])
    assert r.store.kv["router"]["queue"][0]["claude"] == "dropped"
    r = router(kv(ICH, text="arXiv Artikel über Reservoir Computing"))
    out = r.cycle("prompt", [])
    assert out["ich"]["aktiv"] and out["ich"]["gewichtet"] == [] and r.store.kv["router"]["queue"][0]["claude"] == "dropped"
