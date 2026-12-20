"""Meta-grid over GRF organs (router, valence, narrative, self_model) by regime bin.
Each cell is Beta(a,b); confidence_self = mean posterior mean of current-bin cells.
explore = 2.0 if confidence_self < 0.4 else 1.0. Stdlib only. Spec: docs/GRF_SELF_MODEL.md."""

import json
from typing import Dict, Optional, Any


ORGANS = ("router", "valence", "narrative", "self_model")
ORGANS_WORLD = ORGANS + ("world",)   # used when the world organ is on


class MetaGrid:
    def __init__(self, organs=ORGANS):
        self.organs = tuple(organs)
        # cells[(organ, bin)] = {"a": float, "b": float}
        self.cells: Dict[tuple, Dict[str, float]] = {}
        self._current_bin: Optional[str] = None

    def step(self, bin_label: str, outcomes: Dict[str, Optional[bool]]) -> Dict[str, Any]:
        self._current_bin = bin_label
        # Ensure cells exist for this bin
        for organ in self.organs:
            key = (organ, bin_label)
            if key not in self.cells:
                self.cells[key] = {"a": 1.0, "b": 1.0}  # Beta(1,1) = uniform prior

        # Update cells with outcomes
        for organ, outcome in outcomes.items():
            if organ not in self.organs:
                continue
            key = (organ, bin_label)
            if outcome is True:
                self.cells[key]["a"] += 1.0
            elif outcome is False:
                self.cells[key]["b"] += 1.0
            # None -> no update

        # Compute confidence_self = mean posterior mean of current-bin cells
        means = []
        for organ in self.organs:
            key = (organ, bin_label)
            a = self.cells[key]["a"]
            b = self.cells[key]["b"]
            means.append(a / (a + b))
        confidence_self = sum(means) / len(means) if means else 0.5

        explore = 2.0 if confidence_self < 0.4 else 1.0

        # Build cells output for current bin
        cells_out = {}
        for organ in self.organs:
            key = (organ, bin_label)
            a = self.cells[key]["a"]
            b = self.cells[key]["b"]
            cells_out[organ] = {"a": a, "b": b, "mean": a / (a + b)}

        return {
            "confidence_self": confidence_self,
            "explore": confidence_self < 0.4,
            "explore_boost": explore,
            "cells_n": len(self.organs),
            "cells": cells_out,
        }

    def snapshot(self) -> Dict[str, Any]:
        # Convert tuple keys to strings for JSON serialization
        cells_serializable = {f"{organ}|{bin_label}": v for (organ, bin_label), v in self.cells.items()}
        return {
            "cells": cells_serializable,
            "current_bin": self._current_bin,
        }

    def restore(self, d: Dict[str, Any]) -> None:
        self.cells = {}
        for k, v in d.get("cells", {}).items():
            try:
                organ, bin_label = k.split("|", 1)
                self.cells[(organ, bin_label)] = v
            except ValueError:
                continue
        self._current_bin = d.get("current_bin")


if __name__ == "__main__":
    # Quick manual test
    mg = MetaGrid()
    print(mg.step("steady", {"router": True, "valence": False, "narrative": None, "self_model": True}))
    print(mg.snapshot())