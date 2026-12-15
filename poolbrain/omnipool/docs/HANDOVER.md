# Handover: omnipool key warden + smallH routing (2026-12-15)
Done: schluesselwart.py (ledger, least-in-flight, 429/auth/5xx rests, keeper with AI verdicts) live in omnipool; GET /api/keys; tests 24 passed/1 skipped.
Rotation measured: 40 parallel calls -> 40x200 over 8 distinct NVIDIA keys (5-7 each). See rotation_test_20261215.log.
Bypass: before 14 static files + runtime hits (bypass_before.txt); after 0 static, 0 runtime, 12 exempt files that try omnipool first and go direct only when it is unreachable (bypass_after.txt).
Rerouted: crush (9 providers), ask.sh, mund_say, frank-read (+copy), raum_pool, intelli, poolcall, pc_pool, mund_route, vorstufe.fast_text, frei_worker (omnipool tier first), retrieval_layer.
Check: ~/.local/share/omnipool/tools/bypass_check.py [--runtime] [--roots a,b]  (exit 1 = bypass). Backups: *.bak-vor-omnipool-20261215.
Limits: no real 429/quota seen since deploy (backoff covered by unit tests only); AI verdict tested with fake ask only; frank-team run blocked (planner), fallback logged; source of truth ~/work/omnipool-keyfix/src (repo out of sync with live pyz); vorstufe nvidia_json still direct fallback behind /api/vorstufe; nothing pushed, VM untouched; scan roots limited to the main script dirs (full home scan too slow).

## Addendum: smallH forced (2026-12-15)
Every /v1 chat request (except chatgpt/, switchyard, omnipool-simple) now goes through smallH: role assigned (LLM class pick for auto/smallh names, heuristic for explicit models), role line injected into the system message, answer verified by bediene (non-stream). Off switch: ~/.local/share/omnipool/SMALLH_ZWANG_AUS. Stats: GET /api/smallh -> zwang/router. Backup: API-OMNI-BRAIN.pyz.bak-zwang-20261215. Limits: streaming requests get role+header but no answer verification; /x passthrough is not forced; unified.db context injection and 10-instance key split NOT built (warden already rotates the keys).

## Addendum 2: all four open points built (2026-12-15)
- unified.db memory: omnipool/wissen.py (read-only rt_fts, kinds tat/lehre/projekt/agent_wissen/grundfakt/forschung, redacted, max 3, 1 s); off: WISSEN_AUS.
- Streaming: buffered+verified then replayed as SSE (header X-Omnipool-Stream: live keeps true streaming, no check; tool calls stay live).
- /x/<provider>/chat/completions now rewritten into the smallH chat path (other /x routes: images/audio/embeddings stay raw).
- Evidence: 300 parallel calls -> 300x200 while the warden absorbed 4 real 429 on one NVIDIA key (cap learned 48); AI verdicts on real groq keys logged in ereignis (art=schluessel).
- Heartbeat: omnipool-herzschlag.timer (60 s) -> tools/herzschlag.py -> HERZSCHLAG.json, OFFEN file while a check fails. Gates: ~/work/omnipool-keyfix/GATES.md, frank-gate done = ALL MET (8). Backup: API-OMNI-BRAIN.pyz.bak-zwang2-20261215.
- Limits: AI verdict content was mostly keep/rest on groq (not NVIDIA); the Stop hook only forces me while GATES.md has unmet gates, the timer flags regressions in OFFEN but cannot wake a session.
