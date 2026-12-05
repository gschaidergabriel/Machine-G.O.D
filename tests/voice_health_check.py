#!/usr/bin/env python3
"""U9 acceptance: self-healing supervisor + provider fallback chain (injected clock and fakes, no network, no real processes).
Unit under test: guest/opt/mgd/voice/health.py (stdlib only). Contract:
  Supervisor(components, clock, flags, log)
    components = {name: {"start": fn() -> handle, "alive": fn(handle) -> bool, "critical": bool}}
    clock() -> float seconds; flags = {"voice_blocked": path, "heal_off": path}; log(dict)
    .tick() -> list of action dicts {"component","action": "start"|"restart"|"give_up"|"skip_blocked"|"skip_off","delay": float}
        first tick starts everything; a dead component is restarted with exponential backoff 1,2,4,8,... capped at 60 s (no restart before its time);
        5 restarts without a healthy minute in between -> "give_up" for that component until .reset(name); voice_blocked => no start/restart at all
        ("skip_blocked", the block flag always wins); heal_off => nothing at all ("skip_off")
    .heartbeat(name) marks it alive now; a component with beats and no beat for stale_s (default 30) counts as dead
    .state() -> {"mode": "live"|"push_to_talk"|"text_only", "components": {name: {"status": "up"|"down"|"given_up", "restarts": int}}}
        mode: all critical up -> live; a critical component given_up in {"stt","vad"} -> push_to_talk if only vad, text_only if stt or tts; never raises
  FallbackChain(providers, clock, base_cooldown=5, max_cooldown=300)   providers = [(name, fn)]
    .call(*a) -> (name, result); a failing provider is skipped for an exponentially growing cooldown; success resets it;
    all failing -> AllFailed (with the list of errors); the first working provider in order wins
  Marker: HEALTH-PASS (also prints VOICE-BLOCK-PASS when the block cases hold)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from voice_common import load, check, finish, tmpdir, FAILS  # noqa: E402

h = load("guest/opt/mgd/voice/health.py", "vhealth")
T = [1000.0]
d = tmpdir()
FL = {"voice_blocked": os.path.join(d, "voice_blocked"), "heal_off": os.path.join(d, "heal_off")}


class Comp:
    def __init__(self):
        self.alive_flag = True
        self.starts = 0

    def start(self):
        self.starts += 1
        self.alive_flag = True
        return self

    def alive(self, hnd):
        return self.alive_flag


def rig(names=("stt", "vad", "tts")):
    cs = {n: Comp() for n in names}
    logs = []
    sv = h.Supervisor({n: {"start": c.start, "alive": c.alive, "critical": True} for n, c in cs.items()}, lambda: T[0], dict(FL), logs.append)
    return sv, cs, logs


def acts(sv):
    return [(a["component"], a["action"]) for a in sv.tick()]


sv, cs, logs = rig()
check("first_tick_starts_all", sorted(acts(sv)) == [("stt", "start"), ("tts", "start"), ("vad", "start")] and all(c.starts == 1 for c in cs.values()))
check("healthy_tick_does_nothing", acts(sv) == [] and sv.state()["mode"] == "live")

# restart with exponential backoff
cs["tts"].alive_flag = False
check("dead_is_restarted", acts(sv) == [("tts", "restart")] and cs["tts"].starts == 2)
cs["tts"].alive_flag = False
check("no_restart_before_backoff", acts(sv) == [])
T[0] += 1.1
a1 = sv.tick()
check("second_restart_after_1s", [x["action"] for x in a1] == ["restart"] and cs["tts"].starts == 3, str(a1))
cs["tts"].alive_flag = False
T[0] += 1.5
check("backoff_doubled", acts(sv) == [])
T[0] += 1.0
a2 = sv.tick()
check("third_restart_after_2s", [x["action"] for x in a2] == ["restart"] and a2[0]["delay"] >= 2.0, str(a2))
check("log_records_actions", len(logs) >= 4 and all("component" in x and "action" in x for x in logs))

# giving up, mode fallback, reset
sv, cs, logs = rig()
sv.tick()
for _ in range(12):
    cs["stt"].alive_flag = False
    T[0] += 70
    sv.tick()
st = sv.state()
check("gives_up_after_5", st["components"]["stt"]["status"] == "given_up" and cs["stt"].starts <= 7, str(st) + str(cs["stt"].starts))
check("given_up_stt_means_text_only", st["mode"] == "text_only", st["mode"])
sv.reset("stt")
cs["stt"].alive_flag = True
T[0] += 70
sv.tick()
check("reset_recovers_live", sv.state()["mode"] == "live" and sv.state()["components"]["stt"]["status"] == "up")
sv, cs, logs = rig()
sv.tick()
for _ in range(12):
    cs["vad"].alive_flag = False
    T[0] += 70
    sv.tick()
check("given_up_vad_means_push_to_talk", sv.state()["mode"] == "push_to_talk", sv.state()["mode"])

# healthy minute resets the counter
sv, cs, logs = rig()
sv.tick()
for _ in range(4):
    cs["tts"].alive_flag = False
    T[0] += 70
    sv.tick()
T[0] += 120
sv.tick()
for _ in range(4):
    cs["tts"].alive_flag = False
    T[0] += 70
    sv.tick()
check("healthy_minute_resets_counter", sv.state()["components"]["tts"]["status"] != "given_up")

# heartbeat staleness
sv, cs, logs = rig(("tts",))
sv.tick()
sv.heartbeat("tts")
T[0] += 10
check("fresh_heartbeat_ok", acts(sv) == [])
T[0] += 60
check("stale_heartbeat_restarts", acts(sv) == [("tts", "restart")])

# switches (VOICE-BLOCK-PASS, supervisor half)
sv, cs, logs = rig()
open(FL["voice_blocked"], "w").close()
r = sv.tick()
check("blocked_starts_nothing", all(c.starts == 0 for c in cs.values()) and {x["action"] for x in r} <= {"skip_blocked"}, str(r))
os.remove(FL["voice_blocked"])
sv2, cs2, _ = rig()
sv2.tick()
open(FL["voice_blocked"], "w").close()
cs2["tts"].alive_flag = False
T[0] += 100
sv2.tick()
check("blocked_never_restarts", cs2["tts"].starts == 1)
os.remove(FL["voice_blocked"])
open(FL["heal_off"], "w").close()
sv3, cs3, _ = rig()
check("heal_off_does_nothing", {x["action"] for x in sv3.tick()} <= {"skip_off"} and all(c.starts == 0 for c in cs3.values()))
os.remove(FL["heal_off"])
if not FAILS:
    print("VOICE-BLOCK-PASS")

# fallback chain
calls = []


def good(n):
    def f(*a):
        calls.append(n)
        return n + ":ok"
    return f


def bad(n):
    def f(*a):
        calls.append(n)
        raise RuntimeError(n + " 429")
    return f


T[0] = 5000.0
ch = h.FallbackChain([("groq", bad("groq")), ("nvidia", good("nvidia")), ("glm", good("glm"))], lambda: T[0])
check("chain_first_working_wins", ch.call("x") == ("nvidia", "nvidia:ok") and calls == ["groq", "nvidia"], str(calls))
calls.clear()
ch.call("x")
check("failed_provider_skipped_during_cooldown", calls == ["nvidia"], str(calls))
T[0] += 6
calls.clear()
ch.call("x")
check("retried_after_cooldown", calls[0] == "groq", str(calls))
T[0] += 6
calls.clear()
ch.call("x")
check("cooldown_not_yet_over_second_time", calls == ["nvidia"], "cooldown must have grown: " + str(calls))
allbad = h.FallbackChain([("a", bad("a")), ("b", bad("b"))], lambda: T[0])
try:
    allbad.call("x")
    check("all_failing_raises", False)
except h.AllFailed as e:
    check("all_failing_raises", len(getattr(e, "errors", [])) == 2 or "429" in str(e), str(e))
flaky = {"n": 0}


def flaky_fn(*a):
    flaky["n"] += 1
    if flaky["n"] == 1:
        raise RuntimeError("429")
    return "ok"


ch2 = h.FallbackChain([("f", flaky_fn)], lambda: T[0])
try:
    ch2.call("x")
except h.AllFailed:
    pass
T[0] += 6
check("chain_recovers_after_cooldown", ch2.call("x") == ("f", "ok"))
check("chain_success_resets_cooldown", ch2.call("x") == ("f", "ok"))

finish("HEALTH-PASS", 25)
