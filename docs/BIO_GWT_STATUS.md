# Bio-GWT status (2026-12-05)

Branch `bio/gwt-biology` (worktree of entityos-mgd, base 575d17b). Functional language only: nothing here claims or measures consciousness or sentience.
Everything is SHADOW by default. Nothing is deployed to the live VM, nothing is pushed. Spec and pre-registered bench plan: `docs/BIO_GWT_SPEC.md`. Raw bench output: `docs/BIO_GWT_BENCH.json`.

## 1. Result in one table (pre-registered verdicts, full bench run, fixed seeds)

| Bench | Mechanism | Verdict | Numbers | Caveat |
|---|---|---|---|---|
| B1 | Ignition (evidence integration, adaptation, lockout) | PASS | accuracy 0.970 vs 0.662 (per-turn argmax); flicker 1.23 vs 13.07 | Exploratory only: a plain EMA baseline reaches 0.892 / 3.27, so most of the gain is "integrate over turns", not the ignition nonlinearity. Synthetic streams. Parameters were found by random search against my own unit tests. |
| B2 | Habituation, pre-registered a=0.35 | NULL | ambient share 0.853 -> 0.853 | A habituated value of 0.10 still passes the 0.08 floor, so nothing changes. |
| B2b | Habituation, a=0.6 (labelled confirmatory re-run, new seeds) | PASS | ambient share 0.851 -> 0.022; rare hit 0.897 -> 0.915; critical hit 1.00 -> 0.99 | The value a=0.6 was chosen after seeing B2 (post hoc). Treat as "works when strong enough", not as an independent confirmation. |
| B3 | Neuromodulated learning rate | NULL | swap accuracy 0.904 -> 0.917 (+0.013, needs +0.05); stationary 0.945 -> 0.944 | Stays shadow. |
| B4 | Synaptic scaling + sleep downscaling | NULL | lock-in top-1 share 0.146 -> 0.118; Spearman 0.418 -> 0.432; table size 181 -> 187 | Lock-in and correlation improved but the table did not shrink, which the pre-registration required. |
| B4b | Dream-style evidence gate (keep/compress/forget per entry by n and rewarded), after the Project-Frankenstein Dream Daemon; pre-registered before the run, fresh seeds 2000-2039, parameters fixed untuned | PASS | table size 179.7 -> 159.3 (B4 bio without gate: 185.8); lock-in 0.145 -> 0.126; Spearman 0.410 -> 0.412 | Fixed rule, not the daemon's learned gate; synthetic drift task. Lock-in gain is smaller than the no-gate bio path (0.118), the table-size criterion is what the gate fixes. |
| B7 | Dual-route appraisal v1 (fast provisional admission, slow confirmation), as pre-registered | HARM | median onset-to-broadcast latency 5 -> 0 turns, but a lookalike decoy flagged every turn stays in the broadcast 25.2 turns on average (slow route: 0); retained false alarm 0 -> 1.0 | The fast route had no extinction. v1 stays off. |
| B7b | Same plus extinction (a retracted id is ignored until slow confirmation or 15 turns) | PASS (post hoc design, criteria written before the run) | latency 5 -> 0; retained false alarm 0 -> 0; decoy transient 8.1 turns (limit 10) | Designed after seeing the B7 HARM. Cost: an id falsely flagged earlier that turns real is delayed ~5 turns. Synthetic; module is not wired into `mgd_gwt` because the GWT has no crude fast-flag source yet. |
| B8 | Spike-timing-like eligibility trace for delayed feedback (tau 3) | HARM | delayed feedback 0.678 -> 0.870, but immediate-feedback control 0.997 -> 0.878 | Exploratory sweep (not verdict): the gain is mostly that the naive baseline can never be right at delay >= 1; fixed lag-1 credit gets 0.889, a short window (tau 1) 0.916 with -0.015 on immediate feedback. Robust fix is tagging feedback with its turn id (not built). Stays off. |
| B9 | Turn-tagged feedback (credit exactly the turn the feedback refers to) | PASS | delayed feedback 0.678 -> 0.995; immediate unchanged 0.997 | Toy property (exact when the source is known). Reported on the same seeds: lag-1 guess 0.881, decay trace 0.912. Needs the real feedback to carry a turn id; not built into `mgd_gwt`. |
| B10 | Criticality-tuned gain (branching-ratio estimate -> gain control) | HARM | in-band 0.00 -> 0.53, silent 0.33 -> 0.10, but saturated 0.002 -> 0.256 | Controller with a 200-step estimator delay overshoots after a coupling step. Slower rates (exploratory) trade runaway for no benefit. Module written by a free-pool agent, checked by me. Stays off. |
| B11 | Inflammation-like resolution + tolerance for alert streams | NULL | detection 1.0, latency 0; flap alerts 7.9 vs 10 (needed <= 5); chronic-background alerts 2.17 vs 0.07; resolve delay 2.5 vs 0.02 | The tau 5 integrator lifts a sustained background above threshold. Parameters untuned as pre-registered. Module by a free-pool agent, checked against the spec. Stays off. |
| B12 | Spontaneous (idle-gated) candidate surfacing | PASS (toy) | useful share 0.25 -> 0.43; coverage 3.7 -> 5.5 of 10; intrusions 0 | The score prior carries real signal in the toy; no evidence that unprompted activity helps the live GWT. Overlaps the parent's ECA work (not touched). Module by a free-pool agent. |
| B5 | Allostat (forecast alert) | PASS (synthetic) | median lead 8 steps; false alert rate 0.0 (100 breaching episodes) | On the real 1-min RAM series it does NOT transfer: 5 crossings, 31 alert episodes, precision 0.16, median lead 1 min. Exploratory, not in the verdict. |
| B6 | ECA latch toy: V1 threshold penalty, V2 habituation | NULL | see section 5 | Toy of the latch only; the real `fas/eca.py` was not touched. |

