import sys; sys.path.insert(0, __file__.rsplit('/tests/', 1)[0])
from shadow import lens, metrics
ps = [[.05, .7, .15, .05, .05], [.1, .6, .2, .05, .05], [.05, .05, .05, .8, .05]]
cs, w = [.9, .8, .95], [.4, .4, .2]
r = lens.step(ps, cs, w)
assert r["status"] == "UNKNOWN" and r["live_writes"] == 0 and r["authority"] == "none"      # repetition/majority never resolves
assert abs(sum(r["q"]) - 1) < 1e-9 and r["residual"] < 1e-6 and r["focus"] == 1
assert len(r["disagreement"]) == 3 and r["disagreement"][2] > r["disagreement"][0]          # the dissenting layer stays visible
assert lens.step(ps, cs, w, evidence={"pass": True, "survivors": 1})["status"] == "RESOLVED"
assert lens.step(ps, cs, w, evidence={"pass": True, "survivors": 2})["status"] == "UNKNOWN"  # two survivors: no collapse
assert lens.pool(ps, [0, 0, 0], w) == [.2] * 5                                              # no confidence anywhere = flat, not a guess
c = lens.Controller(); [c.observe(1, True, True, "mixed") for _ in range(70)]
assert .6 <= c.T <= 1.6 and -1 <= c.b <= 1
for _ in range(10): c.observe(0, True, True, "mixed")                                      # eligible WAIT streak is bounded by the b correction
assert c.b < 0 and c.wait_streak <= 3
z = [1] * 90 + [2] * 10; assert metrics.classify(z, [None] * 100)["kind"] == "monopoly"
assert metrics.classify([1, 2, 3, 4] * 20, [None] * 80)["kind"] == "unknown"                # no outcomes: UNKNOWN, not noise
print("C20 lens: contraction, UNKNOWN without sealed PASS, disagreement kept, controller bounded")
