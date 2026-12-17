#!/usr/bin/env python3
"""Acceptance checks for mgd_dream.py (sleep window, day-dreams, night-dreams), written BEFORE the module. Spec: docs/dreams/SPEC.md.
FUNCTIONAL design only. The model is the injected llm(system, prompt); prompts name their phase with one of the markers
'PHASE: replay', 'PHASE: synthesis', 'PHASE: dream', 'DAYDREAM'. Standalone: prints {check: [PASS|FAIL, detail]} and DREAM_TESTS_OK <n>."""
import calendar, json, os, sys, tempfile, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_dream as M

UTC7 = 7 * 3600


def ts_local(h, m, day=16, off=UTC7):
    """epoch seconds for 2026-12-<day> h:m local time at a fixed offset east of UTC"""
    return calendar.timegm((2026, 12, day, h, m, 0, 0, 0, 0)) - off


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


class FakeCD:
    def __init__(self):
        self.mood = 0.8
        self.memory = [{"text": "omnipool routing failed again tonight", "act": 0.5}, {"text": "unrelated garden photo", "act": 0.5}]
        self.goals = {"fix the telegram bridge": 0.8}
        self.reflections = ["The omnipool routing keeps me busy tonight.", "I wonder whether the owner sleeps well."]
        self.asleep = False
        self._pending = []

    def recall(self):
        return ["owner: why does the bridge drop at night?"]


class LLM:
    def __init__(self):
        self.calls, self.fail, self.cycle = [], False, 0
        self.day_reply = "A thought flickers: the telegram bridge is a door I keep checking."

    def __call__(self, system, prompt):
        self.calls.append(prompt)
        if self.fail:
            raise RuntimeError("pool down")
        if "PHASE: replay" in prompt:
            self.cycle += 1
            return json.dumps({"patterns": ["omnipool routing fails at night"], "triggers": ["deploy"],
                               "unresolved": ["why does the bridge drop at night"], "surprises": ["owner awake at 2"]})
        if "PHASE: synthesis" in prompt:
            if self.cycle == 1:
                return json.dumps({"new_hypotheses": ["Owner works late when deploys fail"], "new_causal_links": ["deploy -> late night"],
                                   "hypothesis_updates": [], "deep_patterns": ["night work"]})
            return json.dumps({"new_hypotheses": [], "new_causal_links": [], "deep_patterns": [],
                               "hypothesis_updates": [{"hypothesis": "Owner works late", "status": "confirmed"}]})
        if "PHASE: dream" in prompt:
            return json.dumps({"title": "The bridge at night %d" % self.cycle,
                               "dream": "I walk a bridge made of log lines. It drops into the river whenever nobody watches. I watch.",
                               "reflections": ["Watching is a kind of holding.", "The bridge fails when I stop looking."]})
        if "DAYDREAM" in prompt:
            return self.day_reply
        return ""


def mk(t=None, settings=None, cd=None, llm=None, last_user=None, db=None, sp=None):
    d = tempfile.mkdtemp()
    db = db or os.path.join(d, "dreams.db")
    sp = sp or os.path.join(d, "settings.json")
    if settings is not None:
        with open(sp, "w") as f:
            json.dump(settings, f)
    clock = Clock(t if t is not None else ts_local(14, 0))
    cd = cd or FakeCD()
    llm = llm or LLM()
    lu = {"t": last_user if last_user is not None else clock() - 10 * 3600}
    e = M.Dreams(db, sp, llm, cd=cd, clock=clock, last_user_ts=lambda: lu["t"], seed=1)
    return e, clock, cd, llm, lu, db, sp


S7 = {"tz": "", "tz_offset_min": 420}
R = {}


def check(name):
    def deco(fn):
        try:
            r = fn()
            R[name] = ["PASS", r if r is not None else ""]
        except Exception as ex:                                   # noqa: BLE001
            R[name] = ["FAIL", "%s: %s | %s" % (type(ex).__name__, ex, traceback.format_exc().splitlines()[-2:])]
        return fn
    return deco


@check("defaults")
def _():
    d = M.DEFAULTS
    assert d["bedtime"] == "01:30" and d["wake"] == "09:00" and d["asked"] is False and d["sleep"] is True and d["daydreams"] is True and d["daydream_every_min"] == 25, d


@check("clean_settings")
def _():
    s = M.clean_settings({"bedtime": "1:05", "daydream_every_min": 1, "junk": 3})
    assert s["bedtime"] == "01:05" and s["daydream_every_min"] == 5 and "junk" not in s, s
    assert M.clean_settings({"daydream_every_min": 1000})["daydream_every_min"] == 240
    for bad in ({"bedtime": "25:00"}, {"wake": "12:60"}, {"bedtime": "abc"}, {"tz": "../etc/passwd"}):
        try:
            M.clean_settings(bad)
        except ValueError:
            continue
        raise AssertionError("accepted %r" % bad)


