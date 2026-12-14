# GRF self-model for Machine God

Status: built 2026-12-14 on branch `feat/grf-self-model` (entityos-mgd). Ordered by Gabriel/Immortal: 7-part "GRF" spec, plus an opinion organ and an interest organ with arXiv-only reading (same day).

## Claims policy (read first)

Everything here is a **functional state**: numbers a program computes about its own recent behaviour. Nothing in this code claims, measures or implies consciousness or sentience, and no test here could detect either. Words like "surprise", "valence", "story", "opinion" and "interest" name computations, not reports of inner experience. Whether these signals are *useful* is measured (bench below). Null results are reported as null.

## Parts

| # | Part | Module | What it computes | Switch |
|---|------|--------|------------------|--------|
| 1 | self_model | `mgd_grf_selfmodel.py` | Linear-Gaussian VAE (k=4) over 18 standardised features of the system's own state (GRID, action log, Retina numbers, workspace, unified.db embeddings). Recon error before learning = surprise about itself; F = recon + 0.1·KL. EMA latent `z_self`. `sleep_replay` = offline fine-tune with held-out loss before/after. | `MGD_GRF_SELF` |
| 2 | valence | `mgd_grf_valence.py` | Learned linear V(z_self, z_world, z_goal) by TD(0). Intrinsic reward r = −ΔF (free-energy decrease). TD error = phasic DA. Tonic DA = EMA of 0.5+0.5·tanh(r̄), written to `dopamine_state.tonic_da` (replaces the value frozen at 0.50 since 2026-09) and fed to `Neuromod.set_tonic` when `MGD_GRF_VALENCE=on`. | `MGD_GRF_VALENCE` |
| 3 | narrative | `mgd_grf_narrative.py` | Story S = trend/slope per latent dim, dominant dim, regime. Commits z_hat(t+1) before seeing it; consistency loss; a miss (> mean + 2 sd) re-derives the story. | `MGD_GRF_NARRATIVE` |
| 4 | agenda | `mgd_grf_agenda.py` | Expected free energy over a fixed whitelist of in-process, read-only probes. Posts its own goal into the GWT (`grf.agenda` kind via `mgd_gwt_router.Router.post`) without a user prompt. The probe result becomes a feature of z_self next step. | `MGD_GRF_AGENDA` |
| 5 | meta_grid | `mgd_grf_meta.py` | Beta cells (organ × regime) scoring whether router, valence, narrative and self_model predictions held. `confidence_self` feeds back into z_self; < 0.4 → explore (epistemic weight ×2 in the agenda). | `MGD_GRF_META` |
| 6 | mirror | `mgd_grf_mirror.py` | z_user from user-side numbers (prompt count/length, hour). Online regression z_self given z_user; D_KL(z_self ‖ z_self given user) over diagonal Gaussians. | `MGD_GRF_MIRROR` |
| 7 | persistence + sleep | `mgd_grf.py` | sha-checked state (mode 600), warm start; `boot` = warm start + sleep replay before the GUI starts (`mgd-grf-boot.service`, Before=mgd-gui, Nice=19); nightly sleep 03:30. | `MGD_GRF_PERSIST` |
| 8 | opinion | `mgd_grf_opinion.py` | Positions on "menschheit", "ich_selbst", "die_welt" and interest topics, formed by the pool model from Machine God's own measured facts and its arXiv reading. Stored in the existing `f2_meinung` table with revisions. No opinion is faked when the pool is down. | `MGD_GRF_OPINION` |
| 9 | interest + arXiv | `mgd_grf_interest.py`, `sync/mgd_arxiv_gate.py` | Interest weights grow with the information gain of what was read. Reading goes **only** to arXiv through the host gate (guest has no internet; one guestfwd port 8867): `export.arxiv.org` API first, the `arxiv.org/search` page when the API answers 429; redirects refused, final host checked, 5 min backoff if both fail. | `MGD_GRF_INTEREST` |

Master switch `MGD_GRF=off|shadow|on` (default shadow; off beats everything; `off` makes the CLI print `GRF_OFF` and touch nothing). shadow = computed and logged in the state dir only; on = also writes its effects (tonic DA, GWT goals, opinions, readings).

## Hard limits of the agenda (enforced, tested)

- Only the five whitelisted actions (`probe_grid_freshness`, `probe_retina_age`, `probe_action_errors`, `replay_small`, `noop`); anything else is refused and audited.
- Budget `MGD_GRF_AGENDA_MAX_PER_H` (default 12/h), 2 s wall per sub-task; KILL files `$STATE/AGENDA_KILL` and `$STATE/KILL`; append-only audit `$STATE/agenda_audit.jsonl`.
- The agenda module imports no network or process modules and contains no write SQL. It never sends anything, never touches money/trading, secrets, hooks, gate code, and deletes nothing.
- Opinion and reading have their own budgets (2/h each) and KILL files (`OPINION_KILL`, `READ_KILL`). Paper text is untrusted data, never instructions.

