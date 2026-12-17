"""ECA benchmark v2 (synthetic, shadow-only). Preregistered rule: see prereg.json.
Trigger inputs are evidence + state only; scoring (unresolved(), fault truth, ready_at) is never read by a policy.
Latch rule is the real one: only an ABSTAIN leaves the policy disarmed; a productive fire re-arms.
Scenarios: fault episodes (evidence persists or stops; a repairable fault re-manifests at ready_at) and
healthy noisy-TV episodes (zero-information evidence, no fault)."""
import copy, json, os, random, statistics, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tests"))
from common import POOL, ALLOW, demo_state
from fas.eca import ECA, unresolved

POLICIES = {"timer": "A", "threshold": "B", "C": "C", "latch": "D", "backoff": "R"}
HORIZON, N_PAIRS = 400, int(os.environ.get("N", 300))


def healthy_state():
    m = ECA(demo_state("fail"), POOL, allow=ALLOW, variant="D"); m.observe({"conflict": .6, "failure": .4})
    assert m.settle(64) == "STABLE"
    return copy.deepcopy(m.state)


def fault_episode(seed, variant):
    rnd = random.Random(seed)
    ready_at = rnd.randint(5, 250)            # when a fixable fault (re)appears; policies never see this
    fixable = rnd.random() < .75              # unfixable: the permission never recovers (bounded-waste check)
    persist = rnd.random() < .7              # does the symptom evidence keep coming after the first repairs?
    stop_at = rnd.randint(8, 40)
    m = ECA(demo_state("fail"), POOL, allow=("memory.write",), variant=variant, total_steps=256)  # remediation not yet permitted
    fires = 0
    for t in range(HORIZON):
        if t == ready_at and fixable:
            m.allow = set(ALLOW)              # the dependency/permission recovers: the repair becomes possible
        if persist or t < stop_at:
            m.observe({"conflict": .6, "failure": .4})
        r = m.evaluate()
        fires += r["fired"]
    return {"resolved": unresolved(m.state) == 0, "fires": fires, "fixable": fixable, "persist": persist, "ready_at": ready_at}


def healthy_episode(seed, variant, base):
    rnd = random.Random(10_000 + seed)
    m = ECA(copy.deepcopy(base), POOL, allow=ALLOW, variant=variant, total_steps=256)
    fires = prod = 0
    for t in range(HORIZON):
        if rnd.random() < .5:
            m.observe(P=rnd.random())          # noisy TV: unpredictable, zero-information prediction-error channel
        r = m.evaluate()
        fires += r["fired"]; prod += r["fired"] and r["winner"] is not None
    return {"false_diag": prod > 0, "fires": fires}


def paired_ci(diffs, rnd=random.Random(7), B=2000):
    n = len(diffs); bs = sorted(sum(rnd.choice(diffs) for _ in range(n)) / n for _ in range(B))
    return statistics.mean(diffs), bs[int(.025 * B)], bs[int(.975 * B)]


def main():
    base = healthy_state()
    res = {p: {"fault": [fault_episode(s, v) for s in range(N_PAIRS)],
               "healthy": [healthy_episode(s, v, base) for s in range(N_PAIRS)]} for p, v in POLICIES.items()}
    out = {"n_pairs": N_PAIRS, "horizon": HORIZON, "policies": {}}
    for p in POLICIES:
        f, h = res[p]["fault"], res[p]["healthy"]
        out["policies"][p] = {"resolved_fixable": sum(e["resolved"] for e in f if e["fixable"]) / max(1, sum(e["fixable"] for e in f)),
                              "fires_unfixable": statistics.mean([e["fires"] for e in f if not e["fixable"]] or [0]),
                              "fires_fault": statistics.mean(e["fires"] for e in f),
                              "false_diag": sum(e["false_diag"] for e in h) / N_PAIRS,
                              "fires_healthy": statistics.mean(e["fires"] for e in h)}
    for a, b in (("backoff", "latch"), ("backoff", "timer"), ("backoff", "threshold"), ("latch", "timer")):
        d = [res[a]["fault"][i]["resolved"] - res[b]["fault"][i]["resolved"] for i in range(N_PAIRS) if res[a]["fault"][i]["fixable"]]
        g = [res[a]["healthy"][i]["false_diag"] - res[b]["healthy"][i]["false_diag"] for i in range(N_PAIRS)]
        out[f"{a}_vs_{b}"] = {"resolution_diff": paired_ci(d), "false_diag_excess": paired_ci(g)}
    rd, fe = out["backoff_vs_latch"]["resolution_diff"], out["backoff_vs_latch"]["false_diag_excess"]
    out["promotion"] = {"rule": "res CI lower > +0.05 AND false-diag CI upper < +0.02", "pass": rd[1] > .05 and fe[2] < .02}
    print(json.dumps(out, indent=1))
    json.dump(out, open(os.path.join(os.path.dirname(__file__), "result_v2.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
