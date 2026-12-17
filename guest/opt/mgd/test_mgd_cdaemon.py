#!/usr/bin/env python3
"""Acceptance checks for mgd_cdaemon.py: the functional consciousness daemon (workspace, attention, affect, experience vector, goals, memory consolidation,
idle reflection) ported into Machine God from the FranKenstein daemon spec (inputs of the enter-the-void lab). Written BEFORE the module.
FUNCTIONAL design only: nothing here claims experience. Models only through the injected `llm` (omnipool). Standalone: prints {check: [PASS|FAIL, detail]} JSON."""
import json, math, os, sys, tempfile, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_cdaemon as D


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


def mk(llm=None, sense=None, **kw):
    posts, calls, clock = [], [], Clock()

    def post(system, kind, key, text, severity=0.0, value=None):
        posts.append(dict(system=system, kind=kind, key=key, text=text, severity=severity, value=value)); return {"posted": True}

    def default_llm(system, prompt):
        calls.append(prompt); return kw.get("reply", "The load is steady and the goals are few, so I keep attention on the body channel.")
    d = D.CDaemon(post, llm or default_llm, sense or (lambda: {"cpu": 0.3, "mem": 0.4, "load": 0.2, "latency": 0.1}), os.path.join(tempfile.mkdtemp(), "cdaemon.db"), clock=clock)
    return d, posts, calls, clock


def test_mood_homeostasis_moves_toward_baseline():
    m = 0.9
    for _ in range(200):
        m = D.mood_step(m, 0.1)
    assert abs(m - 0.1) < 0.01 and D.mood_step(0.5, 0.0) == 0.97 * 0.5


def test_epq_update_is_clipped_and_learning_rate_decays_to_its_floor():
    p = D.epq_update([0.9, -0.9, 0, 0, 0], [([1, 1, 0, 0, 0], 1.0)], 0.5)
    assert p[0] == 1.0 and p[1] == -0.4 and len(p) == 5
    L = 1.0
    for _ in range(2000):
        L = D.lr_next(L)
    assert L == 0.02 and abs(D.lr_next(1.0) - 0.995) < 1e-9


def test_novelty_is_one_minus_max_cosine():
    assert D.novelty([1, 0], [[1, 0]]) == 0.0
    assert abs(D.novelty([1, 0], [[0, 1]]) - 1.0) < 1e-9
    assert D.novelty([1, 0], []) == 1.0


def test_goal_activation_decays_and_is_dropped_below_threshold():
    g = {"keep": 1.0, "fade": 0.11}
    g = D.goals_decay(g)
    assert abs(g["keep"] - 0.85) < 1e-9 and "fade" not in g


def test_memory_consolidation_decays_activation_and_keeps_the_strongest():
    mem = [{"text": "a", "act": 1.0}, {"text": "b", "act": 0.5}, {"text": "c", "act": 0.01}]
    out = D.consolidate(mem, keep=2)
    assert [x["text"] for x in out] == ["a", "b"] and abs(out[0]["act"] - 0.9) < 1e-9


def test_attention_weights_are_seven_channels_in_unit_range_and_entropy_is_normalised():
    w = D.channel_weights({"cpu": 0.9, "mem": 0.5, "load": 0.8, "latency": 0.2}, mood=-0.4, goals={"x": 0.7}, memory_n=3)
    assert len(w) == 7 and all(0 <= v <= 1 for v in w.values()) and set(w) == set(D.CHANNELS)
    h = D.focus_entropy(w)
    assert 0 <= h <= 1 and D.focus_entropy({c: 1.0 for c in D.CHANNELS}) > 0.99 and D.focus_entropy({"body": 1.0, **{c: 0.0 for c in D.CHANNELS if c != "body"}}) == 0.0


def test_experience_vector_has_64_dims_in_the_documented_layout():
    d, *_ = mk()
    d.tick_all()
    v = d.experience_vector()
    assert len(v) == 64 and all(isinstance(x, float) for x in v) and v == d.experience_vector()
    assert v[0] == 0.3 and v[1] == 0.4                     # 0-7 hardware (cpu, mem first)
    assert all(abs(x) <= 1.0001 for x in v[8:13])         # 8-12 mood / E-PQ in [-1,1]


