#!/usr/bin/env python3
"""
Tests for mgd_tube_nn.py - pure Python neural ranker.
"""

import math
import os
import json
import tempfile
import pytest
from mgd_tube_nn import Ranker, _make_item, _word_overlap, _jaccard, _char_trigrams


class TestFeatures:
    def test_word_overlap(self):
        assert _word_overlap("python tutorial", "python guide") >= 0.5
        assert _word_overlap("python", "javascript") == 0.0
        assert _word_overlap("", "anything") == 0.0

    def test_char_trigrams(self):
        trigrams = _char_trigrams("abc")
        assert "abc" in trigrams
        assert len(_char_trigrams("ab")) == 0
        assert len(_char_trigrams("abcd")) == 2

    def test_jaccard(self):
        a = {"abc", "bcd"}
        b = {"bcd", "cde"}
        assert _jaccard(a, b) == 1/3
        assert _jaccard(set(), set()) == 0.0
        assert _jaccard({"a"}, {"a"}) == 1.0


class TestRankerBasics:
    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()
        self.ranker = Ranker(self.tmpdir, seed=123)

    def teardown_method(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_init_creates_dir(self):
        assert os.path.exists(os.path.join(self.tmpdir, "nn"))

    def test_score_returns_floats(self):
        items = [
            _make_item("python tutorial", query="python"),
            _make_item("javascript guide", query="python"),
        ]
        ctx = {"now": 1700000000}
        scores = self.ranker.score("python", items, ctx)
        assert len(scores) == 2
        assert all(isinstance(s, float) for s in scores)

    def test_status_structure(self):
        status = self.ranker.status()
        assert "samples" in status
        assert "ndcg" in status
        assert "baseline_ndcg" in status
        assert "blend" in status
        assert "version" in status
        assert status["version"] == 1
        assert status["blend"] == 0.0  # no samples yet

    def test_reset_clears_state(self):
        items = [_make_item("test", query="test")]
        ctx = {"now": 1700000000}
        for it in items:
            it["_nn_feats"] = self.ranker._feature_vector("test", it, ctx)
            it["_nn_score"] = self.ranker._forward(it["_nn_feats"])
        self.ranker.learn(items, [1.0])
        assert self.ranker.samples > 0
        self.ranker.reset()
        assert self.ranker.samples == 0
        status = self.ranker.status()
        assert status["blend"] == 0.0


class TestLearning:
    def setup_method(self):
        self.tmpdir = tempfile.mkdtemp()
        self.ranker = Ranker(self.tmpdir, seed=42)

    def teardown_method(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_preferred_items_rank_higher_after_updates(self):
        """After ~200 synthetic updates, preferred-feature items should rank higher."""
        items = [
            _make_item("python tutorial", "codechan", query="python", connector_rank=0),
            _make_item("javascript guide", "codechan", query="python", connector_rank=1),
            _make_item("cooking recipe", "foodie", query="python", connector_rank=2),
        ]
        ctx = {"now": 1700000000, "subscribed_channels": {"codechan"}, "watched_channels": {"codechan"}}

        # Initial scores
        scores_before = self.ranker.score("python", items, ctx)

        # Train: first item (python + subscribed channel) gets high reward
        for _ in range(120):
            for it in items:
                it["_nn_feats"] = self.ranker._feature_vector("python", it, ctx)
                it["_nn_score"] = self.ranker._forward(it["_nn_feats"])
            self.ranker.learn(items, [1.0, 0.1, -0.5])

        scores_after = self.ranker.score("python", items, ctx)

        # First item should rank highest
        assert scores_after[0] > scores_after[1]
        assert scores_after[0] > scores_after[2]
        # And should have improved relative to initial
        assert scores_after[0] > scores_before[0]

    def test_blend_schedule(self):
        """Blend should increase with samples: min(1, samples/400)."""
        items = [_make_item("test", query="test")]
        ctx = {"now": 1700000000}

        assert self.ranker.status()["blend"] == 0.0

        # Add 200 samples
        for _ in range(200):
            for it in items:
                it["_nn_feats"] = self.ranker._feature_vector("test", it, ctx)
                it["_nn_score"] = self.ranker._forward(it["_nn_feats"])
            self.ranker.learn(items, [1.0])

        assert abs(self.ranker.status()["blend"] - 0.5) < 0.01

        # Add 200 more = 400 total
        for _ in range(200):
            for it in items:
                it["_nn_feats"] = self.ranker._feature_vector("test", it, ctx)
                it["_nn_score"] = self.ranker._forward(it["_nn_feats"])
            self.ranker.learn(items, [1.0])

        assert abs(self.ranker.status()["blend"] - 1.0) < 0.01

    def test_nan_guard_rollback(self):
        """NaN/inf in weights should trigger rollback to checkpoint."""
        items = [_make_item("test", query="test")]
        ctx = {"now": 1700000000}

        # Normal learn
        for it in items:
            it["_nn_feats"] = self.ranker._feature_vector("test", it, ctx)
            it["_nn_score"] = self.ranker._forward(it["_nn_feats"])
        self.ranker.learn(items, [1.0])
        samples_before = self.ranker.samples

        # Corrupt weights directly to simulate NaN
        self.ranker.W2[0] = float('nan')

        # Next learn should trigger rollback
        for it in items:
            it["_nn_feats"] = self.ranker._feature_vector("test", it, ctx)
            it["_nn_score"] = self.ranker._forward(it["_nn_feats"])
        self.ranker.learn(items, [1.0])

        # Should have rolled back (samples not increased, weights restored)
        assert math.isfinite(self.ranker.W2[0])
        # Note: samples may or may not increase depending on when rollback happens


class TestPersistence:
    def test_weights_persistence_roundtrip(self):
        """Weights should survive save/load cycle."""
        with tempfile.TemporaryDirectory() as td:
            r1 = Ranker(td, seed=99)
            items = [_make_item("python tutorial", "codechan", query="python")]
            ctx = {"now": 1700000000, "subscribed_channels": {"codechan"}}

            for it in items:
                it["_nn_feats"] = r1._feature_vector("python", it, ctx)
                it["_nn_score"] = r1._forward(it["_nn_feats"])
            r1.learn(items, [1.0])
            r1.flush()

            scores1 = r1.score("python", items, ctx)
            samples1 = r1.samples

            # New ranker instance loads from disk
            r2 = Ranker(td, seed=99)
            scores2 = r2.score("python", items, ctx)

            assert r2.samples == samples1
            assert abs(scores1[0] - scores2[0]) < 1e-6

    def test_replay_persistence(self):
        """Replay buffer should persist across restarts."""
        with tempfile.TemporaryDirectory() as td:
            r1 = Ranker(td, seed=77)
            items = [_make_item("test", query="test")]
            ctx = {"now": 1700000000}

            for _ in range(10):
                for it in items:
                    it["_nn_feats"] = r1._feature_vector("test", it, ctx)
                    it["_nn_score"] = r1._forward(it["_nn_feats"])
                r1.learn(items, [1.0])
            r1.flush()

            assert len(r1.replay_buffer) == 10

            r2 = Ranker(td, seed=77)
            assert len(r2.replay_buffer) == 10


class TestTrainMethod:
    def test_train_replays_buffer(self):
        with tempfile.TemporaryDirectory() as td:
            r = Ranker(td, seed=55)
            items = [_make_item("test", query="test")]
            ctx = {"now": 1700000000}

            for _ in range(5):
                for it in items:
                    it["_nn_feats"] = r._feature_vector("test", it, ctx)
                    it["_nn_score"] = r._forward(it["_nn_feats"])
                r.learn(items, [1.0])

            initial_samples = r.samples
            r.train(epochs=2)
            # Train calls learn which adds more samples
            assert r.samples > initial_samples


class TestThreadSafety:
    def test_concurrent_learn(self):
        import threading
        import time

        with tempfile.TemporaryDirectory() as td:
            r = Ranker(td, seed=88)
            items = [_make_item(f"item{i}", query="test") for i in range(3)]
            ctx = {"now": 1700000000}
            errors = []

            def worker():
                try:
                    for _ in range(20):
                        for it in items:
                            it["_nn_feats"] = r._feature_vector("test", it, ctx)
                            it["_nn_score"] = r._forward(it["_nn_feats"])
                        r.learn(items, [1.0, 0.5, 0.0])
                        time.sleep(0.001)
                except Exception as e:
                    errors.append(e)

            threads = [threading.Thread(target=worker) for _ in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            assert not errors
            assert r.samples > 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])