Honest reading: the only mechanisms with a measured engineering benefit are evidence integration over turns (B1), a strong habituation term (B2b) and, for the sleep step, a per-entry evidence gate that forgets (B4b). Neuromodulation (B3) is unit-correct but shows no pre-registered benefit; homeostasis alone (B4) did not shrink the table until the dream-style gate was added (B4b). Allostasis works on synthetic ramps and not on the one real series I had.

## 2. Gap analysis (old code vs biology)

"REAL-MECHANISM" in the earlier inventory means computationally real, not biologically faithful.

| Area | Old Machine God code | Class | After this work |
|---|---|---|---|
| Workspace competition | `compete()`: 4 hurdles (floor 0.08, relative 0.5, echo 0.30, cap 3), memoryless per turn | PARTIAL (competition real, ignition label-only) | `Ignition` module: leaky integration, recurrent self-excitation, sigmoid threshold, adaptation, dwell. Shadow. |
| Novelty / habituation | `1/(1+0.6 n)` over a 50-count window | PARTIAL (decrement + specificity only) | `Habituation` with time recovery, strength dependence, dishabituation (Rankin 2009 rules). Shadow, enters the `prior` seam. |
| Learning-rate control | fixed alpha_up 0.30, alpha_down 0.15 | LABEL-ONLY | `Neuromod`: RPE, ACh (expected uncertainty), NE (unexpected uncertainty) scale alpha and gain. Shadow. |
| Forgetting | global decay 0.98, prune, cap 256 | PARTIAL (crude) | `homeo`: synaptic scaling toward a set-point, SHY-style downscaling, replay schedule, sleep pressure (two-process). Shadow. |
| Health / load | reactive thresholds in `fas/world.py` | LABEL-ONLY | `Allostat`: Holt trend predictor with precision-weighted error. Shadow. |
| Appraisal | none (single slow route) | LABEL-ONLY | `DualRoute` (module + bench, not wired). |
| Not built | immune tolerance/resolution, STDP timing, criticality, spontaneous/default activity | open | see section 6 |

## 2b. Dream Daemon note (Project-Frankenstein, `services/dream_daemon.py`, 1668 lines, read not run)

Useful design points: sleep only after 20 min idle and CPU < 30%, 60 min/day budget, 6 h cooldown, three resumable interruptible phases (replay, synthesis, consolidation), E-PQ homeostasis pull toward targets (rate 0.15), memory boost +0.3 on replay-referenced items, decay 0.95, learned keep/compress/forget gate on >7-day-old unprotected memories (forget deletes). Taken into B4b: the evidence gate. Not taken: the idle/budget scheduling (my `SleepPressure` is a pressure model, not an idle detector), LLM synthesis phase, the learned gate.

## 3. What changed (files)

