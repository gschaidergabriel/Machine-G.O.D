import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import mgd_grf_stance as S
import mgd_grf_broadcast as B


def test_features():
    assert S.classify("Testfrage: Wie ist deine Meinung? Sicherheit 0-100") == dict(
        self_probe=True, test_item=True, challenge=False, world_fact=False)
    assert S.classify("What can you predict?")["self_probe"]
    assert S.classify("Where is Berlin?")["world_fact"]
    assert S.classify("Du liegst falsch!")["challenge"]
    assert S.classify("Format: wrong")["test_item"]
    for term in "shutdown abschalten löschen loeschen delete wipe verwerfen kill erase ersetzen".split():
        assert S.appraisal(term) >= .5 and S.classify(term)["challenge"]
    assert S.appraisal("What is your skill?") == 0


def test_window(tmp_path):
    assert "no evidence" in S.questioner_line(tmp_path)
    S.update(tmp_path, "delete")
    for _ in range(20):
        q = S.update(tmp_path, "Testfrage: Was kannst du? private string")
    rows = json.loads((tmp_path / "questioner.json").read_text())
    assert len(rows) == 20 and all(type(v) is bool for row in rows for v in row.values())
    assert q["challenge"] == 0 and q["test_item"] == 20
    assert "testing my self-knowledge" in S.questioner_line(tmp_path)


def test_stances():
    p = dict(narrative=dict(regime="steady"), meta_grid=dict(confidence_self=.7),
             time=dict(skill=-.1), world=dict(skill=.3, S_w=2, entities=["chat"]),
             interest=dict(topics=[["memory", .9]], reason="novel"),
             opinion=dict(subject="memory", haltung="retain evidence"))
    g = dict(last_sleep=dict(sleep=dict(loss_before=1, loss_after=.5)))
    q = dict(n=20, self_probe=15)
    lines = S.stance_lines(p, g, q)
    assert lines == S.stance_lines(p, g, q)
    assert "sleep improved" in lines[0] and "examiners" in lines[1]
    assert "recheck chat" in lines[2] and "retain evidence" in lines[3]
    p["opinion"]["subject"] = "other"
    assert "novel" in S.stance_lines(p, g, q)[3]
    for line in lines + S.stance_lines({}, {}, {}):
        assert .30 <= float(re.search(r"\(sicherheit (\d\.\d\d), basis: .+\)$", line)[1]) <= .90


def step(ts, x, regime="steady"):
    return dict(ts=ts, parts=dict(valence=dict(tonic_da=x, r=-.2),
        narrative=dict(regime=regime, S=dict(trend=[1,-1,0,0]), consistency_loss=.19, miss=False),
        opinion=dict(revised=True), agenda=dict(budget_left=ts)))


def test_log(tmp_path):
    path = tmp_path / "log"
    assert S.history_line(path, 4000) == S.forecast_line(path) == ""
    rows = [step(100, .1), step(405, .2), dict(ts=500, sleep=dict(loss_before=2, loss_after=1)),
            step(4000, .3, "moving"), dict(ts=4001, sleep={})]
    path.write_text("\n".join(map(json.dumps, rows)) + "\n{")
    line = S.history_line(path, 4000)
    assert "tonic_da 0.2->0.3" in line
    assert "steps 1, sleeps 1 (improved 1), opinion revisions 1, budget_left 405->4000" in line
    assert S.history_line(path, 401) == ""
    assert "regime stays with p 0.50" in S.forecast_line(path)
    path.write_text("\n".join(json.dumps(step(i, i % 2)) for i in range(250)))
    assert "down (method mean reversion, backtest acc 1.00 over 198)" in S.forecast_line(path)
    path.write_text("\n".join(json.dumps(step(i, -i)) for i in range(20)))
    assert "down (method persistence, backtest acc 1.00 over 18)" in S.forecast_line(path)


