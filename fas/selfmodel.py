"""Self-model probes for the FAS-GWT organ. No confabulation: every OBSERVED claim has a probe."""

from __future__ import annotations

from fas.runtime import ENGINE_HASH, demo_state


def _probe_synthetic_state(organ) -> bool:
    """True iff ECA state test id is 'test-17' (the demo state)."""
    try:
        return organ.eca.state.get("test", {}).get("id") == "test-17"
    except Exception:
        return False


def _probe_authority(organ) -> str:
    """Authority as recorded in the latest receipt; 'none' before the first evaluation."""
    return organ.eca.receipts[-1]["authority"] if organ.eca.receipts else "none"


def _probe_allow(organ) -> list[str]:
    """Sorted list of capabilities from eca.allow."""
    return sorted(organ.eca.allow)


def _probe_mode(organ) -> str:
    """Mode as recorded in the latest receipt; 'SHADOW' before the first evaluation."""
    return organ.eca.receipts[-1]["mode"] if organ.eca.receipts else "SHADOW"


def _probe_engine_hash(organ) -> str:
    """Recomputed engine hash from fas.runtime.ENGINE_HASH."""
    return ENGINE_HASH


def _probe_eca_verdict(organ) -> str:
    """Current ECA verdict."""
    return organ.eca_verdict()


def _probe_eca_evaluations(organ) -> int:
    """Number of ECA evaluations (eca.n)."""
    return organ.eca.n


def _probe_grid_frames_seen(organ) -> int:
    """Count of observe() calls this process."""
    return organ.grid_frames_seen


def _probe_real_grid_state_mapped(organ) -> bool:
    """False while the interpreter state is still the demo state; flips only if the state is no longer synthetic."""
    return not _probe_synthetic_state(organ)


def _probe_host_moment_polls(organ) -> int:
    """Count of GET /moments requests served this process."""
    return organ.moment_polls


PROBES = {
    "host_moment_polls": _probe_host_moment_polls,
    "synthetic_state": _probe_synthetic_state,
    "authority": _probe_authority,
    "allow": _probe_allow,
    "mode": _probe_mode,
    "engine_hash": _probe_engine_hash,
    "eca_verdict": _probe_eca_verdict,
    "eca_evaluations": _probe_eca_evaluations,
    "grid_frames_seen": _probe_grid_frames_seen,
    "real_grid_state_mapped": _probe_real_grid_state_mapped,
}


def verify(report, organ):
    """Recompute each OBSERVED claim's probe from the live organ; return claim objects that no longer match."""
    mismatched = []
    for claim in report:
        if claim.get("status") == "OBSERVED" and claim.get("probe") in PROBES:
            probe_fn = PROBES[claim["probe"]]
            current = probe_fn(organ)
            if current != claim.get("value"):
                mismatched.append({"id": claim["id"]})
    return mismatched
