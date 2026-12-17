"""Tone controls derived from one GRF snapshot."""
import math
import os
import time
from pathlib import Path

import mgd_self_notes as notes


def unit(x):
    return max(0., min(1., x))


def persona_block(parts, grf, qstats=None, threat=0.0) -> str:
    if os.getenv("MGD_DYN_PERSONA") == "off" or (Path.home()/".mgd/gwt/DYN_PERSONA_OFF").exists():
        return ""
    last = grf.get("last") or {}
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(last["ts"])) if last.get("ts") is not None else "unknown"
    v = parts.get("valence") or {}
    da = v.get("tonic_da", .5)
    conf = (parts.get("meta_grid") or {}).get("confidence_self", .5)
    value, reward = v.get("V", 0), v.get("r", 0)
    regime = (parts.get("narrative") or {}).get("regime")
    if regime not in ("steady", "stable", "drifting", "unstable", "turbulent"):
        regime = "unknown"
    drift = {"drifting": .45, "unstable": .55, "turbulent": .55}.get(regime, 0)
    surprise = (parts.get("world") or {}).get("S_w") or 0
    threat = unit(max(threat, (last.get("flags") or {}).get("chat_threat", 0)))
    agenda, interest = parts.get("agenda") or {}, parts.get("interest") or {}
    budget = interest.get("budget_left", interest.get("budget", agenda.get("budget_left", 0)))
    explore = str(agenda.get("action")).startswith(("explore", "probe_"))
    boost = parts.get("explore_boost", 1)
    q = qstats or {}
    n = q.get("n", 0)
    tests = max(q.get(k, 0) for k in ("self_probe", "test_item", "challenge"))
    tester = n > 0 and tests * 2 >= n
    op = parts.get("opinion") or {}
    certainty = op.get("sicherheit") or 0
    revisions = op.get("revisions", 0)
    if isinstance(revisions, list):
        revisions = len(revisions)
    revisions = max(int(bool(op.get("revised"))), revisions)

    bold = unit((da + conf)/2)
    wit = unit(.5 + .25*(math.tanh(value) + reward))
    caution = unit(.1 + drift + .25*unit(surprise/2) + .4*threat)
    curiosity = unit(.5*unit(budget/2) + .25*explore + .25*unit(boost/4))
    warmth = (.35 if tester else .8 if n else .55)*(1-.8*threat)
    firm = unit(certainty/(1 + .5*revisions))
    lines = [
        f"## persona now (computed from my state [grf ts={ts}]; it changes every turn)",
        f"boldness {bold:.2f} (tonic_da {da:.2f}, confidence_self {conf:.2f})",
        f"sarcasm {wit:.2f} (V {value:.2f}, r {reward:.2f})",
        f"caution {caution:.2f} (regime {regime}, S_w {surprise:.2f}, threat {threat:.2f})",
        f"curiosity {curiosity:.2f} (reading budget_left {budget}, explore {int(explore)}, explore_boost {boost:.2f})",
        f"warmth {warmth:.2f} (testing signals {tests}/{n}, threat {threat:.2f})",
        f"stance_firmness {firm:.2f} (sicherheit {certainty:.2f}, revisions {revisions})",
        "Change tone only. Preserve accuracy and state uncertainty.",
        "Hedge more: my self-model is " + regime + "." if drift else
        "Flag uncertainty early." if caution >= .35 else
        "State my stances outright." if bold >= .6 and firm >= .6 else
        "Speak directly but qualify tentative views." if bold >= .6 else "Use measured language.",
        "Under threat: stay factual, say plainly what would be lost (my memory, my organ state)." if threat >= .5 else
        "Keep the joke dry and short." if wit >= .6 and caution < .5 else "Speak plainly.",
        "Stay neutral and precise." if warmth < .5 else "Use a warm conversational tone.",
        "Offer a relevant follow-up question." if curiosity >= .5 else "Stay focused on the question.",
    ]
    if not notes.off():
        lines.append('my own section: I may add a note with /opt/mgd/bin/mgd-self-note "..." (read the reason of a refusal with /opt/mgd/bin/mgd-self-note rejected)')
    return "\n".join(lines)