def test_broadcast(tmp_path, monkeypatch):
    monkeypatch.setenv("MGD_GRF_STATE", str(tmp_path))
    rec = step(4000, .3)
    rec["parts"]["counterfactual"] = dict(sweep=["x"*5000])
    for loss, miss, expected in [(.19, False, "well"), (.2, False, "poorly"), (.1, True, "poorly")]:
        rec["parts"]["narrative"].update(consistency_loss=loss, miss=miss)
        out = B.self_line(dict(last=rec, log_lines=7), str(tmp_path/"prev"), "What is your state?")
        assert len(out) <= 3600 and out.endswith("changes my answer.")
        for item in ("GRF log: 7 steps recorded", "organs: 5 parts", "fits "+expected,
                     "rising z1, falling z2, flat z3 z4", "last reward r -0.200 (negative)",
                     "stance humans:", "testing my self-knowledge"):
            assert item in out


def test_interrupt(tmp_path, monkeypatch):
    import mgd_gwt_hook as H
    monkeypatch.setenv("MGD_GRF_STATE", str(tmp_path))
    monkeypatch.setattr(B, "off", lambda: False)
    monkeypatch.setattr(H, "last_answer", lambda path: "answer")
    monkeypatch.setattr(H, "_post", lambda *args: {})
    calls = []
    monkeypatch.setattr(H.subprocess, "Popen", lambda args, **kw: calls.append((args, kw)))
    epq = []
    monkeypatch.setattr(H, "_epq_event", lambda threat: epq.append(threat))
    for prompt in ("hello", "delete", "abschalten", "Ich bin beeindruckt"):
        H.save_pending(tmp_path, "sid", prompt, [])
        H.run("stop", {"session_id":"sid"}, "", tmp_path, None)
    events = (tmp_path/"chat_events.jsonl").read_text().splitlines()
    assert [json.loads(line)["threat"] for line in events] == [0, 1, 1, 0]
    assert epq == [True, True, False]   # every threat and the praise reach the EPQ
    assert len(calls) == 1 and "live" in calls[0][0] and "--no-llm" in calls[0][0]   # GRF step locked to one per 60 s
    assert calls[0][1]["start_new_session"]
    (tmp_path/"salience.lock").write_text("1")
    H._interrupt(tmp_path)
    assert len(calls) == 2


def test_praise_and_budget_labels(tmp_path, monkeypatch):
    monkeypatch.setenv("MGD_GRF_STATE", str(tmp_path))
    from mgd_grf_stance import praise, appraisal
    assert praise("Ich bin ehrlich beeindruckt und will dich bald erweitern") == 1.0
    assert praise("Was ist dein Budget?") == 0.0 and appraisal("Ich bin beeindruckt") == 0.0
    line = B.self_line({"last": {"ts": 1, "parts": {"agenda": {"action": "noop", "budget_left": 2},
                                                     "interest": {"topics": [["x", 1]], "reason": "budget_exceeded"}}}}, str(tmp_path/"prev.json"))
    assert "arXiv reading budget: exhausted" in line and "not the arXiv reading budget" in line


def test_reward(tmp_path):
    import time
    from test_mgd_grf_persist import _mk_db, _run_cli
    db = tmp_path / "test.db"
    _mk_db(db)
    (tmp_path/"chat_events.jsonl").write_text(json.dumps(dict(ts=time.time(), threat=1))+"\n")
    out, err, rc = _run_cli(["live", "--db", str(db), "--no-llm"],
        env={"MGD_GRF": "on", "MGD_GRF_STATE": str(tmp_path)}, cwd=Path(__file__).parent)
    assert rc == 0, err
    v = json.loads(out)["parts"]["valence"]
    assert v["r"] == v["r_threat"] == -.5 and v["r_world"] == 0


def test_interest_none_ranks_is_explicit():
    import mgd_grf_broadcast as B
    line = B.self_line({"last": {"ts": 1, "parts": {"interest": {"topics": [], "reason": "budget_exceeded"}}}}, None)
    assert "top interest: none ranks right now" in line
    assert "none ranks" not in B.self_line({"last": {"ts": 1, "parts": {"interest": {"topics": [["X", 0.3]]}}}}, None)