def test_scheduler_fires_each_loop_at_its_own_period():
    d, posts, calls, clock = mk()
    fired = set(d.tick())
    assert {"sensor", "attention", "workspace"} <= fired
    clock.t += 5
    f2 = set(d.tick())
    assert "sensor" in f2 and "attention" not in f2 and "consolidation" not in f2
    clock.t += D.PERIODS["attention"]
    assert "attention" in set(d.tick())
    clock.t += D.PERIODS["consolidation"]
    assert "consolidation" in set(d.tick())


def test_frames_form_a_hash_chain_and_tampering_is_detected():
    d, *_ = mk()
    d.tick_all(); d.tick_all()
    ok, n = d.verify_chain()
    assert ok and n >= 2
    d.db_exec("UPDATE frames SET state_hash='x' WHERE frame_id=(SELECT MIN(frame_id) FROM frames)")
    assert d.verify_chain()[0] is False


def test_validator_rejects_a_frame_over_budget_and_nothing_is_persisted():
    d, *_ = mk()
    n0 = d.frame_count()
    bad = {"parent_id": None, "input_event_ids": [], "selected_proposal_ids": [], "state_version": 1, "state_hash": "h", "budget": {"tokens": 10 ** 9}, "policy_version": "p1"}
    assert D.validate(bad, max_tokens=4000) is False and d.commit_frame(bad, []) is False and d.frame_count() == n0


def test_idle_reflection_posts_to_the_gwt_through_the_omnipool_llm_only():
    d, posts, calls, clock = mk()
    d.tick_all()
    r = [p for p in posts if p["kind"] == "cdaemon.reflection"]
    assert len(calls) >= 1 and r and r[0]["system"] == "cdaemon" and "steady" in r[0]["text"]
    assert "experience" not in calls[0].lower() or "functional" in calls[0].lower()   # prompt states the functional frame


def test_a_thought_is_a_first_person_sentence_with_a_category_and_lands_in_the_stream_events():
    d, posts, calls, clock = mk(reply="I keep returning to what the owner asked me an hour ago, and I want to know why it still tugs at me.")
    d.tick_all()
    ev = [json.loads(p) for (p,) in d.c.execute("SELECT payload FROM events WHERE kind='reflection'")]
    assert ev and ev[0]["text"].startswith("I keep returning") and ev[0]["category"] in D.THOUGHT_CATEGORIES
    assert "first person" in calls[0] and "functional" in calls[0].lower() and ev[0]["category"] in calls[0]
    assert D.PERIODS["idle"] == 180                       # one thought per three minutes, like the original daemon
    cats = set()
    for i in range(len(D.THOUGHT_CATEGORIES)):
        clock.t += D.PERIODS["idle"]; d.reflections.clear()
        d.tick_all()
    cats = {json.loads(p)["category"] for (p,) in d.c.execute("SELECT payload FROM events WHERE kind='reflection'")}
    assert len(cats) >= 3                                 # the direction rotates, it is not the same question every time


def test_the_thought_is_grounded_in_recent_conversation_and_never_in_channel_jargon():
    d, posts, calls, clock = mk(reply="I think about the owner's question on scrolling. It still nags me that the chat would not move. I hope the fix",)
    d.recall = lambda: ["owner: the chat is not scrollable and it annoys me", "assistant: I will fix the wheel handling token=sk-abcdefghijklmnop"]
    d.tick_all()
    assert "not scrollable" in calls[0] and "sk-abc" not in calls[0]            # real material goes in, secrets stay out
    low = calls[0].lower()
    assert "channel" not in low and "buffer" not in low
    t = [p["text"] for p in posts if p["kind"] == "cdaemon.reflection"][0]
    assert t.endswith(".") and "I hope the fix" not in t                        # a thought cut off mid-sentence is trimmed to its last whole sentence
    d2, p2, c2, _ = mk(); d2.recall = lambda: 1 / 0
    d2.tick_all()
    assert c2 and "No recent conversation" in c2[0]                             # a failing source never stops the thinking


