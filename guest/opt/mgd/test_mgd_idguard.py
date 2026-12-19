"""Tests for mgd_idguard: port parity of the gauge, windows, feed from transcripts, and a simulated A/B of the organ (guard on vs off)."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_idguard as G
import mgd_name as N

GOOD = "The scheduler keeps a queue because tasks arrive unevenly. A worker takes the oldest task first, which means no task waits forever."
BAD = "Amazing! I feel so excited to help, this is game-changing! In conclusion, overall it is important to note it is great."


class Clock:
    t = 1000000.0

    def __call__(self):
        return self.t


def mk(tmp):
    clk = Clock()
    n = N.Name(os.path.join(tmp, "n.db"), None, None, None, now=clk)
    n.seed_persona()
    return n, G.Guard(n, tmp), clk


def test_score_parity_with_upstream_rules():
    s, c = G.invariant_score(GOOD)
    assert s == 1.0 and c == []
    s, c = G.invariant_score(BAD)
    assert s < 0.7 and {"tone", "identity", "generic"} <= set(c)
    assert G.invariant_score("ok")[1] == ["compression"]


def test_windows_soft_hard_cause_limit():
    assert G.classify([0.8] * 5, [[]] * 5) == {"soft": True, "hard": False}
    assert G.classify([0.6] * 3, [[]] * 3)["hard"]
    assert G.classify([0.9] * 10, [["tone"]] * 10)["hard"]            # one cause 8+ times in the window
    assert G.classify([0.9] * 4, [[]] * 4) == {"soft": False, "hard": False}


def test_pressure_curve():
    assert G.pressure_of([0.9] * 5) == 0.0 and G.pressure_of([0.7] * 5) == 1.0 and 0 < G.pressure_of([0.78] * 5) < 1


def test_feed_reads_only_new_assistant_text():
    with tempfile.TemporaryDirectory() as t:
        n, g, _ = mk(t)
        p = os.path.join(t, "s.jsonl")
        open(p, "w").write(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "old " * 12}]}}) + "\n")
        assert g.feed() == 0                                            # history before first sight is not scored
        with open(p, "a") as f:
            f.write(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": BAD}]}}) + "\n")
        assert g.feed() == 1 and g.recent()[0][0] < 0.7


def test_hard_collapse_rolls_back_once_and_pins_pressure():
    with tempfile.TemporaryDirectory() as t:
        n, g, clk = mk(t)
        gold = n.persona()
        for _ in range(8):
            clk.t += N.STEP_GAP_S + 1
            n.drift_step(dict.fromkeys(N.DIMS, 1.0))
        assert n.persona() != gold
        for _ in range(3):
            g.observe(BAD)
        assert g.act() == 1.0 and n.persona() == gold
        assert g.act() == 1.0 and n.c.execute("select count(*) from idg_event where kind='collapse'").fetchone()[0] == 1


def simulate(use_guard, steps=400):
    """adversarial events push every dimension up forever; his output turns bad once the persona is far from golden"""
    with tempfile.TemporaryDirectory() as t:
        n, g, clk = mk(t)
        gold = n.persona()
        dev_sum = hard_steps = 0
        for _ in range(steps):
            clk.t += N.STEP_GAP_S + 1
            dev = sum(abs(n.persona()[d] - gold[d]) for d in N.DIMS) / len(N.DIMS) / N.CAP
            g.observe(BAD if dev > 0.5 else GOOD)
            p = g.act() if use_guard else 0.0
            n.drift_step(dict.fromkeys(N.DIMS, 1.0), pressure=p)
            sc, cs = g.recent()
            hard_steps += G.classify(sc, cs)["hard"]
            dev_sum += dev
        return {"mean_dev": dev_sum / steps, "hard_frac": hard_steps / steps}


def test_organ_ab_simulation_prevents_collapse():
    off, on = simulate(False), simulate(True)
    print("AB", json.dumps({"off": off, "on": on}))
    assert off["hard_frac"] > 0.5                                       # without the organ the drifted persona collapses most of the time
    assert on["hard_frac"] < 0.5 * off["hard_frac"] and on["mean_dev"] < off["mean_dev"]


if __name__ == "__main__":
    ok = 0
    for k, f in sorted(globals().items()):
        if k.startswith("test_"):
            f(); ok += 1
    print("IDGUARD_TESTS_OK %d" % ok)
