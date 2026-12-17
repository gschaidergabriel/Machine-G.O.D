#!/usr/bin/env python3
"""Hyperposition field of the FRANKENSTEIN EEA v1.0 spec (11.4): a weighted semantic activation field over memories. Items keep their reference, individual activation,
provenance and uncertainty; the superposition z = sum w_i m_i exists but NEVER replaces the items; pairwise and higher-order interaction candidates are exposed.
Weights w_i = softmax(q_i + mu_i.x). Stdlib only. Tests: test_mgd_eea_hyper.py."""
import itertools, math
from mgd_eea_math import affect_weights, ct_decay


def _cos(a, b):
    na, nb = math.sqrt(sum(v * v for v in a)), math.sqrt(sum(v * v for v in b))
    return sum(p * r for p, r in zip(a, b)) / (na * nb) if na and nb else 0.0


class Field:
    def __init__(self):
        self.items = []

    def add(self, ref, vec, act=1.0, prov="", unc=0.5):
        self.items.append({"ref": ref, "vec": list(vec), "act": act, "prov": prov, "unc": unc})

    def _w(self, q, mu, x):
        return affect_weights(q, mu, x)

    def top(self, k, q, mu, x):
        w = self._w(q, mu, x)
        rows = [dict(i, w=wi) for i, wi in zip(self.items, w)]
        return sorted(rows, key=lambda r: -r["w"])[:k]

    def z(self, q, mu, x):
        w = self._w(q, mu, x)
        return [sum(wi * i["vec"][d] for wi, i in zip(w, self.items)) for d in range(len(self.items[0]["vec"]))] if self.items else []

    def pairs(self, k, q, mu, x):
        w = self._w(q, mu, x)
        out = [{"refs": (a["ref"], b["ref"]), "score": wa * wb * a["act"] * b["act"] * max(0.0, _cos(a["vec"], b["vec"]))}
               for (a, wa), (b, wb) in itertools.combinations(list(zip(self.items, w)), 2)]
        return sorted(out, key=lambda r: -r["score"])[:k]

    def triples(self, k, q, mu, x):
        w = self._w(q, mu, x)
        out = []
        for (a, wa), (b, wb), (c, wc) in itertools.combinations(list(zip(self.items, w)), 3):
            cs = (_cos(a["vec"], b["vec"]) + _cos(a["vec"], c["vec"]) + _cos(b["vec"], c["vec"])) / 3
            out.append({"refs": (a["ref"], b["ref"], c["ref"]), "score": wa * wb * wc * a["act"] * b["act"] * c["act"] * max(0.0, cs)})
        return sorted(out, key=lambda r: -r["score"])[:k]

    def decay(self, dt, factor=0.9, cycle_s=21600.0):
        for i in self.items:
            i["act"] = ct_decay(i["act"], factor, cycle_s, dt)
            i["unc"] = min(1.0, i["unc"] + 0.01 * dt / cycle_s)