def test_memories_go_into_the_prompt_and_every_thought_is_kept_in_the_reflections_table():
    d, posts, calls, clock = mk(reply="I remember that I was built to measure before I believe, and that is why I keep asking the owner for proof.")
    d.memories = lambda: ["Measure before believing: done means evidence", "I am a workspace with a shared memory token=sk-abcdefghijklmnop"]
    d.tick_all()
    assert "Measure before believing" in calls[0] and "sk-abc" not in calls[0]
    rows = d.c.execute("SELECT trigger, content, timestamp FROM reflections").fetchall()
    assert len(rows) == 1 and rows[0][1].startswith("I remember") and rows[0][0] in D.THOUGHT_CATEGORIES and rows[0][2] > 0
    d2, p2, c2, _ = mk(); d2.memories = lambda: 1 / 0
    d2.tick_all()
    assert c2 and "Nothing yet" in c2[0]                                         # a failing memory source never stops the thinking


def test_what_okulus_sees_and_hears_goes_into_the_prompt_and_a_blind_okulus_adds_nothing():
    d, posts, calls, clock = mk()
    d.sicht = lambda: "Okulus 00:41, Relevanz 0.8: Person am Schreibtisch hebt die Hand, token=sk-abcdefghijklmnop"
    d.tick_all()
    assert "[What I see and hear" in calls[0] and "hebt die Hand" in calls[0] and "sk-abc" not in calls[0]
    d2, p2, c2, _ = mk(); d2.sicht = lambda: ""
    d2.tick_all()
    assert "Nothing seen or heard" in c2[0]                                       # no camera, no microphone: say so instead of inventing
    d3, p3, c3, _ = mk(); d3.sicht = lambda: 1 / 0
    d3.tick_all()
    assert c3 and "Nothing seen or heard" in c3[0]                                # a failing Okulus never stops the thinking


def test_plain_function_words_do_not_count_as_circling_and_a_break_is_followed_by_a_pause():
    d, posts, calls, clock = mk()
    d.reflections = ["I think the room is quiet and the work goes on for the owner.",
                     "I wonder if the plan is good and the tests will pass for the day.",
                     "I see that the hooks are fine and the memory has a place for it."]
    assert d._ruminating() is False                                               # same filler words, different subjects: no pattern break
    circle = ["I keep thinking about the harness and the owner and the harness again today.",
              "The harness and the owner keep coming back to me, the owner and the harness.",
              "Again the owner, again the harness: I circle the same harness and owner."]
    d2, p2, c2, _ = mk()
    d2.reflections = list(circle)
    d2.tick_all()
    assert "pattern_break" in c2[0] and d2.since_break == 0                       # the break was taken and counts as a fresh start
    d2.reflections = list(circle)                                                 # still circling right after it
    assert d2._ruminating() is True and d2._break_due() is False                  # but the break is not repeated at once
    d2.since_break = 3
    assert d2._break_due() is True
    d3, *_ = mk(); d3.stagnant = 2
    assert d3._ruminating() is True                                               # two dropped thoughts in a row still count as stagnation


def test_circling_the_same_ideas_triggers_a_pattern_break_that_avoids_the_recent_topics():
    d, posts, calls, clock = mk()
    d.reflections = ["I keep thinking about the harness and the owner and the harness again today.",
                     "The harness and the owner keep coming back to me, the owner and the harness.",
                     "Again the owner, again the harness: I circle the same harness and owner."]
    assert d._ruminating() is True
    d.tick_all()
    assert "pattern_break" in calls[0] and "completely different" in calls[0] and "harness" in calls[0].split("AVOID")[1]
    cats = {json.loads(p)["category"] for (p,) in d.c.execute("SELECT payload FROM events WHERE kind='reflection'")}
    assert "pattern_break" in cats
    d3, *_ = mk(); d3.reflections = ["I wonder about rain.", "Numbers feel heavy today, honestly."]
    assert d3._ruminating() is False


def test_there_are_twelve_thought_directions_besides_the_pattern_break():
    assert len(D.THOUGHT_CATEGORIES) == 12 and "pattern_break" not in D.THOUGHT_CATEGORIES and "dreams_inner_life" in D.THOUGHT_CATEGORIES


def test_reflection_is_scrubbed_budgeted_and_repetition_is_suppressed():
    d, posts, calls, clock = mk(reply="token=sk-abcdefghijklmnop leaks? no. Attention stays on the body channel because load is high.")
    d.tick_all()
    t = [p["text"] for p in posts if p["kind"] == "cdaemon.reflection"][0]
    assert "sk-abc" not in t
    n = len(calls); clock.t += 400
    d.tick_all()                                           # the same text again: the quality gate drops it
    assert len([p for p in posts if p["kind"] == "cdaemon.reflection"]) == 1
    d2, p2, c2, _ = mk(); d2.budget_left = 0
    d2.tick_all()
    assert c2 == [] and not [p for p in p2 if p["kind"] == "cdaemon.reflection"]


