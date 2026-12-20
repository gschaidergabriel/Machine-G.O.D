"""Tests for mgd_grf_interest.Interests (stdlib only, no network)."""

import os
import json
import sqlite3
import tempfile
import time
from pathlib import Path

import pytest

from mgd_grf_interest import Interests, _clean_topic, _valid_topic


def test_clean_topic():
    assert _clean_topic("  machine learning  ") == "machine learning"
    assert _clean_topic("two topics!@#$") == "two topics"
    assert _clean_topic("a") == ""
    assert _clean_topic("one two three four five six seven") == "one two three four five six"
    assert _clean_topic("valid-topic-123") == "valid-topic-123"


def test_valid_topic():
    assert _valid_topic("machine learning")
    assert _valid_topic("topic-123")
    assert not _valid_topic("a")
    assert not _valid_topic("topic with !")
    assert not _valid_topic("")


def test_snapshot_restore_roundtrip():
    intr = Interests()
    intr.topics = {"machine learning": 0.8, "consciousness": 0.5}
    intr.last_read = {"machine learning": 1000.0}
    intr.step_count = 5
    snap = intr.snapshot()
    intr2 = Interests()
    intr2.restore(snap)
    assert intr2.topics == intr.topics
    assert intr2.last_read == intr.last_read
    assert intr2.step_count == intr.step_count


def test_decay_and_trim():
    intr = Interests()
    for i in range(15):
        intr.topics[f"topic{i}"] = 1.0 - i * 0.05
    intr._decay_weights()
    assert all(w <= 1.0 for w in intr.topics.values())
    assert all(w >= 0.0 for w in intr.topics.values())
    intr._trim_topics()
    assert len(intr.topics) <= 12


def test_pick_topic_respects_6h():
    intr = Interests()
    now = time.time()
    intr.topics = {"recent": 0.9, "old": 0.8}
    intr.last_read = {"recent": now - 100, "old": now - 7 * 3600}
    picked = intr._pick_topic(now)
    assert picked == "old"


def test_step_kill_file(tmp_path: Path):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    (state_dir / "READ_KILL").write_text("")
    conn = sqlite3.connect(":memory:")
    intr = Interests()
    res = intr.step(
        conn_w=conn,
        llm=lambda s, p: "[]",
        fetch=lambda q, n: [],
        opinions={},
        facts={},
        state_dir=str(state_dir),
        now=time.time(),
    )
    assert res["reason"] == "kill_file"
    assert res["read_topic"] is None


def test_step_budget_exceeded(tmp_path: Path):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    audit_path = state_dir / "reading_audit.jsonl"
    now = time.time()
    audit_path.write_text(
        "".join(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now - 100)), "topic": "t"}) + "\n" for _ in range(3)),
        encoding="utf-8",
    )
    conn = sqlite3.connect(":memory:")
    intr = Interests()
    res = intr.step(
        conn_w=conn,
        llm=lambda s, p: "[]",
        fetch=lambda q, n: [],
        opinions={},
        facts={},
        state_dir=str(state_dir),
        now=now,
    )
    assert res["reason"] == "budget_exceeded"


def test_step_no_eligible_topic(tmp_path):
    conn = sqlite3.connect(":memory:")
    intr = Interests()
    now = time.time()
    intr.topics = {"only": 0.5}
    intr.last_read = {"only": now - 100}
    res = intr.step(
        conn_w=conn,
        llm=lambda s, p: "[]",
        fetch=lambda q, n: [],
        opinions={},
        facts={},
        state_dir=str(tmp_path / "state"),
        now=now,
    )
    assert res["reason"] == "no_eligible_topic"


def test_step_read_completed(tmp_path: Path):
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    conn = sqlite3.connect(":memory:")
    intr = Interests()
    now = time.time()
    intr.topics = {"quantum computing": 0.7}
    intr.last_read = {}
    papers = [
        {"id": "http://arxiv.org/abs/2301.00001", "title": "Q1", "summary": "Abstract 1"},
        {"id": "http://arxiv.org/abs/2301.00002", "title": "Q2", "summary": "Abstract 2"},
    ]
    res = intr.step(
        conn_w=conn,
        llm=lambda s, p: "summary",
        fetch=lambda q, n: papers,
        opinions={},
        facts={},
        state_dir=str(state_dir),
        now=now,
    )
    assert res["reason"] == "read_completed"
    assert res["read_topic"] == "quantum computing"
    assert res["papers_n"] == 2
    assert res["new_ids_n"] == 2
    assert 0.0 <= res["info_gain"] <= 1.0
    # Check weight increased
    assert intr.topics["quantum computing"] > 0.7
    # Check DB
    cur = conn.execute("SELECT COUNT(*) FROM grf_reading")
    assert cur.fetchone()[0] == 2
    # Check audit
    audit_path = state_dir / "reading_audit.jsonl"
    assert audit_path.exists()


def test_step_updates_candidates_from_opinions(tmp_path):
    conn = sqlite3.connect(":memory:")
    intr = Interests()
    opinions = {
        "menschheit": {"sicherheit": 0.3, "haltung": "..."},
        "ich_selbst": {"sicherheit": 0.8, "haltung": "..."},
    }
    facts = {"narrative_regime": "drifting", "narrative_miss": True}
    intr.step(
        conn_w=conn,
        llm=lambda s, p: '["proposed topic"]',
        fetch=lambda q, n: [],
        opinions=opinions,
        facts=facts,
        state_dir=str(tmp_path / "state"),
        now=time.time(),
    )
    assert "human society and AI" in intr.topics  # menschheit, sicherheit 0.3 -> English topic
    assert "machine self-models" not in intr.topics  # ich_selbst, sicherheit >= 0.5
    assert any("self modelling" in t for t in intr.topics)
    assert any("narrative surprise" in t for t in intr.topics)


def test_weight_bounds(tmp_path):
    intr = Interests()
    intr.topics = {"t": 0.99}
    intr.last_read = {}
    conn = sqlite3.connect(":memory:")
    papers = [{"id": "http://arxiv.org/abs/2301.00001", "title": "T", "summary": "A"}]
    res = intr.step(
        conn_w=conn,
        llm=lambda s, p: "s",
        fetch=lambda q, n: papers,
        opinions={},
        facts={},
        state_dir=str(tmp_path / "state"),
        now=time.time(),
    )
    assert intr.topics["t"] <= 1.0


def test_determinism_same_seed():
    # Interests has no internal RNG; determinism comes from injected callables
    pass


if __name__ == "__main__":
    pytest.main([__file__, "-v"])


def test_foreign_opinion_subjects_are_not_search_topics(tmp_path):
    intr = Interests()
    intr.step(conn_w=sqlite3.connect(":memory:"), llm=lambda s, p: "[]", fetch=lambda q, n: [],
              opinions={"youtuber drachenlord": {"sicherheit": 0.2}, "die_welt": {"sicherheit": 0.2}},
              facts={}, state_dir=str(tmp_path / "s"), now=time.time())
    assert "youtuber drachenlord" not in intr.topics and "world models" in intr.topics
