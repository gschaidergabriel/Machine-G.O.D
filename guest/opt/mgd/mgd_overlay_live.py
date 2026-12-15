#!/usr/bin/env python3
"""mgd_overlay_live: the READ side of the 2-hour loop's accepted overlays (docs/72h/LOOP.md). Organs call get(organ, key, default); without a live overlay (no file, kill file,
unknown key, value out of range, not a number) the default comes back unchanged, so organ behaviour is byte-identical to before.
  file   : <MGD_LOOP_HOME or ~/.mgd/loop>/overlay_live.json = {adapter: {key: value}} (written only by `mgd_loop.py apply`)
  kill   : file ~/.machine-god/loop/OVERLAY_AUS (or $MGD_OVERLAY_KILL) -> every get() returns the default at once (also through the cache)
  cache  : 30 s (clock injectable); kill file is checked on every call (cheap stat)
  bounds : BOUNDS = per organ key (lo, hi), identical to the loop's SPEC ranges (test); a value outside is ignored, never clipped
  rollback(): restore the newest overlay_live.json.vor-* backup; disable()/enable(): create/remove the kill file
  override(d): in-memory overlay for tests and the bench (never touches files)
Stdlib only, no network. Functional language only."""
import contextlib, glob, json, os, shutil, time

HOME = os.path.expanduser("~")
CACHE_S = 30.0
ORGAN_ADAPTERS = {"gwt": ("gwt", "gwt_live", "gwt3", "assoc_bcm", "gwt_ne", "gwt_rpe"), "eea": ("eea", "eea_replay", "eea_pc", "eea_prio", "eea_cls"), "epq": ("epq", "epq_allo"), "thalamus": ("thalamus", "thal_habit", "thal3", "thal_multi", "thal_dt", "thal_dishab"), "bio": ("bio", "thal_habit")}
BOUNDS = {
    "gwt": {"alpha_up": (0.05, 0.6), "alpha_down": (0.05, 0.6), "scale_target": (0.2, 3.0),
            "ema_slow": (0.5, 0.999), "ema_mix": (0.0, 1.0), "replay_every": (1, 500), "meta_beta": (0.0, 5.0), "surprise_decay": (0.0, 0.99), "ignite_beta": (1.0, 30.0), "ignite_theta": (0.0, 2.0),
            "bcm_eta": (0.001, 0.3), "bcm_rate": (0.001, 0.5), "ne_gain": (0.0, 3.0), "ne_explore": (0.0, 0.5), "rpe_lr": (0.05, 0.6), "rpe_v": (0.01, 0.5)},
    "eea": {"novel_gain": (0.0, 3.0), "pc_rate": (0.0, 1.0), "pc_floor": (0.0, 1.0), "prio_alpha": (0.1, 2.0), "prio_mix": (0.0, 1.0), "cls_rate": (0.001, 0.2), "cls_mix": (0.0, 1.0)},
    "epq": {"allo_rate": (0.0, 0.6), "allo_tau": (0.001, 0.2), "allo_max": (0.0, 1.0)},
    "thalamus": {"hab_a": (0.05, 0.8), "hab_tau": (5.0, 3600.0), "sigma": (0.01, 1.0), "k": (0.0, 3.0), "h": (1.0, 20.0), "target_rate": (0.001, 0.1), "window": (30, 1000), "dishab_restore": (0.05, 1.0)},
    "bio": {"hab_a": (0.05, 0.8), "hab_tau": (5.0, 3600.0)},
}
_state = {"t": None, "data": None, "path": None}
_override = {"v": None}


def state_dir():
    return os.environ.get("MGD_LOOP_HOME") or os.path.join(HOME, ".mgd", "loop")


def live_path():
    return os.path.join(state_dir(), "overlay_live.json")


def kill_path():
    return os.environ.get("MGD_OVERLAY_KILL") or os.path.join(HOME, ".machine-god", "loop", "OVERLAY_AUS")


def killed():
    return os.path.exists(kill_path())


def _load(clock):
    p = live_path()
    now = clock()
    if _state["data"] is not None and _state["path"] == p and _state["t"] is not None and 0 <= now - _state["t"] < CACHE_S:
        return _state["data"]
    try:
        with open(p) as f:
            d = json.load(f)
        if not isinstance(d, dict):
            d = {}
    except (OSError, ValueError):
        d = {}
    _state.update(t=now, data=d, path=p)
    return d


def reload():
    _state.update(t=None, data=None, path=None)


def _valid(organ, key, v):
    r = BOUNDS.get(organ, {}).get(key)
    return r is not None and isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and r[0] <= v <= r[1]


def get(organ, key, default=None, clock=time.time):
    """live value for (organ, key) or `default`; never raises"""
    try:
        if killed():
            return default
        src = _override["v"] if _override["v"] is not None else _load(clock)
        for ad in ORGAN_ADAPTERS.get(organ, (organ,)):
            ov = src.get(ad)
            if isinstance(ov, dict) and key in ov and _valid(organ, key, ov[key]):
                return ov[key]
    except Exception:
        pass
    return default


@contextlib.contextmanager
def override(d):
    """in-memory overlay {adapter: {key: value}} (tests, bench); restored on exit"""
    old = _override["v"]
    _override["v"] = d
    try:
        yield
    finally:
        _override["v"] = old


def disable():
    p = kill_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write("overlay off\n")
    return p


def enable():
    try:
        os.remove(kill_path())
        return True
    except OSError:
        return False


def rollback():
    """restore overlay_live.json from the newest backup (.vor-leer = empty overlay); -> (ok, text)"""
    p = live_path()
    baks = sorted(glob.glob(p + ".vor-*"))
    if not baks:
        return False, "no backup"
    last = [b for b in baks if not b.endswith(".vor-leer")] or baks
    shutil.copy2(last[-1], p)
    os.remove(last[-1])
    reload()
    return True, "rolled back from " + os.path.basename(last[-1])


if __name__ == "__main__":
    import sys
    a = sys.argv[1:]
    if a[:1] == ["off"]:
        print(disable())
    elif a[:1] == ["on"]:
        print(enable())
    elif a[:1] == ["rollback"]:
        print(rollback())
    else:
        print(json.dumps({"killed": killed(), "file": live_path(), "live": _load(time.time)}))
