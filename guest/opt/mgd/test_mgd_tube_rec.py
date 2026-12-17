"""Contract tests for mgd_tube_rec (stdlib only)."""
import tempfile
import time

import mgd_tube_rec as R


def _mk_item(**kw):
    defaults = {
        "id": "youtube:abc123",
        "source": "youtube",
        "title": "Python tutorial for beginners",
        "channel": "CodeWithMe",
        "duration": 600,
        "lang": "en",
        "tags": ["python", "tutorial"],
        "kind": "video",
        "url": "https://youtube.com/watch?v=abc123",
        "upload_ts": time.time(),
    }
    defaults.update(kw)
    return defaults


def _mk_profile():
    return R.load_profile("/nonexistent")


def test_load_profile_creates_empty():
    with tempfile.TemporaryDirectory() as d:
        p = R.load_profile(d)
        assert p["term_weights"] == {}
        assert p["channel_affinity"] == {}
        assert p["source_affinity"] == {}
        assert p["preferred_langs"] == []
        assert p["events_count"] == 0


def test_save_and_load_profile():
    with tempfile.TemporaryDirectory() as d:
        p = _mk_profile()
        p["term_weights"]["python"] = 1.5
        p["channel_affinity"]["CodeWithMe"] = 2.0
        R.save_profile(d, p)
        p2 = R.load_profile(d)
        assert p2["term_weights"]["python"] == 1.5
        assert p2["channel_affinity"]["CodeWithMe"] == 2.0


def test_record_event_positive_updates_weights():
    p = _mk_profile()
    item = _mk_item(duration=300)  # medium band
    R.record_event(p, {"type": "like", "item": item, "ts": time.time()})
    assert "python" in p["term_weights"]
    assert "tutorial" in p["term_weights"]
    assert p["channel_affinity"]["CodeWithMe"] > 0
    assert p["source_affinity"]["youtube"] > 0
    assert "en" in p["preferred_langs"]
    assert p["preferred_duration_band"] == "medium"


def test_record_event_finish_strong_weight():
    p = _mk_profile()
    item = _mk_item()
    R.record_event(p, {"type": "finish", "item": item, "ts": time.time()})
    assert p["term_weights"]["python"] >= 1.0


def test_record_event_negative_adds_exclusions():
    p = _mk_profile()
    item = _mk_item(channel="BadChannel", source="bad_source")
    R.record_event(p, {"type": "dislike", "item": item, "ts": time.time()})
    assert "BadChannel" in p["excluded_channels"]
    assert "bad_source" in p["excluded_sources"]


def test_record_event_skip_within_10s():
    p = _mk_profile()
    item = _mk_item()
    R.record_event(p, {"type": "skip<10s", "item": item, "ts": time.time()})
    assert p["term_weights"]["python"] < 0


def test_record_event_decay():
    p = _mk_profile()
    item = _mk_item()
    old_ts = time.time() - 60 * 86400
    R.record_event(p, {"type": "like", "item": item, "ts": old_ts})
    weight_after = p["term_weights"]["python"]
    R.record_event(p, {"type": "like", "item": item, "ts": time.time()})
    assert p["term_weights"]["python"] > weight_after


def test_recommend_basic_scoring():
    p = _mk_profile()
    item = _mk_item()
    R.record_event(p, {"type": "like", "item": item, "ts": time.time()})
    candidates = [_mk_item(id="youtube:abc123"), _mk_item(id="youtube:def456", title="Java tutorial", channel="Other")]
    recs = R.recommend(p, candidates, n=5)
    assert len(recs) == 2
    assert recs[0]["id"] == "youtube:abc123"
    assert recs[0]["score"] > recs[1]["score"]
    assert "why" in recs[0]


def test_recommend_language_filter():
    p = _mk_profile()
    item = _mk_item(lang="en")
    R.record_event(p, {"type": "like", "item": item, "ts": time.time()})
    candidates = [_mk_item(id="1", lang="en"), _mk_item(id="2", lang="de")]
    recs = R.recommend(p, candidates, n=5, langs=("en",))
    assert all(r["id"] != "2" for r in recs)