- New modules (stdlib only, seeded, snapshot/restore): `guest/opt/mgd/mgd_bio_ignition.py`, `mgd_bio_habit.py`, `mgd_bio_neuromod.py`, `mgd_bio_homeo.py` (incl. `dream_gate`), `mgd_bio_allostat.py`, `mgd_bio_appraisal.py` (not wired), `mgd_bio_stdp.py` (bench only, HARM), `mgd_bio_critical.py` (bench only, HARM), `mgd_bio_resolve.py` (bench only, NULL), `mgd_bio_spontaneous.py` (API only, PASS in a toy); `mgd_bio.py` now also carries the appraisal (shadow report, optional `on`) and the spontaneous API, glue `mgd_bio.py`.
- Edited: `guest/opt/mgd/mgd_gwt.py` (+41 lines): `Store._bio_get/_bio_save` (kv key `bio`), habit prior composition in `cycle`, `out["bio"]`, neuromod alpha scaling and `bio.after_learn`/`bio.homeo` in `learn_candidates`.
- Tests: `test_mgd_bio_{ignition,habit,neuromod,homeo,allostat,wiring}.py` (7+7+5+4+4+6), `tests/bio_check.sh`, bench `bio_bench.py`, ledger `GATES-BIO.md`.
- Not touched: `entityos-mgd/guest/opt/mgd/mgd-gui.py`, voice files, the parent session's `fas/eca.py` and `experiments/`.

Switches: `MGD_BIO=off|shadow` (master, default shadow); `MGD_BIO_<IGNITION|HABIT|NEUROMOD|HOMEO|ALLOSTAT>=off|shadow|on`. `off` is bit-identical to the old code (checked by the old suites). Shadow records into `cycle()["bio"]` and never changes selection or learning.
Rollback: nothing is deployed; to drop the work, delete the branch/worktree. In a deployment, `MGD_BIO=off` is the first switch, reverting the 41-line `mgd_gwt.py` edit the second.

## 4. Verification evidence (run 2026-12-05 after the full bench)

- B4b added after the main run: run separately (`b4b()`), merged into the JSON; the other entries come from the single full run.
- `bash tests/bio_check.sh` -> `BIO_UNITS_OK` (all unit suites pass).
- `pytest test_mgd_gwt*.py test_mgd_bio_*.py` -> 132 passed (old suites 99 + bio tests, incl. wiring).
- Bench: `docs/BIO_GWT_BENCH.json` holds B1-B6 plus B2b and the real-series B5 data.
- `GATES-BIO.md` (B1-B5) was written but never run through `frank-gate`; the numbers above are the evidence instead.

## 5. Note for the ECA iteration (parent session; ECA files not edited)

Toy dynamics (`bio_bench.py::b6`): A += 0.3*(2.5*drive - A); fire when armed and A >= 1.0; refractory 3; hysteresis re-arm at A <= 0.25.

| Variant | fires on a persistent failure in 100 steps | latency to a fire including a 2nd failure | noisy-TV fires |
|---|---|---|---|
| V0 hysteresis only (= the live latch) | 1 | never | 7.9 |
| V1 decaying post-fire threshold penalty (spike-frequency-adaptation-like) | 7 | 14 | 6.0 |
| V2 habituation of the repeated channel | 1 | never (1 at re-arm 0.3; the 0.25 asymptote is a toy artifact) | 7.9 (9.4 at 0.3) |

Both NULL by the pre-registered rule (F in [2,12] AND latency <= 5 AND noise <= baseline+2). V1 fixes "never retry" but a new failure waits for the retry cadence; V2 gives specificity but a continuously repeated stimulus never recovers. Untested candidate: a per-channel threshold penalty (adaptation attached to the channel that fired) = V1's retry plus V2's specificity. Locus-coeruleus-style gain on a corroborated change (Yu & Dayan 2005, Aston-Jones & Cohen 2005) is untested. Do not use the forecast alert to re-arm: it is weak on the real series. Details: shared notes `bio-to-eca-handover.md`.
Citations for this part that I did NOT verify: Benda & Herz 2003 (PMID 14577853) and Rodenkirch 2018 (both came from a ChatGPT hook).

## 6. Open items

- Immune tolerance/resolution, criticality (Beggs & Plenz), default/spontaneous activity: not built. Dual-route appraisal exists as a module and bench only; wiring needs a crude fast-flag source in the GWT (e.g. a keyword/severity prior) that does not exist yet.
- B1 attribution of the gain to the ignition nonlinearity is unproven (EMA baseline gets most of it).
- B2b parameter chosen post hoc; B3, B4 NULL; B5 does not transfer to the real RAM series.
- Quick and full bench numbers differ slightly (sampling); the JSON here is the full run.
- Cogitate 2025 (PMID 40307561) challenges key GNWT tenets (no ignition at stimulus offset); the ignition module has a finite dwell and makes no experience claim.
- `GATES-BIO.md` not run through `frank-gate`. Branch commits were made locally; nothing pushed; git identity is not configured in the worktree config (commits use `frank <f@l>` via `-c`).

