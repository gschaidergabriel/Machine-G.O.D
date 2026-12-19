"""Learning recommender for EntityTube (stdlib only)."""
import json
import math
import os
import random
import re
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


STEM_CACHE: dict[str, str] = {}
STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for", "of", "with", "by",
    "from", "up", "down", "out", "off", "over", "under", "again", "further", "then", "once",
    "here", "there", "when", "where", "why", "how", "all", "each", "few", "more", "most",
    "other", "some", "such", "no", "nor", "not", "only", "own", "same", "so", "than", "too",
    "very", "s", "t", "can", "will", "just", "don", "should", "now", "d", "ll", "m", "o",
    "re", "ve", "y", "ain", "aren", "couldn", "didn", "doesn", "hadn", "hasn", "haven",
    "isn", "ma", "mightn", "mustn", "needn", "shan", "shouldn", "wasn", "weren", "won",
    "wouldn", "i", "me", "my", "myself", "we", "our", "ours", "ourselves", "you", "your",
    "yours", "yourself", "yourselves", "he", "him", "his", "himself", "she", "her", "hers",
    "herself", "it", "its", "itself", "they", "them", "their", "theirs", "themselves",
    "what", "which", "who", "whom", "this", "that", "these", "those", "am", "is", "are",
    "was", "were", "be", "been", "being", "have", "has", "had", "having", "do", "does",
    "did", "doing", "if", "into", "through", "during", "before", "after", "above", "below",
    "between", "both", "any", "because", "while", "until", "against", "among"
}


def _stem(word: str) -> str:
    if word in STEM_CACHE:
        return STEM_CACHE[word]
    w = word.lower()
    if len(w) <= 2:
        STEM_CACHE[word] = w
        return w
    for suffix in ("ing", "ed", "er", "est", "ly", "es", "s", "tion", "ment", "ness", "able", "ible"):
        if w.endswith(suffix) and len(w) > len(suffix) + 1:
            w = w[: -len(suffix)]
            break
    STEM_CACHE[word] = w
    return w


def _tokenize(text: str) -> list[str]:
    if not text:
        return []
    words = re.findall(r"[a-zA-Z0-9]+", text.lower())
    return [_stem(w) for w in words if w not in STOPWORDS and len(w) > 1]


def _cosine(vec1: dict[str, float], vec2: dict[str, float]) -> float:
    if not vec1 or not vec2:
        return 0.0
    dot = sum(v * vec2.get(k, 0.0) for k, v in vec1.items())
    norm1 = math.sqrt(sum(v * v for v in vec1.values()))
    norm2 = math.sqrt(sum(v * v for v in vec2.values()))
    if norm1 == 0 or norm2 == 0:
        return 0.0
    return dot / (norm1 * norm2)


def _decay_weight(ts: float, now: float, half_life: float = 30 * 86400) -> float:
    age = now - ts
    if age <= 0:
        return 1.0
    return 0.5 ** (age / half_life)


EVENT_WEIGHTS = {
    "finish": 1.0,
    "watch>60%": 0.7,
    "like": 1.0,
    "save": 0.8,
    "subscribe": 1.2,
    "search-click": 0.3,
    "dislike": -1.0,
    "not-interested": -1.0,
    "skip<10s": -0.4,
    "play": 0.1,
}


def load_profile(dir: str | Path) -> dict[str, Any]:
    path = Path(dir) / "profile.json"
    if not path.exists():
        return _empty_profile()
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return _ensure_profile_structure(data)
    except Exception:
        return _empty_profile()


def _empty_profile() -> dict[str, Any]:
    return {
        "term_weights": {},
        "channel_affinity": {},
        "source_affinity": {},
        "preferred_langs": [],
        "preferred_duration_band": None,
        "excluded_channels": [],
        "excluded_sources": [],
        "events_count": 0,
        "last_updated": time.time(),
        "version": 1,
    }


def _ensure_profile_structure(p: dict) -> dict[str, Any]:
    defaults = _empty_profile()
    for k, v in defaults.items():
        p.setdefault(k, v)
    return p


def save_profile(dir: str | Path, p: dict[str, Any]) -> None:
    path = Path(dir) / "profile.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(p, f, separators=(",", ":"))
    tmp.replace(path)


def record_event(p: dict[str, Any], event: dict[str, Any]) -> None:
    now = event.get("ts", time.time())
    etype = event.get("type", "")
    weight = EVENT_WEIGHTS.get(etype, 0.0)
    if weight == 0.0:
        return

    item = event.get("item", {})
    channel = item.get("channel", "")
    source = item.get("source", "")
    lang = item.get("lang", "")
    duration = item.get("duration", 0)
    tags = item.get("tags", [])
    title = item.get("title", "")
    kind = item.get("kind", "")

    decay = _decay_weight(now, p.get("last_updated", now))
    for k in ("term_weights", "channel_affinity", "source_affinity"):
        if k in p:
            for kk in p[k]:
                p[k][kk] *= decay

    for term in _tokenize(title):
        p["term_weights"][term] = p["term_weights"].get(term, 0.0) + weight
    for tag in tags:
        p["term_weights"][tag] = p["term_weights"].get(tag, 0.0) + weight * 0.5
    if channel:
        p["channel_affinity"][channel] = p["channel_affinity"].get(channel, 0.0) + weight
    if source:
        p["source_affinity"][source] = p["source_affinity"].get(source, 0.0) + weight
    if weight > 0:
        if lang and lang not in p["preferred_langs"]:
            p["preferred_langs"].append(lang)
        if duration:
            band = _duration_band(duration)
            p["preferred_duration_band"] = band
    else:
        if channel:
            p["excluded_channels"] = list(set(p["excluded_channels"] + [channel]))
        if source:
            p["excluded_sources"] = list(set(p["excluded_sources"] + [source]))

    p["events_count"] += 1
    p["last_updated"] = now


