#!/usr/bin/env python3
"""mgd_vorstufen_arm: the switches of the two pre-stages (Okulus, Vorstufe) and of the evaluation path, in ONE place, with a rollback that sticks.
Andreas' order 2026-12-09: Machine God (the main layer) gets only the evaluated text; the switches must be set so that they work after the tests, fail open.
State (all under ~/.machine-god, files only, nothing hidden):
  okulus/VORSTUFE_GATE_AN      the thalamus may skip routine beats (otherwise it only measures)
  gwt-vorstufe/ON              the prompt hook asks /api/gwt/auswertung (LAGE + DENKEN + SIGNALE) instead of the plain /api/gwt/cycle
  okulus/AUS, gwt-vorstufe/AUS  hard off switches of Okulus / of the thinking pre-stage (they always win)
  vorstufen/scharf             marker: armed once (so a later `off` is not undone), content = what was set
  vorstufen/user_aus           marker: switched off on purpose; automatic arming never happens again until `on`
Arming also sets the GWT mode to `active` (the registry default is `shadow`, which computes everything and injects nothing). First arming happens by itself on the first prompt in the guest
when the thinking pre-stage has a model route (GET /api/gwt/vorstufe says llm: true); `python3 mgd_vorstufen_arm.py on|off|status` does it by hand. Stdlib only, never raises into the hook."""
import json, os, sys, time, urllib.request
from pathlib import Path

GUEST_MARK = "/opt/mgd/mgd-gui.py"


def paths(home):
    b = Path(home) / ".machine-god"
    return {"gate": b / "okulus" / "VORSTUFE_GATE_AN", "on": b / "gwt-vorstufe" / "ON", "okulus_aus": b / "okulus" / "AUS", "vorstufe_aus": b / "gwt-vorstufe" / "AUS",
            "scharf": b / "vorstufen" / "scharf", "user_aus": b / "vorstufen" / "user_aus"}


def in_guest():
    return os.path.exists(GUEST_MARK)


def _touch(p):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("")


def status(home):
    p = paths(home)
    return {k: p[k].exists() for k in p}


def arm(home, set_mode=None, why="on"):
    """create the switches (gate + ON), lift the user's `off` marker, remember that we armed; set_mode(name) is called with 'active' when given. -> status"""
    p = paths(home)
    for k in ("gate", "on"):
        _touch(p[k])
    p["user_aus"].unlink(missing_ok=True)
    p["scharf"].parent.mkdir(parents=True, exist_ok=True)
    p["scharf"].write_text(json.dumps({"ts": time.time(), "why": why, "set": ["gate", "on", "mode=active" if set_mode else "mode untouched"]}))
    if set_mode:
        set_mode("active")
    return status(home)


def disarm(home):
    """plain switch-off: the evaluation path and the gate go away, a marker keeps the automatic arming from coming back. The GWT mode stays as it is (shadow/active is the GWT's own switch)."""
    p = paths(home)
    for k in ("gate", "on"):
        p[k].unlink(missing_ok=True)
    _touch(p["user_aus"])
    return status(home)


def auto_arm(home, base_url, post, get=None, guest=None):
    """first prompt in the guest: arm once when the pre-stage can think. post(url, body) and get(url) are the hook's HTTP helpers. -> 'armed' | 'already' | 'user_aus' | 'not_ready' | 'not_guest'"""
    guest = in_guest() if guest is None else guest
    if not guest:
        return "not_guest"
    p = paths(home)
    if p["user_aus"].exists():
        return "user_aus"
    if p["scharf"].exists():
        return "already"
    try:
        v = (get or _get)(base_url + "/api/gwt/vorstufe")
        if not v.get("llm"):
            return "not_ready"                           # no omnipool route yet: nothing to arm, ask again with the next prompt
        arm(home, set_mode=lambda m: post(base_url + "/api/gwt/mode?set=" + m, {}), why="auto: first prompt, llm route present")
        return "armed"
    except Exception:                                   # noqa: BLE001
        return "not_ready"


def _get(url, timeout=1.5):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"X-MGD": "1"}), timeout=timeout) as r:
        return json.loads(r.read().decode())


def _post(url, body, timeout=3):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "X-MGD": "1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def hook_budget_s(home, default=10.0):
    """the timeout the harness gives the prompt hook (read from the guest settings.json, the sync writes it): the evaluation call must leave room for the fallback inside it"""
    try:
        cfg = json.loads((Path(home) / ".claude" / "settings.json").read_text())
        for g in (cfg.get("hooks") or {}).get("UserPromptSubmit") or []:
            for h in g.get("hooks") or []:
                if "mgd_gwt_hook.py" in str(h.get("command", "")) and h.get("timeout"):
                    return max(3.0, float(h["timeout"]))
    except Exception:                                   # noqa: BLE001
        pass
    return default


class Breaker:
    """after an evaluation call ran into its timeout, skip it for the next `skip` prompts (a hook that always waits its whole budget for nothing only slows the turn)"""

    def __init__(self, state_dir, skip=3):
        self.f, self.skip = Path(state_dir) / "auswertung_slow.json", skip

    def blocked(self):
        try:
            n = json.loads(self.f.read_text()).get("skip", 0)
        except Exception:                               # noqa: BLE001
            return False
        if n <= 0:
            return False
        self.f.write_text(json.dumps({"skip": n - 1}))
        return True

    def slow(self):
        try:
            self.f.parent.mkdir(parents=True, exist_ok=True)
            self.f.write_text(json.dumps({"skip": self.skip}))
        except OSError:
            pass

    def fast(self):
        try:
            self.f.unlink(missing_ok=True)
        except OSError:
            pass


def main(argv):
    home = os.environ.get("HOME", str(Path.home()))
    base = os.environ.get("MGD_GUI_URL", "http://127.0.0.1:8851")
    cmd = argv[0] if argv else "status"
    if cmd == "on":
        v = _get(base + "/api/gwt/vorstufe")
        if not v.get("llm"):
            print("not armed: the pre-stage has no model route (omnipool key missing in the guest)")
            return 1
        print(json.dumps(arm(home, set_mode=lambda m: _post(base + "/api/gwt/mode?set=" + m, {}), why="by hand")))
    elif cmd == "off":
        print(json.dumps(disarm(home)))
    else:
        print(json.dumps(status(home)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
