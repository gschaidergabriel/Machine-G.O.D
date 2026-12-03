"""A/B/C/D comparison of activation architectures on identical seeded episodes (toy benchmark)."""
import argparse, pathlib, random, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tests"))
from common import POOL, ALLOW, demo_state
from fas.eca import ECA, unresolved

CONCEPTS3 = ["conflict", "memory", "hypothesis", "failure", "novelty", "uncertain", "recovery"]


def episode(seed):
    g = random.Random(seed)
    s = demo_state(g.choice(["fail", "fail", "pass", "unknown"]))
    if s["test"]["status"] == "fail":  # random partial progress
        if g.random() < .3: s["revision"] = s["verified"][-1]
        if g.random() < .3: s["failures"].append({"id": s["test"]["id"], "revision": s["test"]["revision"]})
        if g.random() < .3: s["memory"]["failure"] = s["test"]["id"]
    ev = {c: round(.1 + .4 * g.random(), 2) for c in g.sample(CONCEPTS3, 3)}
    return s, ev, round(g.random() * .5, 2)


def run_variant(v, n, seed):
    tot = dict(endo=0, q=0., gain=0, steps=0, stable=0, prod=0, red=0)
    for k in range(n):
        s, ev, P = episode(seed * 100003 + k)
        m = ECA(s, POOL, allow=ALLOW, variant=v)
        u0 = unresolved(s)
        m.observe(ev, P=P)
        verdict = None
        for i in range(65):
            before = unresolved(m.state)
            r = m.evaluate()
            if r["fired"]:
                if unresolved(m.state) < before: tot["prod"] += 1; tot["gain"] += before - unresolved(m.state)
                else: tot["red"] += 1
                if r["cause"] != "reactive": tot["endo"] += 1
            if i and r["verdict"] != "RUNNING": verdict = r["verdict"]; break
        tot["stable"] += verdict == "STABLE"
        tot["q"] += 1 - unresolved(m.state) / u0 if u0 else 1.
        tot["steps"] += m.cfg["total_steps"] - m.steps_left
    f = lambda x: "%.4f" % (x / n)
    return "%s endogenous=%s quality=%s gain_per_step=%.4f stable=%s productive=%s redundant=%s" % (
        v, f(tot["endo"]), f(tot["q"]), tot["gain"] / tot["steps"] if tot["steps"] else 0., f(tot["stable"]),
        f(tot["prod"]), f(tot["red"]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--episodes", type=int, default=200); ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    for v in "ABCD": print(run_variant(v, a.episodes, a.seed))
    print("NOTE: R and the benchmark share unresolved(); toy benchmark, parameters untuned")
