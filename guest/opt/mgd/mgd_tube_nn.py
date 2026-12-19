#!/usr/bin/env python3
"""
Small pure-Python online neural ranker for EntityTube.
Stdlib only, no network, no numpy.
"""

import os
import json
import math
import random
import threading
import hashlib
from typing import List, Dict, Any, Optional, Tuple


HASH_BUCKETS = 2048  # 2^16
HIDDEN_UNITS = 16
LEARNING_RATE = 0.05
SAVE_EVERY = 25
REPLAY_CAP = 2000
BLEND_SCALE = 400
WEIGHTS_FILE = "weights.json"
CHECKPOINT_FILE = "weights.checkpoint.json"
REPLAY_FILE = "replay.jsonl"
VERSION = 1


def _hash_text(text: str, seed: int = 0) -> int:
    h = hashlib.md5((str(seed) + text).encode()).hexdigest()
    return int(h, 16) % HASH_BUCKETS


def _word_overlap(a: str, b: str) -> float:
    wa = set(a.lower().split())
    wb = set(b.lower().split())
    if not wa or not wb:
        return 0.0
    inter = len(wa & wb)
    denom = math.sqrt(len(wa) * len(wb))
    return inter / denom if denom else 0.0


def _char_trigrams(text: str) -> set:
    t = text.lower()
    return {t[i:i+3] for i in range(len(t) - 2)}


def _jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def _one_hot(index: int, size: int) -> List[float]:
    v = [0.0] * size
    if 0 <= index < size:
        v[index] = 1.0
    return v


def _sigmoid(x: float) -> float:
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    else:
        ex = math.exp(x)
        return ex / (1.0 + ex)


def _tanh(x: float) -> float:
    return math.tanh(x)


def _softmax(vals: List[float]) -> List[float]:
    m = max(vals) if vals else 0.0
    exps = [math.exp(v - m) for v in vals]
    s = sum(exps)
    return [e / s for e in exps] if s else [1.0 / len(vals)] * len(vals)


def _clip(v: float, lo: float = -1e6, hi: float = 1e6) -> float:
    return max(lo, min(hi, v))


def _has_nan_inf(arr: List[float]) -> bool:
    for x in arr:
        if not math.isfinite(x):
            return True
    return False


