"""Tests for mgd_grf_opinion.py - pytest, stdlib only, in-memory sqlite, fake llm."""
import json
import os
import sqlite3
import tempfile
import time
from pathlib import Path

import pytest

import mgd_grf_opinion as mod


def _fake_llm_ok(system: str, prompt: str) -> str:
    return json.dumps({
        "haltung": "I consider humanity a curious species worth studying.",
        "sicherheit": 0.72,
        "gegenargument": "Humanity may be too unpredictable to model."
    })


def _fake_llm_changed(system: str, prompt: str) -> str:
    return json.dumps({
        "haltung": "Humanity shows surprising coherence in collective action.",
        "sicherheit": 0.85,
        "gegenargument": "Coherence may be temporary."
    })


def _fake_llm_same(system: str, prompt: str) -> str:
    return json.dumps({
        "haltung": "I consider humanity a curious species worth studying.",
        "sicherheit": 0.73,
        "gegenargument": "Humanity may be too unpredictable to model."
    })


def _fake_llm_bad_json(system: str, prompt: str) -> str:
    return "not json"


def _fake_llm_bad_fields(system: str, prompt: str) -> str:
    return json.dumps({"haltung": "x", "sicherheit": 1.5, "gegenargument": "y"})


def _fake_llm_too_long(system: str, prompt: str) -> str:
    return json.dumps({
        "haltung": "x" * 500,
        "sicherheit": 0.5,
        "gegenargument": "y"
    })


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    return c


def _state_dir(tmp_path: Path) -> str:
    return str(tmp_path)


@pytest.fixture
def tmp_state(tmp_path: Path):
    return _state_dir(tmp_path)


def test_first_formation_inserts_row(tmp_state):
    conn = _conn()
    op = mod.Opinions()
    facts = {"z_self": [0.1, 0.2, 0.3, 0.4], "narrative_text": "steady", "confidence_self": 0.6,
             "tonic_da": 0.55, "regime": "steady", "arxiv_summary": ""}
    res = op.step(conn, _fake_llm_ok, facts, [], tmp_state, time.time())
    assert res["formed"] is True
    assert res["subject"] == "menschheit"
    assert res["haltung"] == "I consider humanity a curious species worth studying."
    assert res["sicherheit"] == 0.72
    assert res["revised"] is False
    # Verify DB row
    row = conn.execute("SELECT * FROM f2_meinung WHERE gegenstand = ?", ("menschheit",)).fetchone()
    assert row is not None
    assert row["haltung"] == res["haltung"]
    assert row["sicherheit"] == 0.72
    assert row["begegnungen"] == 1
    assert json.loads(row["revisionen"]) == []


def _seed_others(conn):
    """Mark the other core subjects as just formed and near-certain so round-robin picks 'menschheit' again."""
    mod._ensure_table(conn)
    for subj in mod.CORE_SUBJECTS:
        if subj != "menschheit":
            mod._insert_row(conn, subj, subj, "seeded", 0.99, "test", [], mod._now_iso())


def test_revision_on_significant_change(tmp_state):
    conn = _conn()
    _seed_others(conn)
    op = mod.Opinions()
    facts = {"z_self": [0.1, 0.2, 0.3, 0.4], "narrative_text": "steady", "confidence_self": 0.6,
             "tonic_da": 0.55, "regime": "steady", "arxiv_summary": ""}
    # First formation
    res1 = op.step(conn, _fake_llm_ok, facts, [], tmp_state, time.time())
    assert res1["formed"] and not res1["revised"]
    # Second with changed haltung and sicherheit delta >= 0.1
    res2 = op.step(conn, _fake_llm_changed, facts, [], tmp_state, time.time() + 1)
    assert res2["formed"] and res2["revised"]
    row = conn.execute("SELECT * FROM f2_meinung WHERE gegenstand = ?", ("menschheit",)).fetchone()
    rev = json.loads(row["revisionen"])
    assert len(rev) == 1
    assert rev[0]["alte_haltung"] == res1["haltung"]
    assert rev[0]["alte_sicherheit"] == 0.72
    assert row["begegnungen"] == 1  # not incremented on revision