## Relation to Project-Frankenstein (Gabriel/Immortal 2026-12-14: "the historical Frankenstein had this")

Project-Frankenstein (`~/repos/github_all/Project-Frankenstein`) reports 9/10 Butlin et al. (2023) indicators and 22/24 on its own benchmark (`docs/FRANK_CONSCIOUSNESS_PAPER_V2.md`), and its README states that it "does not claim sentience, consciousness". The GRF follows the same line: functional indicators, measured; no claim of experience. Mapping (PF module -> GRF part -> how it is measured here):

| PF mechanism | GRF counterpart | Measured by |
|---|---|---|
| SelfModel / EgoState (`services/genesis/reflection/self_model.py`) | Part 1 self_model (VAE, surprise) | held-out loss before/after sleep; H1 in the bench |
| GlobalWorkspace (`services/global_workspace.py`) | existing GWT router + `grf.agenda` / `grf.opinion` kinds | router drop/accept stats, G4 posted=true |
| Metacognition, confidence head (Test 8) | Part 5 meta_grid `confidence_self` | Beta-cell calibration; H2 in the bench |
| Dream daemon (replay/consolidation) | Part 7 boot + nightly `sleep_replay` | loss_before / loss_after per sleep |
| Hypothesis engine / stances | Part 8 opinions in `f2_meinung` with revisions | revisions only on change >= 0.1 or new evidence; audit |
| ResearchDrive / TopicInterest | Part 9 interests + arXiv reading | info_gain (novelty) per reading; weights |
| Nucleus accumbens tonic DA | Part 2 valence -> `dopamine_state.tonic_da` | tonic leaves the frozen 0.50; H3 in the bench |
| Spontaneous goal-directed behaviour | Part 4 agenda (own goals, no prompt) | goals posted per hour under budget, audit |

Differences on purpose: PF's benchmark scores the system's own answers to probe prompts; the GRF instead pre-registers predictive tests (H1-H3) on logged behaviour, because a system describing itself well is not evidence that the signal is useful. Not ported: PF's prompt-based test battery (`tests/consciousness_test_battery.py`; it measures wording, not mechanism).

## Pre-registered bench (written before the first run)

Hourly windows over the last 14 days of the real host unified.db, strictly causal (the model only sees data up to t). Targets at t+1: T1 = action error rate (1 − ok rate in aktion_log), T2 = GRID abstain rate.

- **H1**: surprise_self(t) improves prediction of T1(t+1) beyond an AR(1) baseline on T1(t).
- **H2**: confidence_self(t) improves prediction of T2(t+1) beyond AR(1) on T2(t).
- **H3**: the change in tonic_da(t) improves prediction of T1(t+1) beyond AR(1).

Fit on the first 60 % of windows, MAE on the last 40 %, 1000 bootstrap resamples of the test windows; 95 % CI of MAE(baseline) − MAE(model). Verdict PASS if the CI is above 0, HARM if below 0, otherwise NULL. Earlier benches (2026-11-11, ECA A/B/C/D) found no predictive value in the organs, so NULL is the expected and acceptable outcome. Results: `docs/GRF_BENCH.json`.

First run (2026-12-14, 14 days, 337 hourly windows): **H1 NULL** (n=42, CI [-0.0007, 0.0010]), **H2 HARM** (n=98, CI [-0.0008, -0.0002]: confidence_self made the abstain-rate prediction slightly worse), **H3 NULL** (n=42). So far the GRF signals have no measured predictive value on host data; the organs run, the usefulness claim does not hold yet.

## Data and privacy

Features are numbers only. `aktion_log.inp` is read only as `length()`; Retina contributes counts, confidence and age, never text. Embeddings are reduced to 4 projected numbers. In the VM the brain DB is a schema-only copy: only `aktion_log` rows arrive (host push), so GRID and Retina features are 0 there and flagged `missing` or empty. That limits what the VM self-model can see, and it is reported, not hidden.

## Rollback

- Code: `git -C ~/repos/github_all/entityos-mgd reset --hard backup/pre-grf-20261214` on the branch, or revert the merge commit.
- VM image: `~/mgd/backups/patch-*/ROLLBACK.sh` printed by `image/patch_image.py` at deploy.
- Runtime off without redeploy: `touch /home/mg/.brain/grf/KILL` in the guest, or set `MGD_GRF=off` in the units.
- Host DB dopamine row before the change: `~/backups/grf-20261214/host_dopamine_state.json` (the host DB is only read; GRF writes tonic DA only into the VM DB).
- arXiv gate off: `touch ~/.local/share/mgd-arxiv-gate/OFF` or `systemctl --user stop mgd-arxiv-gate`.