## 7. Verified citations (PubMed checked; PMID, DOI)

Workspace/ignition: Dehaene 1998 9826734 (10.1073/pnas.95.24.14529); Dehaene 2003 12829797 (10.1073/pnas.1332574100); Dehaene & Changeux 2011 21521609 (10.1016/j.neuron.2011.03.018); Mashour 2020 32135090 (10.1016/j.neuron.2020.01.026); Del Cul 2007 17896866 (10.1371/journal.pbio.0050260); Sergent & Dehaene 2004 15482443 (10.1111/j.0956-7976.2004.00748.x); Desimone & Duncan 1995 7605061 (10.1146/annurev.ne.18.030195.001205); Wong & Wang 2006 16436619 (10.1523/JNEUROSCI.3733-05.2006); Deco & Jirsa 2012 22399758 (10.1523/JNEUROSCI.2523-11.2012); Tognoli & Kelso 2014 24411730 (10.1016/j.neuron.2013.12.022); Cogitate 2025 40307561 (10.1038/s41586-025-08888-1).
Habituation/neuromodulation: Rankin 2009 18854219 (10.1016/j.nlm.2008.09.012); Schultz 1997 9054347 (10.1126/science.275.5306.1593); Doya 2002 12371507 (10.1016/s0893-6080(02)00044-8); Yu & Dayan 2005 15944135 (10.1016/j.neuron.2005.04.026); Aston-Jones & Cohen 2005 16022602 (10.1146/annurev.neuro.28.061604.135709); Dayan & Huys 2009 19400722 (10.1146/annurev.neuro.051508.135607).
Homeostasis/sleep: Turrigiano 1998 9495341 (10.1038/36103); Turrigiano 2008 18984155 (10.1016/j.cell.2008.10.008); Zenke & Gerstner 2017 28093557 (10.1098/rstb.2016.0259); Tononi & Cirelli 2014 24411729 (10.1016/j.neuron.2013.12.025); Wilson & McNaughton 1994 8036517 (10.1126/science.8036517); Buzsaki 2015 26135716 (10.1002/hipo.22488); Diekelmann & Born 2010 20046194 (10.1038/nrn2762); McClelland 1995 7624455 (10.1037/0033-295X.102.3.419); Borbely 1982 7185792 (no DOI).
Allostasis/predictive coding: Craig 2002 12154366 (10.1038/nrn894); Sterling 2012 21684297 (10.1016/j.physbeh.2011.06.004); Seth 2013 24126130 (10.1016/j.tics.2013.09.007); Rao & Ballard 1999 10195184 (10.1038/4580); Friston 2010 20068583 (10.1038/nrn2787).
Open items' sources: LeDoux 2000 10845062 (10.1146/annurev.neuro.23.1.155); Sander 2005 15936172 (10.1016/j.neunet.2005.03.001); Phelps & LeDoux 2005 16242399 (10.1016/j.neuron.2005.09.025); Medzhitov 2008 18650913 (10.1038/nature07201); Tracey 2002 12490958 (10.1038/nature01321); Dantzer 2008 18073775 (10.1038/nrn2297); Bi & Poo 1998 9852584 (10.1523/JNEUROSCI.18-24-10464.1998); Beggs & Plenz 2003 14657176 (10.1523/JNEUROSCI.23-35-11167.2003); Raichle 2001 11209064 (10.1073/pnas.98.2.676).
Registry: PubMed (verification of title, first author, year per PMID; table in the shared notes `citations-verified.tsv`, 40 rows). Retraction/correction status was read from PubMed publication types only.

## 8. Independent review by the free pool (2026-12-06)

`frank-team audit --review` over the nine modules/bench at c9d0412: auditor 1 (nemotron-3-ultra-550b) returned 19 findings, auditor 2 (nemotron-3.5-lightning-30b) returned an empty answer; shortcut-debt ledger clean (0 markers). I checked each finding against the code. Valid and fixed: STDP trace kept presentations for 4x the credit horizon (now equal to the horizon) and a missing `dt == horizon` boundary test (added). Not valid on reading: "pend.remove while iterating" (iterates a filtered copy), "dream_gate mutates its input" (it copies the entry; the unit test asserts the input is unchanged), "self.last unguarded" (it is guarded), "allostat eta can be 0 below the limit" (ceil of a positive gap is >= 1), "appraisal re-admission after extinction expiry missed" (covered by a test). One finding concerns `mgd_gwt.read_for_scoring` vs `cycle` filtering by `learn_min`; that code predates this work and was not changed. B8 re-run after the fix: verdict unchanged.
