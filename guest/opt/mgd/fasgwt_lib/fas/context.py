"""Optional observation-only projection onto the codebook's 27 concept axes."""
from collections import defaultdict
from math import log2
from .language import CONCEPTS, FASError


def activation(evidence):
    """Combine nonnegative integer votes. Each (concept, source) identifies one contribution."""
    weights, seen = defaultdict(int), set()
    for row in evidence:
        if type(row) is not dict or row.keys() != {"concept", "weight", "source"}:
            raise FASError("Kontextbeleg benötigt concept, weight und source.")
        name, weight, source = row["concept"], row["weight"], row["source"]
        if (type(name) is not str or name not in CONCEPTS or type(weight) is not int or not 0 < weight <= 1000
                or type(source) is not str or not 0 < len(source) <= 96):
            raise FASError("Ungültiger Kontextbeleg.")
        key = (name, source)
        if key in seen:
            raise FASError("Doppelter Beleg für dasselbe Konzept und dieselbe Quelle.")
        seen.add(key)
        weights[name] += weight
    total = sum(weights.values())
    active = [{"concept": k, "weight": w, "total": total,
               "sources": sorted(src for name, src in seen if name == k)}
              for k, w in sorted(weights.items(), key=lambda x: (-x[1], CONCEPTS.index(x[0])))]
    entropy = -sum((x["weight"] / total) * log2(x["weight"] / total) for x in active)
    return {"active": active, "entropy_bits": entropy if active else 0.0,
            "normalized_entropy": entropy / log2(len(CONCEPTS)) if active else 0.0}