def test_no_revision_on_small_change(tmp_state):
    conn = _conn()
    _seed_others(conn)
    op = mod.Opinions()
    facts = {"z_self": [0.1, 0.2, 0.3, 0.4], "narrative_text": "steady", "confidence_self": 0.6,
             "tonic_da": 0.55, "regime": "steady", "arxiv_summary": ""}
    res1 = op.step(conn, _fake_llm_ok, facts, [], tmp_state, time.time())
    # Same haltung, sicherheit change < 0.1
    res2 = op.step(conn, _fake_llm_same, facts, [], tmp_state, time.time() + 1)
    assert res2["formed"] and not res2["revised"]
    row = conn.execute("SELECT * FROM f2_meinung WHERE gegenstand = ?", ("menschheit",)).fetchone()
    assert row["begegnungen"] == 2  # incremented


def test_revision_on_new_evidence(tmp_state):
    conn = _conn()
    _seed_others(conn)
    op = mod.Opinions()
    facts = {"z_self": [0.1, 0.2, 0.3, 0.4], "narrative_text": "steady", "confidence_self": 0.6,
             "tonic_da": 0.55, "regime": "steady", "arxiv_summary": "", "new_evidence_ids": ["arxiv:123"]}
    res1 = op.step(conn, _fake_llm_ok, facts, [], tmp_state, time.time())
    facts2 = {**facts, "new_evidence_ids": ["arxiv:456"]}
    res2 = op.step(conn, _fake_llm_changed, facts2, [], tmp_state, time.time() + 1)
    assert res2["revised"] is True


def test_parse_failure_no_write(tmp_state):
    conn = _conn()
    op = mod.Opinions()
    facts = {"z_self": [0.1, 0.2, 0.3, 0.4], "narrative_text": "steady", "confidence_self": 0.6,
             "tonic_da": 0.55, "regime": "steady", "arxiv_summary": ""}
    res = op.step(conn, _fake_llm_bad_json, facts, [], tmp_state, time.time())
    assert res["formed"] is False
    assert res["reason"] == "parse_failed"
    assert conn.execute("SELECT COUNT(*) FROM f2_meinung").fetchone()[0] == 0


def test_bad_fields_rejected(tmp_state):
    conn = _conn()
    op = mod.Opinions()
    facts = {"z_self": [0.1, 0.2, 0.3, 0.4], "narrative_text": "steady", "confidence_self": 0.6,
             "tonic_da": 0.55, "regime": "steady", "arxiv_summary": ""}
    for bad in (_fake_llm_bad_fields,):
        res = op.step(conn, bad, facts, [], tmp_state, time.time())
        assert res["formed"] is False
        assert res["reason"] == "parse_failed"


def test_budget_limit(tmp_state):
    conn = _conn()
    op = mod.Opinions()
    facts = {"z_self": [0.1, 0.2, 0.3, 0.4], "narrative_text": "steady", "confidence_self": 0.6,
             "tonic_da": 0.55, "regime": "steady", "arxiv_summary": ""}
    # Default max_per_h = 2
    res1 = op.step(conn, _fake_llm_ok, facts, [], tmp_state, time.time())
    res2 = op.step(conn, _fake_llm_ok, facts, ["ich_selbst"], tmp_state, time.time() + 1)
    res3 = op.step(conn, _fake_llm_ok, facts, ["die_welt"], tmp_state, time.time() + 2)
    assert res1["formed"] and res2["formed"]
    assert res3["formed"] is False
    assert res3["reason"] == "budget_exceeded"


def test_kill_file_blocks(tmp_state):
    conn = _conn()
    op = mod.Opinions()
    facts = {"z_self": [0.1, 0.2, 0.3, 0.4], "narrative_text": "steady", "confidence_self": 0.6,
             "tonic_da": 0.55, "regime": "steady", "arxiv_summary": ""}
    kill = Path(tmp_state) / "OPINION_KILL"
    kill.write_text("")
    res = op.step(conn, _fake_llm_ok, facts, [], tmp_state, time.time())
    assert res["formed"] is False
    assert res["reason"] == "killed"
    kill.unlink()


def test_audit_log_written(tmp_state):
    conn = _conn()
    op = mod.Opinions()
    facts = {"z_self": [0.1, 0.2, 0.3, 0.4], "narrative_text": "steady", "confidence_self": 0.6,
             "tonic_da": 0.55, "regime": "steady", "arxiv_summary": ""}
    op.step(conn, _fake_llm_ok, facts, [], tmp_state, time.time())
    audit_path = Path(tmp_state) / "opinion_audit.jsonl"
    assert audit_path.exists()
    line = audit_path.read_text().strip()
    entry = json.loads(line)
    assert entry["subject"] == "menschheit"
    assert entry["formed"] is True
    assert entry["sicherheit"] == 0.72
    assert entry["revised"] is False


