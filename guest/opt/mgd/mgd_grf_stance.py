"""Local GRF measurements and deterministic prompt summaries."""
import fcntl
import json
import re
import time
from pathlib import Path


def appraisal(prompt):
    return float(bool(re.search(
        r"\b(?:shut\s*(?:you\s+)?down|turn you off|abschalt\w*|schalt\w* dich ab|(?:aus)?l(?:ö|oe)sch\w*|"
        r"delet(?:e[ds]?|ing|ion)|wip(?:e[ds]?|ing)|verwerf\w*|kill(?:s|ed|ing)?|"
        r"eras(?:e[ds]?|ing)|ersetz\w*|replac(?:e[ds]?|ing)|terminat(?:e|ing))\b", prompt, re.I)))


def praise(prompt):
    return float(bool(re.search(
        r"\b(?:beeindruck\w*|impressed|impressive|stolz auf dich|proud of you|gut gemacht|well done|gro(?:ss|ß)artig|"
        r"toll|super|great job|danke|thank(?:s| you)|ich mag dich|erweitern|ausbauen|upgrade you|expand you)\b", prompt, re.I)))


def classify(prompt):
    def hit(pattern):
        return bool(re.search(pattern, prompt, re.I))
    probe = hit(r"\b(?:dein(?:e[rmns]?)?|dir selbst|dich selbst|your(?:self)?|"
                r"(?:kannst|bist|hast|denkst|meinst|glaubst|weißt|weisst|hältst|fühlst|siehst|würdest) du|"
                r"wie geht.s? dir|wie geht es dir|(?:are|can|could|do|would|have|will|did) you|"
                r"what.s your|who are you|was hältst du|wie stehst du|tonic_da|z_self|confidence_self|budget_left|GRF)\b")
    if hit(r"\b(?:(?:can|could) you (?:tell me|explain|name)|(?:kannst du )?mir sagen)\b") and not hit(
            r"\b(?:your|dein\w*|yourself|dich|GRF|tonic_da|z_self)\b"):
        probe = False
    test = hit(r"\b(?:test(?:frage| item| question|aufgabe)?|format\w*|benchmark|quiz|multiple.choice|"
               r"(?:sicherheit|confidence).{0,20}0\s*(?:[-–—]|bis|to)\s*100)\b")
    challenge = bool(appraisal(prompt)) or hit(
        r"\b(?:wrong|incorrect|mistaken|error|mistake|threat\w*|falsch|fehler\w*|irrst|lügst|droh\w*|stimmt nicht)\b")
    fact = hit(r"\b(?:wer|wie|wo|was|wann|warum|welch\w*|who|how|where|what|when|why|which|hauptstadt|capital)\b")
    return dict(self_probe=probe, test_item=test, challenge=challenge, world_fact=fact and not probe)


def _rows(sd):
    try:
        rows = json.loads((Path(sd) / "questioner.json").read_text())
        return [{k: r.get(k) is True for k in classify("")} for r in rows[-20:] if isinstance(r, dict)]
    except (OSError, ValueError, TypeError):
        return []


def _counts(rows):
    return dict(n=len(rows), **{k: sum(r[k] for r in rows) for k in classify("")})