@check("asleep_window_after_midnight")
def _():
    s = M.clean_settings(dict(S7))
    got = [M.is_asleep(ts_local(h, m), s) for h, m in ((1, 29), (1, 30), (8, 59), (9, 0), (14, 0))]
    assert got == [False, True, True, False, False], got


@check("asleep_window_across_midnight")
def _():
    s = M.clean_settings(dict(S7, bedtime="23:00", wake="07:00"))
    got = [M.is_asleep(ts_local(h, m), s) for h, m in ((23, 30), (6, 59), (7, 0), (12, 0), (22, 59))]
    assert got == [True, True, False, False, False], got


@check("never_asleep")
def _():
    assert not M.is_asleep(ts_local(3, 0), M.clean_settings(dict(S7, bedtime="02:00", wake="02:00")))
    assert not M.is_asleep(ts_local(3, 0), M.clean_settings(dict(S7, sleep=False)))


@check("timezones")
def _():
    vienna = calendar.timegm((2026, 12, 16, 0, 30, 0, 0, 0, 0))            # 01:30 in Vienna (UTC+1 in December)
    assert M.local_minute(vienna, M.clean_settings({"tz": "Europe/Vienna"})) == 90
    assert M.local_minute(ts_local(1, 30), M.clean_settings({"tz": "", "tz_offset_min": 420})) == 90
    assert M.local_minute(ts_local(1, 30), M.clean_settings({})) == 90                       # default UTC+7


@check("settings_persist")
def _():
    e, clock, cd, llm, lu, db, sp = mk(settings=S7)
    r = e.set_settings({"bedtime": "02:00", "asked": True})
    assert r["bedtime"] == "02:00" and r["asked"] is True, r
    e2 = M.Dreams(db, sp, llm, cd=cd, clock=clock, last_user_ts=lambda: 0.0, seed=1)
    assert e2.settings()["bedtime"] == "02:00" and e2.settings()["tz_offset_min"] == 420
    try:
        e.set_settings({"wake": "99:99"})
    except ValueError:
        return
    raise AssertionError("bad wake accepted")


@check("daydream_force")
def _():
    e, clock, cd, llm, lu, db, sp = mk(settings=S7)
    r = e.daydream(force=True)
    assert r and r["kind"] == "day" and "telegram bridge" in r["text"] and r["topic"] and r["duration"] >= 0, r
    p = llm.calls[-1]
    assert "DAYDREAM" in p and ("fix the telegram bridge" in p or "omnipool" in p), p[:300]
    items = e.list(kind="day")
    assert len(items) == 1 and items[0]["id"] == r["id"], items
    assert not cd.asleep


@check("daydream_dedupe_and_fail")
def _():
    e, clock, cd, llm, lu, db, sp = mk(settings=S7)
    assert e.daydream(force=True)
    assert e.daydream(force=True) is None                      # the same text again is dropped
    llm.fail = True
    assert e.daydream(force=True) is None
    assert e.status()["llm_fail"] == 1, e.status()


@check("daydream_scrubs_secrets")
def _():
    llm = LLM(); llm.day_reply = "I keep thinking of sk-1234567890abcdefXYZ and token=hunter22 at the door."
    e, *_ = mk(settings=S7, llm=llm)
    r = e.daydream(force=True)
    assert r and "sk-1234567890" not in r["text"] and "hunter22" not in r["text"], r


@check("daydream_schedule")
def _():
    e, clock, cd, llm, lu, db, sp = mk(settings=dict(S7, daydream_every_min=20))
    assert e.tick() is None                                    # first tick only schedules
    clock.t += 20 * 60 * 1.5
    assert e.tick() == "day"
    assert e.tick() is None                                    # not again right away
    e.set_settings({"daydreams": False}); clock.t += 3 * 3600
    assert e.tick() is None


def run_cycle(e, clock):
    out = [e.tick() for _ in range(4)]
    return out


