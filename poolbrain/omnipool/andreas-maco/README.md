# andreas-maco deployment (2026-12-15)
Three-way merge (base 80fc66f, ours = key warden + smallH forced, theirs = andreas's pyz of 2026-12-10). andreas's changes are kept: key_hint / one-time key issue in `server.py`, key file in `mcp.py`, `local2b` removed. Our changes are on top (schluesselwart, smallh_router forcing, wissen, /x chat forced).
Deployed pyz sha256 prefix ed895fa2c0453251; 38 tests passed. Backups on the machine: API-OMNI-BRAIN.pyz.bak-keywarden-20261215, omnipool.db.bak-keywarden-20261215.
All other source files are identical to `../src/omnipool` except `local2b.py` (absent there). Caller rerouted: ~/produktsuche/bildlesen.py (omnipool first, direct only as fallback; uses the machine_god app key).