def test_recommend_excludes_negative():
    p = _mk_profile()
    item = _mk_item(channel="BadChannel")
    R.record_event(p, {"type": "not-interested", "item": item, "ts": time.time()})
    candidates = [_mk_item(id="1", channel="BadChannel"), _mk_item(id="2", channel="GoodChannel")]
    recs = R.recommend(p, candidates, n=5)
    assert all(r["id"] != "1" for r in recs)


def test_candidate_queries():
    p = _mk_profile()
    items = [
        _mk_item(title="Python tutorial"),
        _mk_item(title="Python advanced"),
        _mk_item(title="Java basics"),
    ]
    for it in items:
        R.record_event(p, {"type": "like", "item": it, "ts": time.time()})
    queries = R.candidate_queries(p, k=3)
    assert "python" in queries
    assert len(queries) <= 3


def test_mmr_diversifies():
    items = [
        {"item": _mk_item(id="1", title="Python tutorial"), "score": 1.0, "why": ""},
        {"item": _mk_item(id="2", title="Python advanced"), "score": 0.9, "why": ""},
        {"item": _mk_item(id="3", title="Java basics"), "score": 0.8, "why": ""},
        {"item": _mk_item(id="4", title="Rust intro"), "score": 0.7, "why": ""},
    ]
    result = R.mmr(items, n=3, lam=0.7)
    assert len(result) == 3
    ids = [r["item"]["id"] for r in result]
    assert "3" in ids or "4" in ids


def test_mmr_lambda_zero_picks_diverse():
    items = [
        {"item": _mk_item(id="1", title="Python tutorial"), "score": 1.0, "why": ""},
        {"item": _mk_item(id="2", title="Python advanced"), "score": 0.9, "why": ""},
        {"item": _mk_item(id="3", title="Java basics"), "score": 0.5, "why": ""},
    ]
    result = R.mmr(items, n=2, lam=0.0)
    assert len(result) == 2
    ids = [r["item"]["id"] for r in result]
    assert "1" in ids and "3" in ids


def test_reset_clears_profile():
    p = _mk_profile()
    item = _mk_item()
    R.record_event(p, {"type": "like", "item": item, "ts": time.time()})
    R.reset(p)
    assert p["term_weights"] == {}
    assert p["channel_affinity"] == {}
    assert p["events_count"] == 0


def test_cold_start_exploration():
    p = _mk_profile()
    candidates = [_mk_item(id=str(i), title=f"Video {i}") for i in range(20)]
    recs = R.recommend(p, candidates, n=5, explore=0.2)
    assert len(recs) == 5


def test_recommend_with_nn_mock():
    p = _mk_profile()
    item = _mk_item()
    R.record_event(p, {"type": "like", "item": item, "ts": time.time()})
    candidates = [_mk_item(id="1"), _mk_item(id="2", title="Java stuff")]

    class MockNN:
        def score(self, query, items, ctx):
            return [0.5, 0.1]

    nn = MockNN()
    recs = R.recommend(p, candidates, n=5, nn=nn)
    assert len(recs) == 2
    assert recs[0]["score"] > recs[1]["score"]


def test_recommend_empty_candidates():
    p = _mk_profile()
    recs = R.recommend(p, [], n=5)
    assert recs == []


def test_duration_band():
    assert R._duration_band(30) == "short"
    assert R._duration_band(300) == "medium"
    assert R._duration_band(1800) == "long"
    assert R._duration_band(7200) == "very_long"


def test_tokenize_and_stem():
    tokens = R._tokenize("Python tutorials for beginners")
    assert "python" in tokens
    assert "tutorial" in tokens
    assert "beginner" in tokens


def test_cosine_similarity():
    v1 = {"python": 1.0, "tutorial": 0.5}
    v2 = {"python": 1.0, "guide": 0.5}
    sim = R._cosine(v1, v2)
    assert 0 < sim < 1
    assert R._cosine({}, v1) == 0.0
    assert R._cosine(v1, {}) == 0.0


def test_event_weights():
    assert R.EVENT_WEIGHTS["finish"] == 1.0
    assert R.EVENT_WEIGHTS["dislike"] == -1.0
    assert R.EVENT_WEIGHTS["skip<10s"] == -0.4


if __name__ == "__main__":
    import sys
    import pytest
    sys.exit(pytest.main([__file__, "-v"]))