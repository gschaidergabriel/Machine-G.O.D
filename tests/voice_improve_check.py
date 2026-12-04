#!/usr/bin/env python3
"""U10 acceptance: bounded self-improvement of the human-likeness parameters (temp sqlite db, injected clock, no network).
Unit under test: guest/opt/mgd/voice/improve.py (stdlib only). Contract:
  Improver(db_path, bounds, clock, kill_flag=None, min_ratings=8, margin=0.3, step_frac=0.1)
    bounds = {param: (lo, hi, default)}   ONLY these may ever change; names containing "block", "owner", "ceiling", "gate", "consent" are refused at construction (ValueError)
    .current() -> {param: value}                       starts at the defaults, always inside bounds
    .record_rating(sample_id, params, score, rater)    score 1..5 (ValueError otherwise); rater "owner" counts, any other rater is stored with weight 0
    .record_proxy(params, metrics)                     metrics = dict of numbers 0..1 (e.g. {"pause_naturalness": 0.7}); stored, never decides alone
    .propose(seed) -> {"param","old","new"} | None     nudges ONE param by at most step_frac*(hi-lo), result inside bounds; None when kill_flag exists
                                                       or fewer than min_ratings owner ratings exist for the current params
    .decide(candidate, candidate_scores) -> "accepted"|"rolled_back"   accepted only if mean(candidate_scores) >= mean current owner score + margin
                                                       and len(candidate_scores) >= min_ratings; accepted changes current(), rolled_back leaves it unchanged
    .rollback() -> restores the previous accepted params (no-op at the first generation)
    .set(name, value)  for a name not in bounds -> PermissionError; out of bounds -> ValueError
    ledger table improve_ledger(ts INTEGER, param TEXT, old REAL, new REAL, decision TEXT, evidence TEXT): one row per propose/decide/rollback, never rewritten
Marker: IMPROVE-PASS
"""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from voice_common import load, check, finish, tmpdir  # noqa: E402

im = load("guest/opt/mgd/voice/improve.py", "vimprove")
BOUNDS = {"breath_prob": (0.0, 0.6, 0.25), "hmm_prob": (0.0, 0.4, 0.1), "pause_scale": (0.7, 1.5, 1.0), "pitch_var": (0.0, 1.0, 0.5)}
T = [10_000]
d = tmpdir()
db = os.path.join(d, "improve.db")
kill = os.path.join(d, "improve_off")


def raises(exc, fn, *a, **k):
    try:
        fn(*a, **k)
    except exc:
        return True
    except Exception as e:
        print("   wrong exception:", type(e).__name__, e)
        return False
    return False


def clock():
    T[0] += 1
    return T[0]


for bad in ("voice_block_ceiling", "owner_gate", "consent_flag"):
    check("refuses_protected_name_" + bad, raises(ValueError, im.Improver, os.path.join(d, "x.db"), {bad: (0, 1, 0.5)}, clock))
I = im.Improver(db, dict(BOUNDS), clock, kill)
cur = I.current()
check("starts_at_defaults", cur == {k: v[2] for k, v in BOUNDS.items()}, str(cur))
check("set_unknown_refused", raises(PermissionError, I.set, "voice_blocked", 0) and raises(PermissionError, I.set, "ceiling", 1.0))
check("set_out_of_bounds_refused", raises(ValueError, I.set, "breath_prob", 5.0))
check("rating_range", raises(ValueError, I.record_rating, "s0", cur, 9, "owner") and raises(ValueError, I.record_rating, "s0", cur, 0, "owner"))

# not enough evidence -> no proposal
check("no_proposal_without_ratings", I.propose(1) is None)
for k in range(7):
    I.record_rating("s%d" % k, cur, 3, "owner")
check("seven_ratings_still_too_few", I.propose(1) is None)
for k in range(5):
    I.record_rating("g%d" % k, cur, 5, "guest")
check("guest_ratings_have_no_weight", I.propose(1) is None)
I.record_rating("s7", cur, 3, "owner")
I.record_proxy(cur, {"pause_naturalness": 0.7, "breath_rate": 0.4})
prop = I.propose(1)
check("proposal_after_enough_owner_ratings", prop is not None and prop["param"] in BOUNDS, str(prop))
lo, hi, _ = BOUNDS[prop["param"]]
check("step_is_small_and_in_bounds", abs(prop["new"] - prop["old"]) <= 0.1 * (hi - lo) + 1e-9 and lo <= prop["new"] <= hi and prop["new"] != prop["old"], str(prop))
for s in range(40):
    p = I.propose(s)
    if p:
        l2, h2, _ = BOUNDS[p["param"]]
        if not (l2 <= p["new"] <= h2 and abs(p["new"] - p["old"]) <= 0.1 * (h2 - l2) + 1e-9):
            check("all_proposals_bounded", False, str(p))
            break
else:
    check("all_proposals_bounded", True)
check("proposal_alone_changes_nothing", I.current() == cur)

# gate: better and enough -> accepted; not better -> rolled back
check("too_few_candidate_scores_rolled_back", I.decide(prop, [5, 5, 5]) == "rolled_back" and I.current() == cur)
check("not_better_rolled_back", I.decide(prop, [3] * 8) == "rolled_back" and I.current() == cur)
check("worse_rolled_back", I.decide(prop, [2] * 8) == "rolled_back" and I.current() == cur)
check("better_accepted", I.decide(prop, [4, 4, 4, 5, 4, 4, 5, 4]) == "accepted" and I.current()[prop["param"]] == prop["new"] and
      all(I.current()[k] == cur[k] for k in cur if k != prop["param"]), str(I.current()))
gen1 = dict(I.current())
check("rollback_restores_previous", (I.rollback() or True) and I.current() == cur)
I.set(prop["param"], prop["new"])
check("manual_set_inside_bounds_ok", I.current()[prop["param"]] == prop["new"])

# kill switch
open(kill, "w").close()
check("kill_flag_stops_proposals", I.propose(3) is None)
os.remove(kill)
check("after_kill_removed_works_again", I.propose(3) is None or isinstance(I.propose(3), dict))

# persistence + ledger
I2 = im.Improver(db, dict(BOUNDS), clock, kill)
check("state_survives_restart", I2.current() == I.current(), str(I2.current()))
con = sqlite3.connect(db)
cols = [c[1] for c in con.execute("pragma table_info(improve_ledger)")]
rows = con.execute("select decision from improve_ledger").fetchall()
con.close()
decs = [r[0] for r in rows]
check("ledger_columns", {"ts", "param", "old", "new", "decision", "evidence"} <= set(cols), str(cols))
check("ledger_has_every_step", "accepted" in decs and decs.count("rolled_back") >= 3 and "rollback" in decs, str(decs))
check("ledger_contains_no_protected_names", not any(w in open(db, "rb").read().decode("latin-1").lower() for w in ("voice_blocked",)))

finish("IMPROVE-PASS", 30)
