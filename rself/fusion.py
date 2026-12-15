"""Fixed, deterministic evidence fusion per person ("lenses stacked"). No model calls; the rules below never self-modify.
Reads trait rows (gender/language/dialect/...) + memory priors, writes ONLY the staging-level table `lens`.
Promotion into the world model stays in reflect.py."""
import math, time
from collections import defaultdict
from . import common

HALF_LIFE_S = 14 * 86400      # (1) evidence halves every 14 days
AGREE_BOOST = 1.25            # (3) two different source kinds support the same value
TEMPERATURE = 1.5             # (5) calibration of the posterior
CAP = 0.85                    # hard cap: gender/dialect/origin never above this
DESCRIBED_W = 0.5             # (4) explicit description weighs 0.5, stays tentative
MEMORY_W_MAX = 0.3            # (4) weight of the earlier posterior for often-seen persons
CAPPED = {"gender", "dialect", "origin"}


def _logit(p):
    p = min(max(p, 0.02), 0.98)
    return math.log(p / (1 - p))


def _decay(ts, now):
    return 0.5 ** (max(0.0, now - ts) / HALF_LIFE_S)


def fuse(person_id, now=None):
    """Return {trait: [ {value,post,unc,sharp,n_indep,contra,sources} ranked ]} for one person and persist it into `lens`."""
    now = now or common.now()
    c = common.db()
    try:
        rows = c.execute("SELECT trait,value,score,ts,source FROM trait WHERE person_id=?", (person_id,)).fetchall()
        rows += [(t, v, s, ts, "described") for t, v, s, ts in
                 c.execute("SELECT trait,value,score,ts FROM prior WHERE person_id=?", (person_id,)).fetchall()]
        seen = c.execute("SELECT n_voice+n_face FROM person WHERE id=?", (person_id,)).fetchone()
        seen = seen[0] if seen else 0
        old = defaultdict(dict)       # earlier posterior = memory
        for t, v, post in c.execute("SELECT trait,value,post FROM lens WHERE person_id=?", (person_id,)).fetchall():
            old[t][v] = post
        mem_w = min(MEMORY_W_MAX, 0.05 * math.log(1 + seen))
        by = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))   # trait -> value -> source -> [(score,ts)]
        for t, v, s, ts, src in rows:
            by[t][v][src].append((s, ts))
        out = {}
        for t, vals in by.items():
            raw = {}
            for v, srcs in vals.items():
                tot, kinds = 0.0, 0
                for src, ev in srcs.items():
                    w = sum(_decay(ts, now) for _, ts in ev)
                    mean = sum(_logit(s) * _decay(ts, now) for s, ts in ev) / max(w, 1e-9)
                    tot += mean * math.sqrt(w) * (DESCRIBED_W if src == "described" else 1.0)   # (2) sqrt(n) per source
                    kinds += 1
                if kinds >= 2:
                    tot *= AGREE_BOOST
                if v in old[t]:
                    tot = (1 - mem_w) * tot + mem_w * _logit(old[t][v])
                raw[v] = (tot, srcs.keys())
            z = {v: math.exp(min(30, x / TEMPERATURE)) for v, (x, _) in raw.items()}
            norm = 1 + sum(z.values())                      # the +1 is an "unknown" slot: no value is ever certain
            ranked = sorted(raw, key=lambda v: -z[v])
            res = []
            for i, v in enumerate(ranked):
                post = z[v] / norm
                if t in CAPPED:
                    post = min(post, CAP)
                nxt = z[ranked[i + 1]] / norm if i + 1 < len(ranked) else 0.0
                contra = len(ranked) > 1 and z[ranked[1]] / max(z[ranked[0]], 1e-9) > 0.5
                if contra and i == 0:
                    post *= 1 - z[ranked[1]] / max(z[ranked[0]], 1e-9) / 2   # (3) contradiction lowers, never deletes
                res.append({"value": v, "post": round(post, 4), "unc": round(1 - post, 4), "sharp": round(post - nxt, 4),
                            "n_indep": len(raw[v][1]), "contra": bool(contra),
                            "label": "tentative-weak" if t in ("origin", "dialect") else "tentative"})
            out[t] = res
        c.execute("DELETE FROM lens WHERE person_id=?", (person_id,))      # idempotent rebuild
        for t, res in out.items():
            for r in res:
                c.execute("INSERT INTO lens(person_id,trait,value,post,unc,sharp,n_indep,contra,ts) VALUES(?,?,?,?,?,?,?,?,?)",
                          (person_id, t, r["value"], r["post"], r["unc"], r["sharp"], r["n_indep"], int(r["contra"]), now))
        c.commit()
        return out
    finally:
        c.close()


def fuse_all():
    c = common.db()
    ids = [r[0] for r in c.execute("SELECT id FROM person").fetchall()]
    c.close()
    return {i: fuse(i) for i in ids}