def _duration_band(seconds: int) -> str:
    if seconds < 60:
        return "short"
    elif seconds < 600:
        return "medium"
    elif seconds < 3600:
        return "long"
    return "very_long"


def _item_vector(item: dict[str, Any]) -> dict[str, float]:
    vec = {}
    for term in _tokenize(item.get("title", "")):
        vec[term] = vec.get(term, 0.0) + 1.0
    for tag in item.get("tags", []):
        vec[tag] = vec.get(tag, 0.0) + 0.5
    if item.get("channel"):
        vec[f"channel:{item['channel']}"] = 1.0
    if item.get("source"):
        vec[f"source:{item['source']}"] = 0.5
    if item.get("lang"):
        vec[f"lang:{item['lang']}"] = 0.5
    if item.get("kind"):
        vec[f"kind:{item['kind']}"] = 0.5
    band = _duration_band(item.get("duration", 0))
    if band:
        vec[f"band:{band}"] = 0.3
    return vec


def _score_item(p: dict[str, Any], item: dict[str, Any], now: float, nn: Any = None) -> tuple[float, list[str]]:
    reasons = []
    item_vec = _item_vector(item)

    profile_vec = p.get("term_weights", {})
    base_score = _cosine(profile_vec, item_vec)

    ch_aff = p.get("channel_affinity", {}).get(item.get("channel", ""), 0.0)
    src_aff = p.get("source_affinity", {}).get(item.get("source", ""), 0.0)
    affinity_boost = (ch_aff + src_aff) * 0.1

    recency = item.get("upload_ts", 0)
    if recency:
        age_days = (now - recency) / 86400
        recency_boost = max(0.0, 1.0 - age_days / 30.0) * 0.2
    else:
        recency_boost = 0.0

    lang_boost = 0.0
    if item.get("lang") in p.get("preferred_langs", []):
        lang_boost = 0.3

    dur_boost = 0.0
    if p.get("preferred_duration_band") == _duration_band(item.get("duration", 0)):
        dur_boost = 0.1

    excluded_ch = item.get("channel", "") in p.get("excluded_channels", [])
    excluded_src = item.get("source", "") in p.get("excluded_sources", [])
    if excluded_ch or excluded_src:
        return -1.0, ["excluded"]

    nn_score = 0.0
    if nn and hasattr(nn, "score"):
        try:
            query = " ".join(sorted(profile_vec, key=profile_vec.get, reverse=True)[:10])
            nn_scores = nn.score(query, [item], {})
            if nn_scores:
                nn_score = nn_scores[0] * 0.5
        except Exception:
            pass

    score = base_score + affinity_boost + recency_boost + lang_boost + dur_boost + nn_score

    if base_score > 0.1:
        reasons.append("matches your interests")
    if ch_aff > 0.5:
        reasons.append(f"channel you watched: {item.get('channel')}")
    if src_aff > 0.3:
        reasons.append(f"source: {item.get('source')}")
    if lang_boost > 0:
        reasons.append(f"language: {item.get('lang')}")
    if nn_score > 0:
        reasons.append("model prediction")

    if not reasons:
        reasons.append("exploration")

    return score, reasons


def recommend(
    p: dict[str, Any],
    candidates: list[dict[str, Any]],
    n: int = 24,
    langs: tuple[str, ...] = (),
    now: float | None = None,
    explore: float = 0.15,
    nn: Any = None,
) -> list[dict[str, Any]]:
    if now is None:
        now = time.time()

    filtered = []
    for item in candidates:
        if langs and item.get("lang") not in langs:
            continue
        score, reasons = _score_item(p, item, now, nn)
        if score < 0:
            continue
        filtered.append({"item": item, "score": score, "why": "; ".join(reasons)})

    if not filtered:
        return []

    filtered.sort(key=lambda x: x["score"], reverse=True)

    k_explore = max(1, int(len(filtered) * explore))
    explore_items = filtered[-k_explore:] if k_explore < len(filtered) else []
    exploit_items = filtered[:-k_explore] if k_explore < len(filtered) else filtered

    result = exploit_items[:n]
    if len(result) < n and explore_items:
        random.shuffle(explore_items)
        result.extend(explore_items[: n - len(result)])

    result = mmr(result, n, lam=0.7)

    return [{"id": r["item"]["id"], "score": r["score"], "why": r["why"]} for r in result]


def candidate_queries(p: dict[str, Any], k: int = 6) -> list[str]:
    term_weights = p.get("term_weights", {})
    if not term_weights:
        return []
    top_terms = sorted(term_weights.items(), key=lambda x: x[1], reverse=True)[:k]
    return [t for t, _ in top_terms]


def mmr(items: list[dict[str, Any]], n: int, lam: float = 0.7) -> list[dict[str, Any]]:
    if not items or n <= 0:
        return []
    if len(items) <= n:
        return items

    selected = []
    remaining = items[:]

    first = max(remaining, key=lambda x: x["score"])
    selected.append(first)
    remaining.remove(first)

    while len(selected) < n and remaining:
        best_score = -1.0
        best_idx = -1
        for i, cand in enumerate(remaining):
            max_sim = 0.0
            for sel in selected:
                sim = _cosine(_item_vector(cand["item"]), _item_vector(sel["item"]))
                max_sim = max(max_sim, sim)
            mmr_score = lam * cand["score"] - (1 - lam) * max_sim
            if mmr_score > best_score:
                best_score = mmr_score
                best_idx = i
        if best_idx >= 0:
            selected.append(remaining.pop(best_idx))
        else:
            break

    return selected


def reset(p: dict[str, Any]) -> None:
    p.clear()
    p.update(_empty_profile())