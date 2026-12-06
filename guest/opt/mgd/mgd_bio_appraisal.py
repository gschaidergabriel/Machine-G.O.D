"""Dual-route appraisal: fast provisional admission, slow confirmation or retraction.
After the low-road / high-road idea (LeDoux 2000 PMID 10845062; Sander et al. 2005 PMID 15936172; Phelps & LeDoux 2005 PMID 16242399). Engineering pattern only. Stdlib only. Spec: docs/BIO_GWT_SPEC.md (B7)."""


class DualRoute:
    def __init__(self, window=4, extinction=0):
        self.window = int(window)
        self.extinction = int(extinction)  # 0 = off (v1); N = ignore a retracted id for N turns (or until the slow route confirms it)
        self.t = 0
        self.silenced = {}  # id -> turn until which the fast flag is ignored
        self.prov = {}      # id -> turns waiting for confirmation
        self.confirmed = set()

    def step(self, fast, slow_active):
        slow = set(slow_active)
        retracted = []
        self.t += 1
        for cid in list(self.silenced):
            if cid in slow or self.t >= self.silenced[cid]:
                del self.silenced[cid]
        for cid in list(self.prov):  # age only ids admitted in earlier turns
            if cid in slow:
                self.confirmed.add(cid)
                del self.prov[cid]
            else:
                self.prov[cid] += 1
                if self.prov[cid] > self.window:
                    del self.prov[cid]
                    retracted.append(cid)
                    if self.extinction:
                        self.silenced[cid] = self.t + self.extinction
        self.confirmed = {c for c in self.confirmed if c in slow}
        for cid, flagged in fast.items():
            if flagged and cid not in self.confirmed and cid not in self.prov and cid not in slow and cid not in self.silenced:
                self.prov[cid] = 0
        active = sorted(slow | set(self.prov))
        return {"active": active, "provisional": sorted(self.prov), "retracted": retracted}

    def reset(self):
        self.prov, self.confirmed, self.silenced, self.t = {}, set(), {}, 0

    def snapshot(self):
        return {"prov": dict(self.prov), "confirmed": sorted(self.confirmed), "silenced": dict(self.silenced), "t": self.t}

    def restore(self, d):
        self.prov, self.confirmed = dict(d["prov"]), set(d["confirmed"])
        self.silenced, self.t = dict(d.get("silenced", {})), d.get("t", 0)
