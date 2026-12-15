# omnipool (API-OMNI-BRAIN) source: key warden + forced smallH

Full package source of the live omnipool (`src/omnipool`, build: copy `src/omnipool` and `src/__main__.py` into a dir, `python3 -m zipapp DIR -o API-OMNI-BRAIN.pyz -p '/usr/bin/env python3'`).
- `schluesselwart.py`: per-key ledger, least-in-flight choice, 429/auth/5xx rests, keeper with AI verdicts (`GET /api/keys`).
- `smallh_router.py` / `server.py`: smallH forced for every chat request (role, role prompt, answer check, stream buffer-verify, `/x` chat forced), `wissen.py`: unified.db memory.
- `tools/bypass_check.py` lists callers that bypass the omnipool; `tools/herzschlag.py` + `systemd/` = 60 s heartbeat; `GATES-OMNIPOOL.md` = acceptance gates.
- Tests: `OMNIPOOL_HOME=$(mktemp -d) python3 -m pytest -q src/omnipool/test_*.py` (set the temp home BEFORE import, or the live db gets polluted).
- `poolbrain/API-OMNI-BRAIN.pyz` and `poolbrain/src` (older partial copy) are untouched.