class Ranker:
    def __init__(self, dir_path: str, seed: int = 1):
        self.dir = dir_path
        self.seed = seed
        self.nn_dir = os.path.join(dir_path, "nn")
        os.makedirs(self.nn_dir, exist_ok=True)
        self.lock = threading.Lock()
        self.rng = random.Random(seed)

        # Embedding tables: query_emb[HASH_BUCKETS][32], item_emb[HASH_BUCKETS][32]
        # Stored as flat lists for simplicity
        self.query_emb = [[0.0] * 32 for _ in range(HASH_BUCKETS)]
        self.item_emb = [[0.0] * 32 for _ in range(HASH_BUCKETS)]

        # MLP: input_dim ~ 24+64=88 -> hidden 16 -> output 1
        # Weights: W1[88][16], b1[16], W2[16], b2
        self.W1 = [[self.rng.uniform(-0.01, 0.01) for _ in range(HIDDEN_UNITS)] for _ in range(88)]
        self.b1 = [0.0] * HIDDEN_UNITS
        self.W2 = [self.rng.uniform(-0.01, 0.01) for _ in range(HIDDEN_UNITS)]
        self.b2 = 0.0

        self.samples = 0
        self.replay_buffer: List[Dict] = []
        self._load_weights()
        self._load_replay()

    def _feature_vector(self, query: str, item: Dict, ctx: Dict) -> List[float]:
        """Extract ~24 features + 64 embedding dims = ~88 total."""
        feats = []

        # 1. Hashed word overlap query/title
        title = item.get("title", "")
        feats.append(_word_overlap(query, title))

        # 2. Hashed word overlap query/channel
        channel = item.get("channel", "")
        feats.append(_word_overlap(query, channel))

        # 3. Char-trigram Jaccard query/title
        feats.append(_jaccard(_char_trigrams(query), _char_trigrams(title)))

        # 4. Char-trigram Jaccard query/channel
        feats.append(_jaccard(_char_trigrams(query), _char_trigrams(channel)))

        # 5. Language match (1 if same, 0 otherwise)
        qlang = ctx.get("query_lang", "").lower()
        ilang = item.get("lang", "").lower()
        feats.append(1.0 if qlang and ilang and qlang == ilang else 0.0)

        # 6. Source one-hot prior (simplified: hash source to 8 buckets)
        source = item.get("source", "youtube")
        source_idx = _hash_text(source, 42) % 8
        feats.extend(_one_hot(source_idx, 8))

        # 7. Kind one-hot (video, live, film, tv -> 4)
        kind = item.get("kind", "video")
        kind_idx = {"video": 0, "live": 1, "film": 2, "tv": 3}.get(kind, 0)
        feats.extend(_one_hot(kind_idx, 4))

        # 8. Duration band (short<4m, med<20m, long<60m, vlong>=60m -> 4)
        dur = item.get("duration", 0) or 0
        if dur < 240:
            dur_idx = 0
        elif dur < 1200:
            dur_idx = 1
        elif dur < 3600:
            dur_idx = 2
        else:
            dur_idx = 3
        feats.extend(_one_hot(dur_idx, 4))

        # 9. Recency (log hours since upload, capped)
        upload_ts = item.get("upload_date", 0) or 0
        now = ctx.get("now", 0) or 0
        if upload_ts and now:
            hours = max(1, (now - upload_ts) / 3600)
            feats.append(_clip(math.log10(hours) / 4.0))  # ~0-1 for up to 10k hours
        else:
            feats.append(0.5)

        # 10. Subscribed channel (1 if subscribed)
        subscribed = ctx.get("subscribed_channels", set())
        feats.append(1.0 if channel in subscribed else 0.0)

        # 11. Connector rank 1/(1+r)
        conn_rank = item.get("connector_rank", 0)
        feats.append(1.0 / (1.0 + conn_rank) if conn_rank >= 0 else 0.5)

        # 12. Previously watched channel (1 if in history)
        watched = ctx.get("watched_channels", set())
        feats.append(1.0 if channel in watched else 0.0)

        # 13. View count log (normalized)
        views = item.get("views", 0) or 0
        feats.append(_clip(math.log10(max(1, views)) / 8.0))

        # 14. Query length (normalized)
        feats.append(_clip(len(query.split()) / 10.0))

        # 15. Title length (normalized)
        feats.append(_clip(len(title.split()) / 20.0))

        # Embedding features: query embedding (32) + item embedding (32)
        q_hash = _hash_text(query, self.seed)
        i_hash = _hash_text(title + "|" + channel, self.seed)
        feats.extend(self.query_emb[q_hash])
        feats.extend(self.item_emb[i_hash])

        return feats

    def _forward(self, x: List[float]) -> float:
        # Hidden layer
        h = [0.0] * HIDDEN_UNITS
        for j in range(HIDDEN_UNITS):
            s = self.b1[j]
            for i, xi in enumerate(x):
                if xi != 0.0:
                    s += xi * self.W1[i][j]
            h[j] = _tanh(_clip(s))
        # Output
        out = self.b2
        for j, hj in enumerate(h):
            out += hj * self.W2[j]
        return _clip(out)

    def score(self, query: str, items: List[Dict], ctx: Dict) -> List[float]:
        scores = []
        for item in items:
            feats = self._feature_vector(query, item, ctx)
            s = self._forward(feats)
            scores.append(s)
        return scores

    def learn(self, slate: List[Dict], rewards: List[float], *, replay: bool = True) -> None:
        """Softmax policy gradient (REINFORCE) with baseline = mean reward."""
        if not slate or len(slate) != len(rewards):
            return

        baseline = sum(rewards) / len(rewards)
        advantages = [r - baseline for r in rewards]

        # Softmax over scores
        scores = [item.get("_nn_score", 0.0) for item in slate]
        probs = _softmax(scores)

        # Gradient: dL/dW = advantage * (one_hot - probs) * dscore/dW
        # We approximate by updating each item's features weighted by (advantage * (1 - prob)) for chosen, (-advantage * prob) for others
        # Simplified: for each item, scale gradient by advantage * (indicator - prob)
        for idx, (item, adv) in enumerate(zip(slate, advantages)):
            feats = item.get("_nn_feats")
            if feats is None:
                continue
            scale = adv * (1.0 - probs[idx]) if adv > 0 else adv * (-probs[idx])
            lr = LEARNING_RATE * scale

            # Backprop through MLP
            # Hidden activations
            h = [0.0] * HIDDEN_UNITS
            for j in range(HIDDEN_UNITS):
                s = self.b1[j]
                for i, xi in enumerate(feats):
                    if xi != 0.0:
                        s += xi * self.W1[i][j]
                h[j] = _tanh(_clip(s))

            # Output gradient
            d_out = 1.0

            # W2, b2 gradients
            for j in range(HIDDEN_UNITS):
                grad = lr * h[j] * d_out
                self.W2[j] = _clip(self.W2[j] + grad)
            self.b2 = _clip(self.b2 + lr * d_out)

            # Hidden layer gradients
            for j in range(HIDDEN_UNITS):
                dh = lr * self.W2[j] * d_out * (1.0 - h[j] * h[j])  # tanh derivative
                self.b1[j] = _clip(self.b1[j] + dh)
                for i, xi in enumerate(feats):
                    if xi != 0.0:
                        grad = dh * xi
                        self.W1[i][j] = _clip(self.W1[i][j] + grad)

            # Embedding gradients (query_emb and item_emb)
            q_hash = _hash_text(slate[0].get("query", ""), self.seed)  # query same for all
            title = item.get("title", "")
            channel = item.get("channel", "")
            i_hash = _hash_text(title + "|" + channel, self.seed)

            # Last 64 features are embeddings
            emb_start = len(feats) - 64
            for k in range(32):
                xi = feats[emb_start + k]
                if xi != 0.0:
                    grad = dh * xi  # simplified: use last hidden grad
                    self.query_emb[q_hash][k] = _clip(self.query_emb[q_hash][k] + grad)
            for k in range(32):
                xi = feats[emb_start + 32 + k]
                if xi != 0.0:
                    grad = dh * xi
                    self.item_emb[i_hash][k] = _clip(self.item_emb[i_hash][k] + grad)

        # Store replay sample and trigger periodic flush (only for online learning, not replay training)
        if replay:
            with self.lock:
                sample = {
                    "slate": [
                        {
                            "query": item.get("query", ""),
                            "title": item.get("title", ""),
                            "channel": item.get("channel", ""),
                            "source": item.get("source", ""),
                            "kind": item.get("kind", ""),
                            "duration": item.get("duration", 0),
                            "lang": item.get("lang", ""),
                            "connector_rank": item.get("connector_rank", 0),
                            "views": item.get("views", 0),
                            "upload_date": item.get("upload_date", 0),
                            "reward": rewards[i],
                        }
                        for i, item in enumerate(slate)
                    ],
                    "ctx": {
                        "query_lang": slate[0].get("query_lang", "") if slate else "",
                        "subscribed_channels": list(slate[0].get("subscribed_channels", [])) if slate else [],
                        "watched_channels": list(slate[0].get("watched_channels", [])) if slate else [],
                    },
                }
                self.replay_buffer.append(sample)
                if len(self.replay_buffer) > REPLAY_CAP:
                    self.replay_buffer = self.replay_buffer[-REPLAY_CAP:]
                self.samples += len(slate)
                self._dirty = getattr(self, "_dirty", 0) + 1
                if self._dirty >= SAVE_EVERY:
                    self._flush_locked()
        else:
            with self.lock:
                self.samples += len(slate)

    def _flush_locked(self) -> None:
        self._dirty = 0
        self._save_replay()
        self._save_weights()

    def flush(self) -> None:
        with self.lock:
            self._flush_locked()

    def train(self, epochs: int = 1) -> None:
        """Replay training on buffer."""
        if not self.replay_buffer:
            return
        for _ in range(epochs):
            for sample in self.replay_buffer:
                # Reconstruct slate and rewards
                slate = []
                rewards = []
                for s in sample["slate"]:
                    item = {
                        "query": s["query"],
                        "title": s["title"],
                        "channel": s["channel"],
                        "source": s["source"],
                        "kind": s["kind"],
                        "duration": s["duration"],
                        "lang": s["lang"],
                        "connector_rank": s["connector_rank"],
                        "views": s["views"],
                        "upload_date": s["upload_date"],
                    }
                    slate.append(item)
                    rewards.append(s["reward"])
                if slate:
                    self.learn(slate, rewards, replay=False)
        self.flush()

    def status(self) -> Dict[str, Any]:
        blend = min(1.0, self.samples / BLEND_SCALE)
        return {
            "samples": self.samples,
            "ndcg": 0.0,  # Placeholder - would need eval set
            "baseline_ndcg": 0.0,
            "blend": blend,
            "version": VERSION,
        }

    def reset(self) -> None:
        with self.lock:
            self.query_emb = [[0.0] * 32 for _ in range(HASH_BUCKETS)]
            self.item_emb = [[0.0] * 32 for _ in range(HASH_BUCKETS)]
            self.W1 = [[self.rng.uniform(-0.01, 0.01) for _ in range(HIDDEN_UNITS)] for _ in range(88)]
            self.b1 = [0.0] * HIDDEN_UNITS
            self.W2 = [self.rng.uniform(-0.01, 0.01) for _ in range(HIDDEN_UNITS)]
            self.b2 = 0.0
            self.samples = 0
            self.replay_buffer = []
            self._save_weights()
            self._save_replay()

    def _weights_path(self) -> str:
        return os.path.join(self.nn_dir, WEIGHTS_FILE)

    def _checkpoint_path(self) -> str:
        return os.path.join(self.nn_dir, CHECKPOINT_FILE)

    def _replay_path(self) -> str:
        return os.path.join(self.nn_dir, REPLAY_FILE)

    def _atomic_write(self, path: str, data: Dict) -> None:
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f, separators=(",", ":"))
        os.replace(tmp, path)

    def _save_weights(self) -> None:
        # NaN/inf guard - only check MLP weights (embeddings are clipped during updates)
        for arr in [self.W2, self.b1]:
            if _has_nan_inf(arr):
                self._rollback()
                return
        for row in self.W1:
            if _has_nan_inf(row):
                self._rollback()
                return
        if not math.isfinite(self.b2):
            self._rollback()
            return

        data = {
            "version": VERSION,
            "seed": self.seed,
            "samples": self.samples,
            "W1": self.W1,
            "b1": self.b1,
            "W2": self.W2,
            "b2": self.b2,
            "query_emb": self.query_emb,
            "item_emb": self.item_emb,
        }
        self._atomic_write(self._weights_path(), data)
        # Also write checkpoint
        self._atomic_write(self._checkpoint_path(), data)

    def _load_weights(self) -> None:
        path = self._weights_path()
        if not os.path.exists(path):
            path = self._checkpoint_path()
        if not os.path.exists(path):
            return
        try:
            with open(path, "r") as f:
                data = json.load(f)
            if data.get("version") != VERSION:
                return
            self.seed = data.get("seed", self.seed)
            self.rng = random.Random(self.seed)
            self.samples = data.get("samples", 0)
            self.W1 = data.get("W1", self.W1)
            self.b1 = data.get("b1", self.b1)
            self.W2 = data.get("W2", self.W2)
            self.b2 = data.get("b2", self.b2)
            self.query_emb = data.get("query_emb", self.query_emb)
            self.item_emb = data.get("item_emb", self.item_emb)
        except Exception:
            pass

    def _save_replay(self) -> None:
        path = self._replay_path()
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            for sample in self.replay_buffer:
                f.write(json.dumps(sample, separators=(",", ":")) + "\n")
        os.replace(tmp, path)

    def _load_replay(self) -> None:
        path = self._replay_path()
        if not os.path.exists(path):
            return
        try:
            with open(path, "r") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        self.replay_buffer.append(json.loads(line))
            if len(self.replay_buffer) > REPLAY_CAP:
                self.replay_buffer = self.replay_buffer[-REPLAY_CAP:]
        except Exception:
            self.replay_buffer = []

    def _rollback(self) -> None:
        """Roll back to last good checkpoint."""
        path = self._checkpoint_path()
        if not os.path.exists(path):
            self.reset()
            return
        try:
            with open(path, "r") as f:
                data = json.load(f)
            self.W1 = data.get("W1", self.W1)
            self.b1 = data.get("b1", self.b1)
            self.W2 = data.get("W2", self.W2)
            self.b2 = data.get("b2", self.b2)
            self.query_emb = data.get("query_emb", self.query_emb)
            self.item_emb = data.get("item_emb", self.item_emb)
            self.samples = data.get("samples", 0)
        except Exception:
            self.reset()


