# GWT port: OMEGA Go -> Machine God guest (`guest/opt/mgd/mgd_gwt.py`)

Source of truth (read in full, constants copied from the code, not from digests):
`~/omegacv1-ship/harness/overlay/internal/omega/omega_gwt_{competition,attribution,credit,gap,registry,law}.go`,
`omega_organ_genome_gwt.go`, `omega_gridj_cc_api.go` (lane/class enums), `docs/GWT_REGISTRY.md`.
Older module kept as is: `frank3_gwt.py` (publish site, bounded queue, conservation ledger). The new module sits next to it, it does not replace it.

## Ported (exact constants)

| Part | Go | Python |
|---|---|---|
| 4-hurdle competition | `GWTCompete` | `compete()`: relevance>0 with >=2 covered words, floor 0.08, eigenanteil >= 0.30, relative 0.50 of best, cap 3; weights 0.70/0.10/0.20 with fold-back (`weights()`) |
| Words/relevance | `gwtContentWords/Covers/Relevance/Eigenanteil/Novelty/Learned` | same names; DE+EN stopword lists verbatim; novelty `1/(1+0.6n)`, window 50 |
| Bandit + store | `Learn`, `RecordBroadcast`, `ReadForScoring` | `Store.learn/record_broadcast/read_for_scoring`: alpha_up .30, alpha_down .15, decay .98, prune .02 |
| Content attribution (the teaching signal) | `LearnCandidates`, `gwtAttribution`, `gwtNullP95` | `Store.learn_candidates`: att = \|P∩A\|/\|P\|; used iff overlap>=2 and att > null p95 (nearest rank, `int(.95n+.999999)-1`); null pool < 20 = Unknown, no update; literal ID citation always counts |
| Null ring | `nullRing/nullKeys` | memory only, max 256, order-independent set digest, no duplicates, the turn's own payloads never in its own null, fed AFTER scoring |
| Per-turn aggregates | `GWTAttributionAggregates` | persisted aggregates only (turns, admitted, used_att, used_id, unknown, sources, recent<=50, credit fields); no text on disk |
| Soft credit | `omega_gwt_credit.go` | explaining-away + IDF + null-median/p95 scale, sharpen 2.0, keep-min 0.15, revert monitor (window 60, 0.60 of peak, min baseline 0.05), boosts capped at 256 |
| Flags | `OMEGACV1_GWT_ATTRIBUTION`, `OMEGACV1_GWT_CREDIT` | same env names and same resolution (attribution on = env "on" OR credit mode != off; credit default soft as in Go) |
| English covers | `gwtCoversEnglish` | when attribution on, English tokens match without stem trimming |
| Gap detection | `omega_gwt_gap.go` | ignorance (12 * Beta variance), surprise (\|outcome-pred\|, memory-only, bound 4096), staleness (slots since broadcast / window); UNKNOWN contributes nothing; weights default 0 (identity) |
| Lane/class registry | `omega_gwt_registry.go` | lanes content/percept/thought compete; control/state/veto/rpc/act/audit do not; class<->lane pairing; kind registry (fail closed); publisher + route registries with a lane each; `registry_validate()`; `bus_mode()` (`OMEGACV1_GWT_BUS[_CLASSES]`, "on" runs as shadow) |
| Shadow default | registry doc | mode off/shadow/active, default **shadow**: everything is computed and recorded, nothing is injected |

## Skipped, with reasons

- Frame-block class (`isFrameBlockCandidate`, per-class relative hurdle): Machine God has no ambient identity blocks; one class = the donor's single global best.
- Cell prior / grid-path (`omega_gwt_gridpath.go`, B4-B6): the GRID inside Machine God is another session's work; the gap prior is the only prior ported. Seam: `compete(prior=...)`.
- Counterfactual runner + AUROC calibrator: in Go it is not wired to a model either (tests use a fake runner); porting it would add dead code.
- `routerplus.ImplicitCredits` cold-start credit, `gwtCalcCited` (math-lab calc ids), titan-MX shadow observe, neuropil seam, decision log, vitals meter: other organs, none exist in the guest.
- Envelope/bus internals (`GWTBus`, `PostState/Propose/Call`, tau clock, taint masks, 23 call-site publisher inventory with Go file names): the guest has no Go call sites. The registry keeps the structure; publishers/routes are seeded with the guest's own producers (`frank3_gwt.PRODUCERS/ROUTES`), lanes are seeds as in Go.
- Genome binder (`ApplyGenome`): constants live in `PARAMS`, overridable per `Store(params=...)`.

## Storage

Guest `unified.db` (never the host DB): one table `mgd_gwt_kv(k, v)`; `state` = boosts, broadcast window, attribution aggregates, revision (one write per learned turn, as in Go); `mode`. The null ring and the surprise map are RAM only.

## Acceptance

`guest/opt/mgd/test_mgd_gwt.py` (pytest-compatible, also runs standalone, prints JSON) derived from `omega_gwt_{competition,attribution,registry}_test.go`;
`tests/t_gwt.sh` runs the old bus checks and the new ones through `/api/gwt/selftest` and checks `/api/gwt/status`.

## Wiring (mgd-gui.py, inside the guest)

`GET /api/gwt/status` (mode, registry problems, lanes, flags, state counts, params), `GET /api/gwt/selftest` (old bus checks + `mgd_gwt.*` checks on a throw-away DB copy),
`POST /api/gwt/cycle` (`{prompt,cands,[budget_tokens],[dry]}`), `POST /api/gwt/learn` (`{prompt,cands,answer}`), `POST /api/gwt/mode?set=off|shadow|active` (POST needs `X-MGD: 1`).
`dry:true` runs on a throw-away store, nothing recorded (used by `t_gwt.sh`). Nothing in the guest calls cycle/learn on its own yet: shadow mode is the default and the seam is the endpoint.

## Test corrections made while running (each contradicted the Go formula, not the port)

Nearest-rank p95 for n=20 is index 18 (`int(.95*20+.999999)-1`), not 19; a zero boost is pruned below LEARN_MIN so the second surprise update predicts 0;
the budget-test payload had own share .25 < .30 (echo); the surprise-bound test started from a non-empty map. AUROC test reduced to 4 seeds x 200 turns (margin 1.0 vs 0.5) to keep the selftest at ~8 s.
