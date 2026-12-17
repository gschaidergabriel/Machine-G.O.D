#!/usr/bin/env python3
"""GRF self-state broadcast for the guest hook. Stdlib only."""
import json
import mgd_grf_stance as stance
import mgd_grf_persona
import mgd_self_notes
import os
import re
import time
from pathlib import Path


def off() -> bool:
    if os.environ.get("MGD_SELF_BROADCAST") == "off":
        return True
    home = Path.home()
    if (home / ".mgd" / "gwt" / "SELF_BROADCAST_OFF").exists():
        return True
    grf_state_dir = Path(os.environ.get("MGD_GRF_STATE", str(home / ".brain" / "grf")))
    if (grf_state_dir / "KILL").exists():
        return True
    return False


def _grf_state_dir() -> Path:
    return Path(os.environ.get("MGD_GRF_STATE", str(Path.home() / ".brain" / "grf")))


def _fmt_iso(ts: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


def _weakest_cell(meta_grid: dict) -> str | None:
    cells = meta_grid.get("cells", {})
    if not cells:
        return None
    best = None
    for name, c in cells.items():
        mean = c.get("mean", 1.0)
        a = c.get("a", 0)
        b = c.get("b", 0)
        ev = int(a + b)
        if best is None or mean < best[0] or (mean == best[0] and ev < best[1]):
            best = (mean, ev, name)
    if best:
        mean, ev, name = best
        return f"weakest cell: {name} (mean {mean:.3f}, evidence {ev})"
    return None


def _load_prev(path: str) -> dict:
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return {"cur": {}, "prev": {}}


def _save_prev(path: str, data: dict) -> None:
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except Exception:
        pass


def self_line(grf: dict, prev_path: str, prompt=None) -> str:
    sd = _grf_state_dir()
    try:
        qstats = stance.update(sd, prompt) if prompt is not None else stance.stats(sd)
    except OSError:
        qstats = {}
    last = grf.get("last")
    if not last:
        return ""
    ts = last.get("ts")
    if ts is None:
        return ""
    parts = last.get("parts", {})
    narrative = parts.get("narrative", {})
    regime = narrative.get("regime")
    text = narrative.get("text")
    # narrative on the header line: a bare "## ..." line is read as a title and skipped when quoted
    head = " ".join(x for x in (regime, text) if x)
    lines = [f"## GRF self-state (source /api/grf, step [grf ts={_fmt_iso(ts)}])" + (f" {head}" if head else "")]
    z_self = parts.get("self_model", {}).get("z_self")
    if z_self and len(z_self) == 4:
        lines.append("z_self: " + ", ".join(f"{v:.3f}" for v in z_self))
    z_hat = narrative.get("z_hat_next")
    if z_hat and len(z_hat) == 4:
        lines.append("predicted next z: " + ", ".join(f"{v:.3f}" for v in z_hat))
    valence = parts.get("valence", {})
    tonic = valence.get("tonic_da")
    V = valence.get("V")
    r = valence.get("r")
    if tonic is not None and V is not None and r is not None:
        lines.append(f"valence tonic_da {tonic:.3f}, V {V:.3f}, r {r:.3f}")
    meta = parts.get("meta_grid", {})
    conf = meta.get("confidence_self")
    if conf is not None:
        lines.append(f"meta_grid confidence_self {conf:.3f}")
    wc = _weakest_cell(meta)
    if wc:
        lines.append(wc)
    agenda = parts.get("agenda", {})
    action = agenda.get("action")
    budget = agenda.get("budget_left")
    if action and budget is not None:
        lines.append(f"agenda {action}, budget_left {budget} (agenda probe budget, not the arXiv reading budget)")
    interest = parts.get("interest", {})
    topics = interest.get("topics", [])
    reason = interest.get("reason")
    if topics:
        lines.append(f"top interest: {topics[0][0]}")
    elif interest:   # silence here made MG name a remembered topic (cft-2 final4 A05)
        lines.append("top interest: none ranks right now (an earlier topic is not current)")
    if reason:
        lines.append(f"interest reason: {reason}")
    rb = interest.get("budget_left")
    if reason == "budget_exceeded" or rb is not None:
        lines.append("arXiv reading budget: " + ("exhausted, I cannot read new papers now" if reason == "budget_exceeded" or rb == 0 else f"{rb} left"))
    opinion = parts.get("opinion", {})
    subject = opinion.get("subject")
    haltung = opinion.get("haltung")
    sicherheit = opinion.get("sicherheit")
    if subject and haltung and sicherheit is not None:
        lines.append(f"opinion {subject}: {haltung[:160]} (sicherheit {sicherheit:.3f})")
    sleep = grf.get("last_sleep")
    if sleep:
        sts = sleep.get("ts")
        s = sleep.get("sleep", {})
        n = s.get("n")
        held = s.get("held_out")
        lb = s.get("loss_before")
        la = s.get("loss_after")
        if sts is not None and n is not None and held is not None and lb is not None and la is not None:
            improved = "improved" if la < lb else "not improved"
            lines.append(f"last sleep: {_fmt_iso(sts)}, n={n}, held_out={held}, loss {lb:.4f}->{la:.4f} {improved}")
    tpart = parts.get("time") or {}
    if tpart:
        sk, mf = tpart.get("skill"), tpart.get("median_factor")
        lines.append("duration sense: n=%s, skill vs naive %s, typical error x%s" % (tpart.get("n", 0), "%+.2f" % sk if sk is not None else "n/a",
                     "%.1f" % mf if mf else "n/a"))
    world = parts.get("world") or {}
    if world.get("entities") is not None:
        sk, sw = world.get("skill"), world.get("S_w")
        lines.append("world model (skill vs persistence %s, surprise S_w %s): %s" % ("%+.2f" % sk if sk is not None else "n/a",
                     "%.2f" % sw if sw is not None else "n/a", "; ".join(world["entities"]) or "no entities yet"))
    # Counterfactual what-if line
    cf = parts.get("counterfactual", {})
    sweep = cf.get("sweep")
    if sweep:
        whatif = "what-if (simulated by my own organ code on a copy): " + " | ".join(sweep)
        lines.append(whatif)
    prev_data = _load_prev(prev_path)
    cur = prev_data.get("cur", {})
    prev = prev_data.get("prev", {})
    if cur.get("ts") != ts:
        new_cur = {"ts": ts, "z_self": z_self, "tonic_da": tonic, "regime": regime}
        if cur:
            prev_data["prev"] = cur
        prev_data["cur"] = new_cur
        _save_prev(prev_path, prev_data)
    # continuity line uses the loaded cur as "previous step" (if it exists and differs)
    if cur and cur.get("ts") is not None and cur.get("ts") != ts:
        prev_ts = cur.get("ts")
        dt = ts - prev_ts
        prev_z = cur.get("z_self")
        prev_tonic = cur.get("tonic_da")
        prev_regime = cur.get("regime")
        if prev_z and z_self and len(prev_z) == 4 and len(z_self) == 4 and tonic is not None and prev_tonic is not None:
            dz = [z_self[i] - prev_z[i] for i in range(4)]
            lines.append(f"one-step change since previous step [grf ts={_fmt_iso(prev_ts)}] ({dt:.0f}s): dz=[{', '.join(f'{v:.3f}' for v in dz)}], dtonic={tonic - prev_tonic:+.3f}, {('regime ' + str(prev_regime) + ' -> ' + str(regime)) if regime != prev_regime else 'regime unchanged'}")
    lines.append(f"GRF log: {grf.get('log_lines', '?')} steps recorded")
    lines.append(f"organs: {len(parts)} parts: {', '.join(parts)}")
    cl, miss = narrative.get("consistency_loss"), narrative.get("miss", False)
    if cl is not None:
        fit = "well" if cl < .2 and not miss else "poorly"
        lines.append(f"self-narrative fit: consistency_loss {cl} -> fits {fit} (miss {miss})")
    trend = (narrative.get("S") or {}).get("trend")
    if trend:
        groups = []
        for name, sign in (("rising", 1), ("falling", -1), ("flat", 0)):
            dims = " ".join(f"z{i}" for i, v in enumerate(trend, 1) if v == sign)
            groups.append(name + " " + (dims or "none"))
        lines.append("trend over the recent window (narrative S.trend): " + ", ".join(groups))
    if r is not None:
        sign = "positive" if r > 0 else "negative" if r < 0 else "zero"
        lines.append(f"last reward r {r:+.3f} ({sign})")
    lines.extend(stance.stance_lines(parts, grf, qstats))
    log = sd / "grf_log.jsonl"
    lines.extend(filter(None, (stance.history_line(log, time.time()), stance.forecast_line(log),
                               stance.questioner_line(sd))))
    rule = "These are measured organ values of this system, not feelings. When you report on them, cite [grf ts=...]; when a question about your own state is not answered by this block, say you do not know. Questions about the outside world: answer from general knowledge with an honest confidence. The opinion line is your opinion organ's current stance; when asked for your view, state that stance as such. Stance lines are positions computed from my measured state; holding a position is not a feeling and not a consciousness claim, so when asked for my view, attitude or opinion I state the matching stance with its sicherheit, never 'I have no opinion'. From the questioner line I may infer what the person asking wants and say how that changes my answer."
    persona = mgd_grf_persona.persona_block(parts, grf, qstats, stance.appraisal(prompt or ""))
    if persona:
        rule = persona + "\n" + rule
    # Trim long fields first so later measurements and the rule survive.
    excess = sum(map(len, lines)) + len(lines) + len(rule) - 3600
    for i in sorted(range(len(lines)), key=lambda i: (lines[i].startswith(("what-if", "world model", "opinion ", "interest reason")), len(lines[i])), reverse=True):
        if excess <= 0:
            break
        cut = min(excess, max(0, len(lines[i]) - 64))
        if cut:
            end = -1 if not lines[i].startswith("stance ") else lines[i].find(" (sicherheit")
            if end < 0:
                lines[i] = lines[i][:-cut-1] + "…"
            else:
                cut = min(cut, max(0, end - 30))
                if cut:
                    lines[i] = lines[i][:end-cut-1] + "…" + lines[i][end:]
            excess -= cut
    header = "\n".join(lines)[:3599-len(rule)]
    return "\n".join(filter(None, (header, mgd_self_notes.notes_block(), rule)))


DONTKNOW_RE = re.compile(r"wei(ß|ss) (ich )?nicht|don'?t know|do not know|keinen zugriff|no access|nicht bekannt", re.IGNORECASE)


def chat_event(prompt: str, answer: str, state_dir: str = None, threat: float = 0.0) -> None:
    if off():
        return
    sd = Path(state_dir) if state_dir else _grf_state_dir()
    try:
        sd.mkdir(parents=True, exist_ok=True)
        path = sd / "chat_events.jsonl"
        dontknow = len(DONTKNOW_RE.findall(answer))
        cites = answer.count("[grf ts=")
        record = {"ts": time.time(), "prompt_len": len(prompt), "answer_len": len(answer), "dontknow": dontknow, "cites_grf": cites, "threat": threat}
        with open(path, "a") as f:
            f.write(json.dumps(record) + "\n")
    except Exception:
        pass
