# EEA layer next to the ticks (`mgd_eea*.py`)

Source: `Frankenstein_EEA_Forschungspaper.pdf` (FRANKENSTEIN EEA v1.0, section 11 spec). Order (Immortal, 2026-12-01): adapt the consciousness daemon this way, with free models only (omnipool), and **Machine God keeps its ticks in addition**. So this is a hybrid, not the paper's "replace the tick": the nine periodic loops of `mgd_cdaemon.py` run unchanged, and an event-driven layer runs beside them.

## What it does
- `mgd_eea_math.py` pure math: softmax affect weights `w_i`, continuous-time decay (`v*factor^(dt/cycle)`, original time constants kept), normalized entropy + rate, `P_affect`, pressure `q' = -gamma q + f(P_info, P_affect, P_novel*learnable)` (Euler), analytic threshold-crossing time, Lyapunov `V` and `V' <= -eps V + k|e|^2`.
- `mgd_eea_gate.py` typed scheduler (8 event types, bounded queue, coalescing, duplicate suppression), ignition gate (threshold + hysteresis + refractory + progress + risk CVaR + resource + depth + concurrency + token budget + stability, **all failing reasons reported**, abstention valid), Lyapunov watchdog with recovery regime. Watchdog events never ignite.
- `mgd_eea_store.py` own append-only sqlite (`state_frames`, `internal_events`, `emergence_measurements`, `ignition_decisions`, ... UPDATE/DELETE aborted by trigger), epochs, schema version, monotonic timestamps, exact numeric replay, hash-addressed receipts.
- `mgd_eea.py` the layer on a `CDaemon`: **shadow** (default: measures, logs, decides what it would ignite, changes nothing) or **hybrid** (an ignition fires ONE extra idle reflection on top of the ticks). Files: `~/.machine-god/cdaemon/EEA_HYBRID` = hybrid, `EEA_AUS` = off. Endpoints: `GET /api/cdaemon/eea` (metrics), `POST /api/cdaemon/eea/step`.
- `mgd_eea_bench.py` synthetic A-G harness (spec 11.11), raw data in `docs/experiments/eea_bench_seed1_n30.json`.

## Tests
52 host tests (`test_mgd_eea*.py`, `test_mgd_cdaemon.py`), VM: `tests/t_eea.sh` -> `EEA_VM_OK`, `t_cdaemon.sh` -> `CDAEMON_VM_OK`, `t_gwt.sh` -> `GWT_OK`. The rootfs must be rebuilt (`image/build_image.sh`) for new guest files; `mgd-sync` only builds the data image.

## Bench result (synthetic, 30 paired seeded trials, equal ignition budget 30)
F1 means: A periodic 0.092 | B event 0.512 | C +affect 0.569 | D full 0.242 | E shuffled affect 0.188 | F no reentry 0.243 | G matched random 0.090.
Verdicts (95% bootstrap CI): B>A supported, C>B supported (+0.057), **D>C refuted (-0.327)**, C>E supported, **D vs F null** (reentry shows no effect), D>G supported.
Honest reading: the world is synthetic and its cues carry information by construction, so this checks the harness and gates, **not** the architecture. The one real finding is negative: adding the memory cue and reentry to the full system makes it fire its whole budget on noise (30 ignitions vs 10 for B), and it scores worse than C. Not tuned away.

## Limits and what was NOT done
- Not ported from the spec: PID synergy, transfer entropy, effective information (`causal_emergence`), SPSA offline optimizer, hyperposition as a stored semantic field, GRID six-phase integration with proposals. The modules named in the spec for them do not exist here.
- The layer runs in shadow by default; no promotion without review (spec 11.12). Real-run evidence is the VM check only (6 steps, mode shadow, replay ok, 0 extra reflections).
- Lyapunov eps=0.001 and k=1 with e = prediction error are my choices to match the mood time constant; not derived from the paper.
- Build: free models (nemotron-3-ultra-550b, step-5, minimax, nemotron-nano) in a generate/test/repair loop failed to pass the tests in 8 rounds each for math, gate and store (best states 4-5 failing); math, gate, store, bench and the layer were then written by hand against the same tests (fallback logged). Two free reviewers found no verified bug; their findings were misreadings.