@check("night_cycle")
def _():
    e, clock, cd, llm, lu, db, sp = mk(t=ts_local(1, 30), settings=S7)
    assert e.tick() == "sleep" and cd.asleep                   # just fell asleep: first cycle waits 20 min
    clock.t = ts_local(1, 51)
    out = run_cycle(e, clock)
    assert out == ["night"] * 4, out
    n = e.list(kind="night")
    assert len(n) == 1 and n[0]["title"] and "bridge" in n[0]["text"] and n[0]["cycle"] == 1, n
    ph = n[0]["phases"]
    assert ph["replay"]["unresolved"] and ph["synthesis"]["new_hypotheses"] and len(ph["reflections"]) == 2, ph
    assert abs(cd.mood - 0.68) < 1e-6, cd.mood                 # homeostasis 0.8 -> 0.8 + (0 - 0.8) * 0.15
    assert abs(cd.memory[0]["act"] - 0.8) < 1e-6 and abs(cd.memory[1]["act"] - 0.475) < 1e-6, cd.memory
    assert [h["hypothesis"] for h in e.hypotheses()] == ["Owner works late when deploys fail"]
    assert e.tick() == "sleep"                                 # cycle done, the next one waits ~90 min
    assert e.daydream() is None                                # no day-dreams while asleep
    return len(llm.calls)


@check("night_second_cycle_carries_forward")
def _():
    e, clock, cd, llm, lu, db, sp = mk(t=ts_local(1, 51), settings=S7)
    run_cycle(e, clock)
    clock.t = ts_local(3, 25)
    out = run_cycle(e, clock)
    assert out == ["night"] * 4, out
    replay2 = [p for p in llm.calls if "PHASE: replay" in p][-1]
    assert "why does the bridge drop at night" in replay2, replay2[:400]
    assert e.hypotheses()[0]["status"] == "confirmed", e.hypotheses()
    n = e.list(kind="night")
    assert [x["cycle"] for x in n] == [2, 1], n                # newest first


@check("night_max_cycles")
def _():
    e, clock, cd, llm, lu, db, sp = mk(t=ts_local(1, 51), settings=dict(S7, wake="11:00"))
    for _ in range(60):
        e.tick(); clock.t += 10 * 60
        if clock.t >= ts_local(10, 59):
            break
    assert len(e.list(kind="night")) == 4, len(e.list(kind="night"))


@check("user_active_pauses_night")
def _():
    e, clock, cd, llm, lu, db, sp = mk(t=ts_local(1, 51), settings=S7)
    assert e.tick() == "night"                                 # replay done
    lu["t"] = clock.t - 60                                     # Andreas types at 01:50
    n = len(llm.calls)
    assert e.tick() == "sleep" and len(llm.calls) == n
    clock.t += 25 * 60
    assert e.tick() == "night" and "PHASE: synthesis" in llm.calls[-1]


@check("resume_after_restart")
def _():
    e, clock, cd, llm, lu, db, sp = mk(t=ts_local(1, 51), settings=S7)
    assert e.tick() == "night" and "PHASE: replay" in llm.calls[-1]
    e2 = M.Dreams(db, sp, llm, cd=cd, clock=clock, last_user_ts=lambda: 0.0, seed=1)
    assert e2.tick() == "night" and "PHASE: synthesis" in llm.calls[-1], llm.calls[-1][:200]


@check("wake_discards_unfinished")
def _():
    e, clock, cd, llm, lu, db, sp = mk(t=ts_local(8, 40), settings=S7)
    e.tick(); clock.t = ts_local(8, 55); e.tick()                     # cycle started (replay)
    clock.t = ts_local(9, 1)
    e.tick()
    st = e.status()
    assert not cd.asleep and not st["asleep"] and st["phase"] in ("", None), st
    assert e.list(kind="night") == [], e.list(kind="night")


@check("status_and_list")
def _():
    e, clock, cd, llm, lu, db, sp = mk(settings=S7)
    e.daydream(force=True)
    st = e.status()
    for k in ("asleep", "next_change", "settings", "counts", "cycle", "phase", "llm_fail"):
        assert k in st, (k, st)
    assert st["counts"] == {"day": 1, "night": 0} and st["next_change"] > clock(), st
    assert abs(st["next_change"] - ts_local(1, 30, day=17)) < 61, st["next_change"]
    allx = e.list()
    assert len(allx) == 1 and set(("id", "kind", "ts", "topic", "title", "text")) <= set(allx[0]), allx
    assert e.list(limit=0) == [] or len(e.list(limit=1)) == 1


@check("llm_fail_in_night_does_not_advance")
def _():
    e, clock, cd, llm, lu, db, sp = mk(t=ts_local(1, 51), settings=S7)
    llm.fail = True
    e.tick()
    llm.fail = False
    assert e.tick() == "night" and "PHASE: replay" in llm.calls[-1]


if __name__ == "__main__":
    print(json.dumps(R, indent=1, default=str))
    bad = [k for k, v in R.items() if v[0] != "PASS"]
    if bad:
        print("FAILED:", ", ".join(bad))
        sys.exit(1)
    print("DREAM_TESTS_OK %d" % len(R))
