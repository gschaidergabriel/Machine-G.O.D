# Machine God unified.db: fully functional brain (spec, 2026-12-04)

Gabriel: Machine God must have a fully functional, improved unified.db ("we improved it, look at the stick"). Measured gap (2026-12-04): the guest DB (`~/mgd/brain.img`, built by `sync/mgd_brain.py`) is the host schema with 473 empty tables; retrieval is `guest/opt/mgd/mgd_rl2.py`, a stand-in that rescans every document per query, has no index, no log, no learning. The stick DB (`MachineGod-Quellen/daten/unified.db`) has the improved parts: an FTS5 retrieval ledger `rt_*` (index kept in sync by triggers, aliases, per-memory expansions, gold set + eval gate, query log, feedback) and a running DB-Pulse (`pulse_*`, crate `mg-dbpulse`, acceptance PULSE_CHECK_OK, 16 tests, measured 2026-12-04).
Acceptance = `guest/opt/mgd/test_mgd_db.py` (written first, never edited to pass). The DDL source of truth is `guest/opt/mgd/rt_schema.sql` (copied from the stick, provided with the tests).

## 1. Schema `guest/opt/mgd/rt_schema.sql`
Idempotent (IF NOT EXISTS) DDL: tables rt_alias, rt_eval, rt_exp, rt_feedback, rt_gold, rt_log, rt_param_hist, virtual rt_fts (FTS5 over durable_memory: subject, value, kind, exp, memory_id) and rt_vocab (fts5vocab), index rt_log_ts, triggers rt_ai/rt_au/rt_ad on durable_memory. Listed in `guest/MANIFEST` (path `/opt/mgd/rt_schema.sql`, mode 0644).

## 2. `sync/mgd_brain.py`
`build_db` applies `rt_schema.sql` after the host schema copy and the bootstrap rows, makes `rt_fts` consistent with `durable_memory` (rebuild), writes `meta('rt_version','1')` (create `meta` if missing) and still ends with `BRAIN_DB_OK`. Pulse tables already come with the host schema.

## 3. `guest/opt/mgd/mgd_rl2.py` (stdlib, Python >= 3.8; never raises; exit 0 always)
Environment: `MGD_UNIFIED_DB` (default `~/.local/share/agentzero/unified.db`), `MGD_ASKER` (default empty).
- Every call that finds a writable DB first applies `rt_schema.sql` when `rt_fts` is missing and rebuilds `rt_fts` from `durable_memory` when its row count differs; a read-only or missing DB only disables logging, never output.
- `q PROMPT`: output lines unchanged: `PASS #<id> | <snippet up to 240 chars> | [<kind>]`, at most 3, best first. `durable_memory` documents come from `rt_fts` (FTS5 MATCH, terms of >= 3 chars quoted and OR-joined, prefix `*` for terms of >= 4 chars, FTS operators in the prompt are neutralised, never injected), ranked by `bm25(rt_fts, 4.0, 1.0, 0.5, 2.0)` (subject, value, kind, exp). Aliases: every `rt_alias` row with `status='on'` adds `alt` (weight scales its bm25 share) when `term` occurs in the prompt; `status` other than `on` is ignored. The other sources keep working as before (fehler, themen_status, entityos_arbeitspaket, artikel_suchtext, memory notes), merged by score; the doc id of a memory is `doc_id('memory', memory_id)` (same function as today).
- Feedback prior: net signal per memory from `rt_feedback` (`signal` `'+1'`/`'-1'`) scales its score by `1 + 0.1*clamp(net,-3,3)` (bounded: a hated memory is demoted, never hidden).
- Log: one `rt_log` row per `q` that found the DB writable: `ts`, `asker`, `q` (secrets redacted with the existing SECRET_RE, truncated to 500 chars), `k`=3, `hits` (JSON list of `kind:key` strings), `n`, `top` (best score), `us` (elapsed microseconds), `chars` (output size), `ver` (meta rt_version, else 1). `q` writes only `rt_*` tables.
- `fb DOC_ID good|bad`: DOC_ID is the number after `#` in a PASS line. Looks up the most recent `rt_log` row whose `hits` contain a memory with that doc id, inserts `rt_feedback(ts, log_id, memory_id, signal)` and prints `OK`; prints `NOLOG` when there is none.
- `rebuild`: re-reads `rt_exp` into `rt_fts` (drop and refill all rows) and prints `REBUILT <n>`.
- `seed-gold`: for every `durable_memory` row inserts `rt_gold(q=subject, memory_id, split='dev', src='subject')` (idempotent via UNIQUE) and prints `GOLD <total>`.
- `eval`: runs every `rt_gold` query through the same ranking (no logging, no feedback prior), computes `mrr` over the top 10, `hit` (top 3), `empty` (share of queries with no hit), `p50_us`, `chars` (mean output size), writes one `rt_eval` row (`variant` from `MGD_VARIANT`, default `current`; `accepted` = 1 when no earlier accepted row exists or `mrr` >= the best earlier accepted `mrr` - 0.0001, else 0 with `note` naming the regression) and prints one JSON line with those fields plus `accepted`.

## 4. DB-Pulse in the guest
- `bin/mgd-build-pulse`: builds the crate `mg-dbpulse` from the pinned stick mirror (`MG_PULSE_SRC`, default `~/repos/github_all/from-stick-20261203/mg-dbpulse.git`, pinned commit `81b3b2d`, a clone in a temp dir, `CARGO_BUILD_TARGET_DIR` overridden because the crate's `.cargo/config.toml` points to another user's home), runs `check.sh` (must print `PULSE_CHECK_OK`) and installs the binary to `~/mgd/stage/pulse/mg-pulse`. `--check` only verifies that the pinned commit exists in the source and prints `PULSE_SRC_OK <sha>`.
- `guest/mgd-pulse.service` (runs as `mg`, after `mgd-brain.service`, restarts on failure): `ExecStart=/opt/mgd/bin/mg-pulse --db /home/mg/.brain/agentzero/unified.db --mode active run`; listed in `guest/MANIFEST` together with `/opt/mgd/bin/mg-pulse` (mode 0755, source `stage/pulse/mg-pulse`).

## Non-goals
Host-side retrieval (the memory_inject fix is separate), moving real host knowledge into the guest (the guest stays schema + bootstrap by design), a GUI page.