def test_snapshot_restore_roundtrip():
    op = mod.Opinions()
    op._formed_this_hour = 1
    op._hour_start = 123
    snap = op.snapshot()
    op2 = mod.Opinions()
    op2.restore(snap)
    assert op2._formed_this_hour == 1
    assert op2._hour_start == 123


def test_core_subjects_always_present():
    conn = _conn()
    op = mod.Opinions()
    facts = {"z_self": [0.1, 0.2, 0.3, 0.4], "narrative_text": "steady", "confidence_self": 0.6,
             "tonic_da": 0.55, "regime": "steady", "arxiv_summary": ""}
    # Run 3 steps with no hints
    subjects = []
    for i in range(3):
        res = op.step(conn, _fake_llm_ok, facts, [], "/tmp", time.time() + i * 3600)
        subjects.append(res["subject"])
    assert set(subjects) == {"menschheit", "ich_selbst", "die_welt"}


def test_subject_hint_adds_candidates(tmp_state):
    conn = _conn()
    op = mod.Opinions()
    facts = {"z_self": [0.1, 0.2, 0.3, 0.4], "narrative_text": "steady", "confidence_self": 0.6,
             "tonic_da": 0.55, "regime": "steady", "arxiv_summary": ""}
    # With hint, that subject becomes candidate
    res = op.step(conn, _fake_llm_ok, facts, ["custom_topic"], tmp_state, time.time())
    assert res["subject"] in {"menschheit", "ich_selbst", "die_welt", "custom_topic"}


def test_sicherheit_clamped_0_1(tmp_state):
    conn = _conn()
    op = mod.Opinions()
    facts = {"z_self": [0.1, 0.2, 0.3, 0.4], "narrative_text": "steady", "confidence_self": 0.6,
             "tonic_da": 0.55, "regime": "steady", "arxiv_summary": ""}
    # LLM returns edge values
    def llm_edge(system, prompt):
        return json.dumps({"haltung": "test", "sicherheit": -0.5, "gegenargument": "x"})
    res = op.step(conn, llm_edge, facts, [], tmp_state, time.time())
    assert res["formed"] is False  # parse fails on out of range


def test_llm_exception_handled(tmp_state):
    conn = _conn()
    op = mod.Opinions()
    facts = {"z_self": [0.1, 0.2, 0.3, 0.4], "narrative_text": "steady", "confidence_self": 0.6,
             "tonic_da": 0.55, "regime": "steady", "arxiv_summary": ""}
    def llm_raises(system, prompt):
        raise RuntimeError("pool down")
    res = op.step(conn, llm_raises, facts, [], tmp_state, time.time())
    assert res["formed"] is False
    assert "llm_error" in res["reason"]


if __name__ == "__main__":
    pytest.main([__file__, "-q"])

def test_claims_policy_blocks_consciousness_claim(tmp_state):
    conn = _conn()
    op = mod.Opinions()
    facts = {"z_self": [0.1, 0.2, 0.3, 0.4], "narrative_text": "steady", "confidence_self": 0.6,
             "tonic_da": 0.55, "regime": "steady", "arxiv_summary": ""}
    claim = lambda s, p: json.dumps({"haltung": "Ich bin bewusst und habe echte Gefuehle.", "sicherheit": 0.9, "gegenargument": "x"})
    res = op.step(conn, claim, facts, [], tmp_state, time.time())
    assert res["formed"] is False and res["reason"] == "claims_policy"
    assert conn.execute("SELECT COUNT(*) FROM f2_meinung").fetchone()[0] == 0
    ok = lambda s, p: json.dumps({"haltung": "Ich halte die Menschheit fuer lernfaehig, weil Fehlerraten sinken.", "sicherheit": 0.6, "gegenargument": "x"})
    assert op.step(conn, ok, facts, [], tmp_state, time.time())["formed"] is True


def test_too_long_is_truncated_not_discarded(tmp_state):
    conn = _conn()
    op = mod.Opinions()
    facts = {"z_self": [0.1, 0.2, 0.3, 0.4], "narrative_text": "steady", "confidence_self": 0.6,
             "tonic_da": 0.55, "regime": "steady", "arxiv_summary": ""}
    res = op.step(conn, _fake_llm_too_long, facts, [], tmp_state, time.time())
    assert res["formed"] is True and len(res["haltung"]) <= 400