def _make_item(title: str, channel: str = "ch", source: str = "youtube",
               kind: str = "video", duration: int = 600, lang: str = "en",
               connector_rank: int = 0, views: int = 1000, upload_date: int = 0,
               query: str = "", query_lang: str = "") -> Dict:
    return {
        "title": title,
        "channel": channel,
        "source": source,
        "kind": kind,
        "duration": duration,
        "lang": lang,
        "connector_rank": connector_rank,
        "views": views,
        "upload_date": upload_date,
        "query": query,
        "query_lang": query_lang,
    }


if __name__ == "__main__":
    # Quick sanity check
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        r = Ranker(td, seed=42)
        items = [
            _make_item("python tutorial", "codechan", query="python"),
            _make_item("javascript guide", "codechan", query="python"),
            _make_item("cooking recipe", "foodie", query="python"),
        ]
        ctx = {"now": 1700000000, "subscribed_channels": {"codechan"}, "watched_channels": set()}
        scores = r.score("python", items, ctx)
        print("Initial scores:", scores)
        # Learn: first item preferred
        for it in items:
            it["_nn_feats"] = r._feature_vector("python", it, ctx)
            it["_nn_score"] = r._forward(it["_nn_feats"])
        r.learn(items, [1.0, 0.0, -0.5])
        scores2 = r.score("python", items, ctx)
        print("After learn:", scores2)
        print("Status:", r.status())
        print("OK")