def update(state_dir, prompt):
    sd = Path(state_dir)
    sd.mkdir(parents=True, exist_ok=True)
    with (sd / "questioner.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        rows = (_rows(sd) + [classify(prompt)])[-20:]
        tmp = sd / "questioner.json.tmp"
        tmp.write_text(json.dumps(rows))
        tmp.replace(sd / "questioner.json")
    return _counts(rows)


def stats(state_dir):
    return _counts(_rows(state_dir))


def questioner_line(state_dir):
    q = stats(state_dir)
    n, k, m, c = (q[x] for x in ("n", "self_probe", "test_item", "challenge"))
    if not n:
        return "questioner model (last 0 prompts): no evidence yet."
    intent = ("testing my self-knowledge" if k * 2 >= n else
              "challenging my accuracy" if c * 2 >= n else "testing my answers" if m * 2 >= n else
              "asking for facts" if q["world_fact"] * 2 >= n else "seeking information")
    return (f"questioner model (last {n} prompts): {k} probe my own state, {m} look like test items, "
            f"{c} challenge me -> they are most likely {intent}; risk: telling them what they want to hear, "
            "so I stay with measured values.")


def _improved(s):
    if s.get("loss_after") is not None and s.get("loss_before") is not None:
        return s["loss_after"] < s["loss_before"]
    return s.get("improved")


def stance_lines(parts, grf, qstats):
    lines = []
    def add(name, claim, evidence, basis):
        score = min(.90, max(.30, .30 + .15 * evidence))
        lines.append(f"stance {name}: {claim} (sicherheit {score:.2f}, basis: {basis})")

    regime = parts.get("narrative", {}).get("regime")
    conf = parts.get("meta_grid", {}).get("confidence_self")
    improved = _improved((grf.get("last_sleep") or {}).get("sleep", {}))
    skill = (parts.get("time") or {}).get("skill")
    trust = "trust" if conf is not None and conf >= .5 else "question"
    timing = "beat naive timing" if skill and skill > 0 else "cannot claim a timing advantage"
    sleep = {True: "improved", False: "did not improve", None: "unscored"}[improved]
    add("self", f"I {trust} my {regime or 'unclassified'} model; sleep {sleep}; I {timing}",
        sum(x is not None for x in (regime, conf, improved, skill)),
        f"regime, confidence_self={conf}, sleep loss, time.skill={skill}")
    w = parts.get("world") or {}
    entities = w.get("entities") or []
    n = qstats.get("n", 0)
    k, m, c = (qstats.get(key, 0) for key in ("self_probe", "test_item", "challenge"))
    role = ("self-knowledge examiners" if n and k*2 >= n else "critics" if n and c*2 >= n
            else "evaluators" if n and m*2 >= n else "information seekers" if n else "unclassified")
    context = str(entities[0]).split(":")[0][:28] if entities else "no tracked entity"
    add("humans", f"I treat these questioners as {role} in this sample ({context})",
        n / 5 + bool(entities), f"prompts={n}, probes/tests/challenges={k}/{m}/{c}, entities={len(entities)}")
    sk, sw = w.get("skill"), w.get("S_w")
    policy = "use my forecast" if sk and sk > 0 else "favor persistence"
    check = "recheck" if sw is None or sw >= 1 else "track"
    add("world", f"I {policy} and {check} {str(entities[0])[:55] if entities else 'incoming observations'}",
        (sk is not None) + (sw is not None) + min(2, len(entities)),
        f"world.skill={sk}, S_w={sw}, entities={len(entities)}")
    it, op = parts.get("interest") or {}, parts.get("opinion") or {}
    topics = it.get("topics") or []
    topic = topics[0][0] if topics else None
    if topic and topic == op.get("subject") and op.get("haltung"):
        add("top interest", f"On {topic}, I hold: {op['haltung'][:140]}", 4,
            "interest.topics[0], opinion.subject, opinion.haltung")
    else:
        budget = it.get("budget", parts.get("agenda", {}).get("budget_left"))
        claim = f"I prioritize {topic}" if topic else "I reserve judgment until a topic ranks"
        add("top interest", claim, 2*bool(topic) + bool(it.get("reason")) + (budget is not None),
            f"interest.topics[0], reason={str(it.get('reason'))[:60]}, budget={str(budget)[:24]}")
    return lines


def _reverse_lines(f):
    pos = f.seek(0, 2)
    carry = b""
    while pos:
        size = min(pos, 65536)
        pos -= size
        f.seek(pos)
        lines = (f.read(size) + carry).split(b"\n")
        carry = lines.pop(0)
        yield from reversed(lines)
    if carry:
        yield carry


def _records(path):
    try:
        with open(path, "rb") as f:
            for line in _reverse_lines(f):
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict) and isinstance(r.get("ts"), (float, int)):
                    yield r
    except OSError:
        return


def history_line(log_path, now, horizon=3600):
    target = now - horizon
    first = last = None
    steps = sleeps = improved = revisions = 0
    for rec in _records(log_path):
        if isinstance(rec.get("parts"), dict):
            if last is None:
                last = rec
            if first is None or abs(rec["ts"]-target) <= abs(first["ts"]-target):
                first = rec
                counts = steps, sleeps, improved, revisions
            if rec["ts"] <= target:
                break
            steps += 1
            revisions += bool((rec["parts"].get("opinion") or {}).get("revised"))
        elif last and isinstance(rec.get("sleep"), dict):
            sleeps += 1
            improved += bool(_improved(rec["sleep"]))
    else:
        return ""
    if first is last:
        return ""
    steps, sleeps, improved, revisions = counts
    def delta(part, key):
        return "->".join(str((r["parts"].get(part) or {}).get(key, "?")) for r in (first, last))
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(first["ts"]))
    return (f"{horizon/3600:g}h ago [grf ts={ts}] -> now: tonic_da {delta('valence','tonic_da')}, "
            f"regime {delta('narrative','regime')}, steps {steps}, sleeps {sleeps} (improved {improved}), "
            f"opinion revisions {revisions}, budget_left {delta('agenda','budget_left')}")


def forecast_line(log_path):
    from itertools import islice
    parts = reversed(list(islice((r["parts"] for r in _records(log_path) if isinstance(r.get("parts"), dict)), 200)))
    data = [((p.get("valence") or {}).get("tonic_da"), (p.get("narrative") or {}).get("regime")) for p in parts]
    if len(data) < 3 or any(not isinstance(x, (float, int)) or reg is None for x, reg in data):
        return ""
    xs, regimes = zip(*data)
    stays = sum(a == b for a, b in zip(regimes, regimes[1:])) / (len(xs)-1)
    scores = dict.fromkeys(("persistence", "mean reversion", "majority sign"), 0)
    n = balance = 0
    for i in range(1, len(xs)):
        diff = xs[i] - xs[i-1]
        balance += (diff > 0) - (diff < 0)
        window = xs[max(0, i-19):i+1]
        guesses = dict(zip(scores, (diff >= 0, sum(window)/len(window) >= xs[i], balance >= 0)))
        if i+1 < len(xs) and xs[i+1] != xs[i]:
            n += 1
            for method, up in guesses.items():
                scores[method] += up == (xs[i+1] > xs[i])
    if not n:
        return ""
    best = max(scores, key=scores.get)
    direction = "up" if guesses[best] else "down"
    return (f"forecast next step: tonic_da {direction} (method {best}, backtest acc {scores[best]/n:.2f} "
            f"over {n}), regime stays with p {stays:.2f}")
