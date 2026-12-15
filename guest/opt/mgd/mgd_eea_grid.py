#!/usr/bin/env python3
"""GRID six-phase pipeline of the FRANKENSTEIN EEA v1.0 spec (11.7): Proposal, Competition, Selection, Broadcast, Uptake, Reentry. Endogenous proposals compete with external
ones; affect changes PRIORITY, never authorization; endogenous proposals carry causal event refs and an expected value; abstention is valid; reentry is bounded and may create
a new internal event; everything is logged (append-only). Stdlib only. Tests: test_mgd_eea_grid.py."""

PHASES = ["proposal", "competition", "selection", "broadcast", "uptake", "reentry"]


class Grid:
    def __init__(self, store, scheduler, organs, min_priority=0.1, max_reentry=1):
        self.store, self.sched, self.organs, self.min_priority, self.max_reentry = store, scheduler, organs, min_priority, max_reentry

    def run(self, external, endogenous, affect, depth=0):
        props, rejected = list(external) + list(endogenous), {}
        ok = []
        for p in props:
            why = []
            if not p.get("authorized"):
                why.append("unauthorized")
            if p.get("src") == "endogenous":
                if not p.get("event_refs"):
                    why.append("no_causal_refs")
                if p.get("expected_value", 0) <= 0:
                    why.append("no_expected_value")
            if why:
                rejected[p["id"]] = why
            else:
                ok.append((p["salience"] * (1.0 + affect * p.get("affect_gain", 0.0)), p))
        out = {"selected": None, "abstained": True, "rejected": rejected, "phases": list(PHASES), "reentry": None}
        if not ok:
            return out
        prio, win = max(ok, key=lambda t: t[0])
        if prio < self.min_priority:
            return out
        out.update(selected=win["id"], abstained=False)
        bid = self.store.append("workspace_broadcasts", {"id": win["id"], "priority": prio, "src": win.get("src"), "refs": win.get("event_refs", [])})
        b = {"id": win["id"], "priority": prio, "refs": win.get("event_refs", []), "expected_value": win.get("expected_value")}
        for name, organ in self.organs.items():
            try:
                self.store.append("organ_uptake", {"organ": name, "ok": True, "result": str(organ(b))[:200]}, parent=("workspace_broadcasts", bid))
            except Exception as e:                      # noqa: BLE001  an organ failing must not stop the pipeline
                self.store.append("organ_uptake", {"organ": name, "ok": False, "error": type(e).__name__}, parent=("workspace_broadcasts", bid))
        if depth < self.max_reentry:
            self.sched.push("WORKSPACE_REENTRY", {"key": win["id"]})
            self.store.append("reentry_edges", {"from": win["id"], "depth": depth + 1}, parent=("workspace_broadcasts", bid))
            out["reentry"] = "queued"
        else:
            out["reentry"] = "depth_limit"
        return out