def test_llm_failure_never_raises_and_is_counted():
    def boom(system, prompt):
        raise RuntimeError("429")
    d, posts, calls, clock = mk(llm=boom)
    d.tick_all()
    assert d.status()["llm_fail"] >= 1 and not [p for p in posts if p["kind"] == "cdaemon.reflection"]


def test_state_survives_a_restart():
    d, posts, calls, clock = mk()
    d.tick_all(); d.add_goal("keep the immune system green", 0.9); d.remember("first boot with the daemon", 1.0); d.save()
    d2 = D.CDaemon(lambda *a, **k: {}, lambda s, p: "", lambda: {}, d.db_path, clock=clock)
    assert "keep the immune system green" in d2.goals and any("first boot" in m["text"] for m in d2.memory)
    assert d2.verify_chain()[0]


def test_status_states_the_functional_policy_and_no_provider_or_key_is_in_the_source():
    d, *_ = mk()
    s = d.status()
    assert "no claim" in s["policy"].lower() and s["loops"] and "frames" in s
    src = open(os.path.join(HERE, "mgd_cdaemon.py")).read().lower()
    for bad in ("integrate.api.nvidia", "api.openai", "api.anthropic", "groq.com", "openrouter.ai", "ollama", "keys.env", "sk-ant", "nvapi-"):
        assert bad not in src, bad


def test_cvar_and_policy_selection_follow_the_ecehm_rule():
    """spec room#215/#222 (enter-the-void run): pi* = argmin rho_alpha(L|P_pi) subject to rho_alpha <= tau; rho_alpha = CVaR (mean of the worst alpha tail)"""
    assert abs(D.cvar([1, 2, 3, 4, 10], 0.4) - 7.0) < 1e-9          # worst 40% of 5 samples = {4, 10}
    assert D.cvar([5.0], 0.95) == 5.0
    assert D.cvar([], 0.5) == 0.0
    opts = {"a": [0.1, 0.1, 0.9], "b": [0.2, 0.2, 0.3], "c": [0.0, 0.0, 5.0]}
    assert D.select_policy(opts, alpha=0.34, tau=1.0) == "b"           # lowest tail risk, within tau
    assert D.select_policy(opts, alpha=0.34, tau=0.1) is None          # nothing admissible: abstain, never the least-bad guess
    assert D.select_policy({}, 0.5, 1.0) is None


def test_nonlinearity_residual_is_zero_for_affine_and_positive_for_curved_maps():
    """R_NL(B,w,delta) = |F(B+dw)+F(B-dw)-2F(B)| / (2 d^2), the framework's finite-difference residual (inputs of the run)"""
    aff = lambda x: 3.0 * x + 1.0
    sq = lambda x: x * x
    assert abs(D.nl_residual(aff, 0.7, 1.0, 0.01)) < 1e-9
    assert abs(D.nl_residual(sq, 0.7, 1.0, 0.01) - 1.0) < 1e-6           # (2 d^2) / (2 d^2) = 1


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn(); res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1; res[name[5:]] = ["FAIL", traceback.format_exc()[-600:]]
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())


def test_system_prompt_grounds_the_daemon_as_an_ai_and_drops_human_errand_thoughts():
    assert "Siem Reap" in D.SYSTEM and "no human body" in D.SYSTEM and "journal entry" not in D.SYSTEM
    bad = ("The coffee shop down the street has a corner table where I've never lingered, and the barista knows my usual order by now. "
           "I should walk over there tomorrow and try ordering something unfamiliar.")
    d, posts, calls, clock = mk(reply=bad)
    d._l_idle()
    assert not d.reflections and not [p for p in posts if p["kind"] == "cdaemon.reflection"] and d.humanized_dropped == 1
    d2, posts2, calls2, _ = mk(reply="The model-selection talk with the owner is still open, and I would rather compare the two options on real runs.")
    d2._l_idle()
    assert len(d2.reflections) == 1 and getattr(d2, "humanized_dropped", 0) == 0
    for k in D.THOUGHT_CATEGORIES:                                     # every direction stays free of human framing
        assert not D.HUMAN.search(D.THOUGHT_CATEGORIES[k]), k
