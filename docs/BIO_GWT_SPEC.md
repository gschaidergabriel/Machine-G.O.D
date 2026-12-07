# Bio-GWT: biologically grounded mechanisms for the Machine God workspace and organs

Status: SHADOW. Functional language only. Nothing here claims or measures consciousness or sentience.
Branch `bio/gwt-biology` (worktree of entityos-mgd). Citations are PubMed-checked, list in `docs/BIO_GWT_STATUS.md` and
`~/.config/Claude/side-session-notes/local_45248f0b-8daa-49dc-b60d-901b51c62933/citations-verified.tsv` (PMID, DOI, title).

## Rule for every mechanism

A biologically motivated change counts only if (1) its unit properties hold (tests `test_mgd_bio_*.py`), and (2) the pre-registered
bench (`bio_bench.py`) shows it helps or does no harm against the unchanged baseline. A null result is reported as null.
Every mechanism is a separate module, stdlib only, deterministic under a seed, switchable: `MGD_BIO=off|shadow|on` (master),
`MGD_BIO_<NAME>=off|shadow|on` (NAME in IGNITION HABIT NEUROMOD HOMEO ALLOSTAT). Default is `shadow`: computed and recorded
in `cycle()["bio"]`, never changes what the GWT selects or learns. `on` changes behaviour. `off` is bit-identical to the old code.

## Mechanisms, literature, and what the old code did

| Module | Biological principle (verified source) | Old Machine God code | Gap class |
|---|---|---|---|
| `mgd_bio_ignition.py` | Global workspace ignition: nonlinear all-or-none threshold with recurrent amplification and late sustained activity (Dehaene, Kerszberg, Changeux 1998 PMID 9826734; Dehaene, Sergent, Changeux 2003 PMID 12829797; Del Cul 2007 PMID 17896866; Sergent & Dehaene 2004 PMID 15482443; review Dehaene & Changeux 2011 PMID 21521609; Mashour 2020 PMID 32135090). Competition by mutual inhibition and evidence integration in recurrent networks (Wong & Wang 2006 PMID 16436619; biased competition Desimone & Duncan 1995 PMID 7605061). Metastability: dwell then switch (Tognoli & Kelso 2014 PMID 24411730; Deco & Jirsa 2012 PMID 22399758). | `compete()`: memoryless per-turn scores, 4 hard hurdles, relative 0.5 of best, cap 3. No integration over turns, no lateral inhibition, no dwell, no lockout. | PARTIAL (competition real, ignition label-only) |
| `mgd_bio_habit.py` | Habituation behavioural rules: response decrement, spontaneous recovery, faster with frequent stimulation, stimulus specificity, weaker stimuli habituate more, dishabituation (Rankin et al. 2009 PMID 18854219). | `novelty()` = 1/(1+0.6 n) over a count window of 50: decrement + specificity only; no time recovery, no dishabituation. Weight 0.10. | PARTIAL |
| `mgd_bio_neuromod.py` | Neuromodulators as meta-parameters (Doya 2002 PMID 12371507). Dopamine = reward prediction error (Schultz, Dayan, Montague 1997 PMID 9054347). Expected vs unexpected uncertainty as ACh vs NE; unexpected uncertainty resets and speeds learning (Yu & Dayan 2005 PMID 15944135). Adaptive gain, exploit/explore (Aston-Jones & Cohen 2005 PMID 16022602). Serotonin in affective control (Dayan & Huys 2009 PMID 19400722). | fixed `alpha_up .30 / alpha_down .15`, `decay .98`. EPQ `dopamin.py` exists (inventory notes) but does not touch the GWT learning rate. | LABEL-ONLY for the GWT |
| `mgd_bio_homeo.py` | Synaptic scaling keeps activity near a set-point and preserves relative strengths (Turrigiano 1998 PMID 9495341; Turrigiano 2008 PMID 18984155); Hebbian learning needs compensatory processes (Zenke & Gerstner 2017 PMID 28093557). Sleep: synaptic downscaling (Tononi & Cirelli 2014 PMID 24411729), reactivation/replay (Wilson & McNaughton 1994 PMID 8036517; Buzsaki 2015 PMID 26135716), consolidation (Diekelmann & Born 2010 PMID 20046194), complementary learning systems with interleaving (McClelland et al. 1995 PMID 7624455), two-process sleep regulation S/C (Borbely 1982 PMID 7185792). | boosts: global decay .98 per learned turn, prune < keep_min, cap 256. No set-point, no sleep, no replay. | PARTIAL (decay/prune are crude forgetting) |
| `mgd_bio_allostat.py` | Interoception and allostasis: regulate by predicting need, not reacting to a threshold (Craig 2002 PMID 12154366; Sterling 2012 PMID 21684297; Seth 2013 PMID 24126130). Predictive coding: precision-weighted prediction error (Rao & Ballard 1999 PMID 10195184; Friston 2010 PMID 20068583). | `fas/world.py` health checks are reactive thresholds (inventory). | LABEL-ONLY |

Not built in this pass (kept as open, reasons in the status file): amygdala dual-route appraisal (LeDoux 2000 PMID 10845062; Sander et al.
2005 PMID 15936172; Phelps & LeDoux 2005 PMID 16242399), immune tolerance/resolution (Medzhitov 2008 PMID 18650913; Tracey 2002
PMID 12490958; sickness behaviour Dantzer 2008 PMID 18073775), STDP timing (Bi & Poo 1998 PMID 9852584), criticality (Beggs & Plenz 2003 PMID 14657176;
Phase 2 candidate), spontaneous/default activity (Raichle 2001 PMID 11209064; Phase 2).

Caveat that is part of the science: the 2025 adversarial collaboration reports that the data "substantially challenge key tenets" of GNWT
(general lack of ignition at stimulus offset, limited prefrontal representation of some conscious dimensions) (Cogitate Consortium, Nature 2025,
PMID 40307561, DOI 10.1038/s41586-025-08888-1). So the ignition module has a finite dwell time and does NOT model offset ignition or any claim about
experience. It is an engineering borrow: nonlinear thresholding + evidence integration + lockout.

## Interfaces (the tests in `test_mgd_bio_*.py` are the contract)

`Ignition(k_leak, w_self, beta, theta, tau_adapt, g_adapt, noise, seed)`: `step(inputs:{id:float}) -> {"x":{id:float},"active":[ids by x desc with x>=theta],"ignited_now":[ids]}`, `reset()`, `snapshot()`, `restore(d)`.
`Habituation(a, tau_rec, dishab, floor)`: `gain(cid,t)`, `present(cid,t,strength=1.0)->gain used`, `dishabituate(t,strength)`, `snapshot()`, `restore(d)`.
`Neuromod()`: `observe(predicted, outcome) -> {"rpe","da_phasic","ne","ach","alpha_scale"}`, `alpha_scale()`, `gain()`, `snapshot()`, `restore(d)`.
`synaptic_scale(boosts, target_mean, rate=0.5, cap=1.0)`, `shy_downscale(boosts, factor=0.8, prune_below=0.02)`, `SleepPressure(...)`, `replay_schedule(episodes, k, rng)`.
`Allostat(alpha, beta, horizon, limit, z_alert)`: `observe(x) -> {"pred","err","z","eta","alert"}`.

## Pre-registered bench (written before any bench run; `bio_bench.py`, fixed seeds, results in `docs/BIO_GWT_BENCH.json`)

Baseline = the unchanged Machine God mechanism or the plain reactive rule. All numbers are on synthetic tasks with a known truth: they test
the engineering function, not any claim about brains.

- **B1 ignition / evidence integration.** 500 streams of 30 turns, candidates a (mean 0.35) and b (mean 0.20), per-turn noise sd 0.25, clipped at 0.
  Metrics: accuracy of final winner = a; flicker = mean number of changes of top candidate per stream. Baseline: per-turn argmax of the same inputs.
  PASS if accuracy(ignition) >= accuracy(baseline) + 0.05 AND flicker(ignition) <= 0.5 * flicker(baseline).
  HARM if accuracy(ignition) < accuracy(baseline) - 0.02 (then it stays off).
- **B2 habituation.** 400 turns; an ambient candidate repeated every turn plus a rare informative candidate (p=0.05 per turn) that is stronger. Metric: share of
  broadcast slots taken by the ambient candidate, and rare-candidate hit rate. Baseline: old novelty term. PASS if ambient share drops >= 20% relative and rare hit rate does not fall.
- **B3 neuromodulated learning rate.** Two-armed non-stationary bandit through `mgd_gwt.apply_reward` shared maths: reward arm swaps at turn 200 (of 400), 200 seeds.
  Metric: mean selection accuracy in turns 201-260. Baseline alpha fixed. PASS if gain >= +0.05 absolute; stationary control (no swap) must lose <= 0.01.
- **B4 homeostasis + sleep.** 600 learned turns where the useful candidate set drifts; boosts with and without scaling/sleep. Metrics: boost-table size, top-1 share of total boost (lock-in),
  Spearman correlation between boost and true utility at the end. PASS if lock-in share falls and correlation is >= baseline - 0.02 with a smaller table.
- **B5 allostasis.** Synthetic load series (AR(1) + slow ramps toward a limit, 200 episodes) and, if available, a recorded real load series. Metrics: lead time before the
  reactive threshold crossing, false alert rate on non-breaching episodes. PASS if median lead >= 3 steps and false alert rate <= 2%.

Verdict per mechanism: PASS / NULL (no difference within noise) / HARM. Only PASS may be proposed for `on`; NULL and HARM stay `shadow`/`off`.

## Pre-registered B6 (added 2026-12-05 after the parent session reported the live ECA latch; written BEFORE the B6 run)

Toy of the latch dynamics only, not the real `fas/eca.py` (owned by another session). A += 0.3*(2.5*drive - A); fire when armed and A >= 1.0; refractory 3 steps; baseline re-arms at A <= 0.25 (hysteresis).
Persistent failure = channel `f` strength 1 for 200 steps; at t=100 a second failure `g` (strength 1) starts. Noisy TV = 200 steps of bursts (p=0.3) on a fresh channel id each time.
Variants: V0 hysteresis only (baseline). V1 spike-frequency-adaptation-like decaying post-fire threshold penalty (theta = 1 + pen; pen += 3 per fire; tau 15; no armed flag; Benda & Herz 2003, PMID 14577853, per the parent's note, not re-verified here).
V2 habituation of the repeated channel (`mgd_bio_habit`, a=0.6, tau_rec 30, strength 1, dishabituation by new channels) feeding the same hysteresis.
Metrics: F = fires on `f` in 100 steps before `g`; L = steps from `g` onset to a fire attributed to `g` (None = never in 100); N = fires in the noisy-TV run.
PASS(variant) iff 2 <= F <= 12 AND L <= 5 AND N <= N(V0) + 2. Else NULL; HARM iff N > N(V0) + 5.
Clarifications made after the first B6 look (a toy artifact, criteria numbers unchanged): attribution is by SET (a fire counts for every channel with contribution >= 0.5 x the largest; the first version broke ties to `f`), and the re-arm threshold sits exactly on V2's asymptote (A -> 2.5 x 0.1 = 0.25), so a sensitivity run with re-arm 0.3 is reported next to the pre-registered 0.25.

## Pre-registered B4b (added 2026-12-05 after reading the Project-Frankenstein Dream Daemon; written BEFORE the B4b run)

Source idea (repo gschaidergabriel/Project-Frankenstein, `services/dream_daemon.py`, read by me, not run): sleep-analogue consolidation in three interruptible phases (replay, synthesis, consolidation) gated by idle time, a daily budget and a cooldown;
consolidation boosts memories referenced by the replay and applies a keep / compress / forget gate (by age, access count, confidence) to old unprotected memories, where "forget" deletes. The daemon's gate is a learned network; mine is a fixed rule (caveat).
Why it targets B4: B4 was NULL only because the table did not shrink (lock-in and correlation had improved). The B4 sleep step downscaled and pruned by magnitude only; it never used per-entry evidence (n, rewarded).
Variant `dream`: the existing B4 bio path (scaling + replay + SHY downscale) plus `dream_gate(entries, min_n=4, forget_prec=0.25, compress_prec=0.45)` run once per sleep: for entries with n >= min_n, precision = rewarded/n; precision < forget_prec -> delete; < compress_prec -> boost *= 0.5; else keep.
Parameters are fixed here and not tuned. Fresh seeds 2000..2039 (B4 used 0..39). Reported next to: baseline (no bio) and B4 bio (no gate) on the SAME seeds.
Verdict rule identical to B4: PASS iff lock-in(dream) < lock-in(base) AND spearman(dream) >= spearman(base) - 0.02 AND table size(dream) < size(base). HARM iff spearman(dream) < spearman(base) - 0.10. Else NULL.
Not claimed: that this equals the daemon's behaviour; a PASS only says a per-entry evidence gate fixes the table-size criterion in this synthetic drift task.

## Pre-registered B7 (added 2026-12-06; written BEFORE the B7 run): dual-route appraisal

Principle: a fast, coarse route (amygdala, low road) flags potentially critical stimuli before the slow, accurate cortical route has finished; the slow route then confirms or corrects (LeDoux 2000 PMID 10845062; Sander et al. 2005 PMID 15936172; Phelps & LeDoux 2005 PMID 16242399).
Module `mgd_bio_appraisal.py`: `DualRoute(window=4)`. Each turn it takes `fast` ({id: bool} crude flag) and `slow_active` (ids the slow route has ignited). A flagged id is admitted PROVISIONALLY at once; it is retracted when `window` turns pass without the slow route confirming it; confirmed ids stay as long as the slow route holds them. `step(fast, slow_active) -> {"active", "provisional", "retracted"}`; `reset`, `snapshot`, `restore`.
Bench (synthetic, fixed seeds 7000..7399, 40 turns): critical candidate `crit` starts at turn t0 in 5..25, slow input mean 0.6 (noise sd 0.25), fast flag fires with p=0.9 once it starts; a lookalike `decoy` starts at a different t0, slow input mean 0.1 and fast flag p=1.0; 4 noise candidates, mean 0.05, flag p=0.05 per turn. Slow route = `Ignition` with default parameters (unchanged). Baseline = slow route only.
Metrics: L = turns from onset to the first turn the id is in the broadcast set (crit); R = fraction of streams where the decoy is still in the broadcast set at onset+window+1 .. onset+window+5 (retained false alarm); T = mean turns the decoy spends in the broadcast set (transient cost).
PASS iff median L(dual) <= 0.5 * median L(slow) AND R(dual) <= R(slow) + 0.02 AND T(dual) <= window + R-related slack of 1 turn (T <= window + 1). HARM iff R(dual) > R(slow) + 0.10. Else NULL. If the slow route already ignites within 2 turns, the NULL stands (nothing to gain).
Not claimed: any amygdala function, fear or emotion; only the engineering pattern "fast provisional admission, slow confirmation".

B7 first run (pre-registered v1, 2026-12-06): HARM. Median latency 5 -> 0 turns (the fast route works), but the lookalike decoy, flagged every turn, is re-admitted the moment it is retracted and stays in the broadcast for 25.2 turns on average, versus 0 for the slow route; retained false alarm 0 -> 1.0. The design flaw is mine: the fast route has no extinction. The HARM verdict for v1 stands and v1 stays off.

## Pre-registered B7b (written AFTER seeing the B7 HARM, BEFORE the B7b run; labelled post hoc)

Added `DualRoute(window, extinction=15)`: after an id is retracted it is ignored by the fast route (extinguished) until the slow route confirms it, or `extinction` turns have passed (spontaneous recovery), whichever is first (extinction learning with partial recovery: Phelps & LeDoux 2005 PMID 16242399; Rankin 2009 PMID 18854219 for the recovery rule). `extinction=0` is the unchanged v1 behaviour.
Same stream generator and seeds as B7 (7000..7399). Same L and R criteria; the transient-cost criterion is relaxed to T <= 2*(window+1) = 10 because one recovery re-admission is allowed by design. PASS iff median L <= 0.5 * L(slow) AND R(dual) <= R(slow) + 0.02 AND T <= 10; HARM iff R > R(slow)+0.10.
Reporting-only side metric (no verdict): reappearance. In an extra 400 streams (seeds 7400..7799) the decoy id becomes truly critical 15 turns after its onset (slow input mean 0.6); report the median latency to the broadcast for that id, dual vs slow, to expose what extinction costs.

B7b result (2026-12-06): PASS (post hoc design). Median latency 5 -> 0; retained false alarm 0 -> 0; decoy transient 8.1 turns (limit 10). Side metric (reporting only): reappearing decoy median latency to broadcast 0 (v1, because it never left) vs 5 turns (extinction 15); the slow-route reference is uninformative there (60 = never), because `crit` is active and the ignition's lateral inhibition suppresses the reappeared decoy; do not read it as slow-route failure on its own. Cost of extinction = a few turns' delay on a falsely-flagged id that turns real.

## Pre-registered B8 (2026-12-06, written BEFORE the B8 run): spike-timing-like eligibility for delayed feedback

Principle: plasticity depends on the precise order and interval of pre- and post-synaptic activity; causal order potentiates, anti-causal order does not (Bi & Poo 1998 PMID 9852584). Engineering reading: when feedback arrives some turns after a candidate was broadcast, credit the candidates broadcast shortly BEFORE the feedback, weighted by exp(-dt/tau), and none broadcast after it.
Module `mgd_bio_stdp.py`: `Trace(tau=3.0, horizon=8)`: `present(cid, t)`; `credit(t_fb) -> {cid: weight}` over presentations with 0 < t_fb - t_pres <= horizon (weights normalised to sum 1; a presentation at or after t_fb gets nothing); `reset`, `snapshot`, `restore`.
Bench (synthetic, seeds 8000..8199, 600 turns): each turn one of two candidates is shown (epsilon-greedy on the boost table, epsilon 0.3, ties random); a = good (reward 1 w.p. 0.8), b = bad (reward 1 w.p. 0.2); the feedback for turn t arrives at turn t+d, d uniform in {1,2,3}. Learner uses the shared `mgd_gwt.apply_credit` maths (alpha_up/down from PARAMS), one boost per candidate.
Baseline: credit goes to the candidate shown on the turn the feedback ARRIVES. Bio: credit by `Trace` weights at the arrival turn (feedback value spread over the credited candidates by weight).
Metric: share of turns 401..600 in which the greedy choice is `a`. PASS iff bio >= baseline + 0.05 AND, in a control with d = 0 (immediate feedback), bio >= baseline - 0.01. HARM iff the control loses > 0.03. Else NULL.

B8 result (2026-12-06): HARM, as pre-registered (tau=3). Delayed feedback: baseline 0.678, trace 0.870; but the immediate-feedback control drops 0.997 -> 0.878 (limit -0.01 / harm -0.03): a fixed decay window smears credit over earlier turns when the feedback was in fact immediate.
Exploratory only (not for the verdict; sweep over tau and an extra fixed lag-1 baseline added after seeing the result): tau 0.3 -> delayed 0.893 / immediate 0.996; tau 1.0 -> 0.916 / 0.981; tau 3.0 -> 0.873 / 0.879; credit the turn before the feedback (lag-1) -> 0.889 / 0.465. So the large delayed-feedback gain over the naive baseline is mostly "the naive baseline can never be right when the delay is >= 1"; a short window beats a fixed lag guess only by about +0.03 and costs -0.015 on immediate feedback. No evidence here that a spike-timing window is better than tagging feedback with the turn it refers to (the robust fix, not built). Stays off.

## Pre-registered B9 and B10 (2026-12-06, written BEFORE their runs)

**B9 turn-tagged feedback (the robust fix suggested by the B8 result).** Feedback carries the id of the turn it refers to, so credit goes to exactly the candidate shown then (no decay window). Same generator, seeds and metric as B8 (`_delayed`, seeds 8000..8199, accuracy over turns 401..600). PASS iff accuracy(tagged, delay 1-3) >= accuracy(naive arrival-credit) + 0.05 AND accuracy(tagged, delay 0) >= accuracy(naive, delay 0) - 0.01. Also reported: the lag-1 baseline and the B8 trace (tau 1) on the same seeds.

**B10 criticality-tuned gain (Beggs & Plenz 2003 PMID 14657176; Deco & Jirsa 2012 PMID 22399758 for the "operate near the critical point" idea; engineering reading only, no claim about brains).**
Module `mgd_bio_critical.py`: `Branching(window=200)`: `observe(n_active)` appends the number of active units per step; `sigma()` = branching-ratio estimate = sum(A[t+1] for t with A[t]>0) / sum(A[t] for t with A[t]>0) over the last `window` steps (None until 10 such steps). `GainControl(target=1.0, rate=0.05, lo=0.3, hi=3.0)`: `update(sigma_hat) -> gain`, with gain *= exp(rate*(target - sigma_hat)) clipped to [lo, hi]; `reset/snapshot/restore`.
Bench (toy branching network, seeds 9000..9099, 1500 steps): N=200 units; each active unit activates each of 5 potential children (random units) with probability p = gain * s / 5, where s is the environmental coupling (true branching ratio = gain * s, saturating at N); a small external drive adds Poisson(0.5) random activations per step so activity never dies out for good. s = 0.8 for steps < 500, 1.25 for 500..999, 0.7 for >= 1000 (drift). Baseline: gain fixed at 1.0. Control: gain updated every step from `Branching.sigma()`.
Metrics over steps >= 100: in_band = fraction of steps with sigma_true = gain*s in [0.85, 1.15]; saturated = fraction of steps with activity >= 0.5*N; silent = fraction of steps with activity <= 1.
PASS iff in_band(control) >= in_band(base) + 0.20 AND saturated(control) <= saturated(base) AND silent(control) <= silent(base) + 0.02. HARM iff saturated(control) > saturated(base) + 0.05. Else NULL.
Caveat noted before the run: branching-ratio estimates are biased by subsampling and by the external drive (Priesemann 2009-2014 line of work, not verified here); the toy has full observation, so a PASS is no evidence for real systems.

B9 result (2026-12-06): PASS. Delayed feedback: naive arrival-credit 0.678, turn-tagged 0.995; immediate control identical (0.997). Reported on the same seeds: lag-1 guess 0.881, decay trace tau 1 0.912. So tagging feedback with the turn it refers to is the robust fix; a spike-timing-like window is not needed. Note this is a property of the toy (exact credit when the source is known); the engineering question is only whether real feedback in the GWT can carry the turn id.
B10 result (2026-12-06): HARM, parameters as pre-registered (rate 0.05, window 200). In-band 0.00 -> 0.53 and silent 0.33 -> 0.10, but saturated (activity >= 0.5 N) 0.002 -> 0.256: the integral controller with a 200-step estimator delay overshoots into runaway after the coupling steps up. Exploratory only (not for the verdict): rate 0.01 -> in-band 0.39 / saturated 0.22 / silent 0.21; rate 0.003 -> 0.05 / 0.05 / 0.28. Slower control trades the runaway for little benefit; this toy does not support a criticality controller. Module built by a free-pool agent (nemotron-3-ultra-550b), checked by me against this spec. Stays off.

## Pre-registered B11 and B12 (2026-12-06, written BEFORE their runs)

**B11 inflammation-like resolution and tolerance for alert streams (Medzhitov 2008 PMID 18650913: inflammation has active resolution; Tracey 2002 PMID 12490958: negative-feedback reflex limiting the response; Rankin 2009 PMID 18854219 for tolerance as habituation; engineering reading only).**
Module `mgd_bio_resolve.py`: `Resolver(tau_i=5.0, tau_t=60.0, tol=0.5, res=3.0, k=0.2, hi=1.5, lo=0.5, quiet=0.3)`, state I (inflammation level), T (tolerance trace), active flag. `step(s) -> {"event": None|"alert"|"resolved", "eff", "I", "T"}` with, in this order: (1) decay = exp(-1/tau_i), or exp(-res/tau_i) when s < quiet (active resolution = faster return); (2) I = I*decay + s - k*max(0, I - 1.0) (anti-inflammatory negative feedback on the excess above 1.0); I >= 0; (3) T += (I - T)/tau_t; (4) eff = I - tol*T; (5) if not active and eff >= hi -> event "alert", active = True; elif active and eff <= lo -> event "resolved", active = False. `reset/snapshot/restore`.
Bench (seeds 11000..11299, 300 steps, background stimulus 0.3 + gauss sd 0.1 clipped >= 0): REAL = one incident of 20 steps at 2.0 + noise starting at a random step in 40..120; FLAP = in separate streams, 60 steps of 1-step spikes of 2.5 every 6th step from a random start in 40..120 (an alert storm of short blips); CHRONIC = separate streams where the background level is 0.8 + gauss sd 0.2 for the whole run. Baseline: an alert whenever raw s >= 1.5 with a cooldown of 5 steps; "resolved" = first step after the incident where raw s < 0.5.
Metrics: REAL detect (>= 1 alert within the incident window + 10) and latency L (steps from onset to first alert); time to "resolved" after the incident end (Q); FLAP alerts S; CHRONIC alerts C.
PASS iff detect(bio) >= 0.98 AND L(bio) <= L(base) + 1 AND S(bio) <= 0.5 * S(base) AND C(bio) <= C(base) AND Q(bio) <= Q(base) + 2. HARM iff detect(bio) < 0.9 (an incident was missed). Else NULL.

**B12 spontaneous (default-mode-like) activity (Raichle 2001 PMID 11209064; engineering reading: low-rate internally driven candidate surfacing when the foreground is idle, never when busy).**
Module `mgd_bio_spontaneous.py`: `Spontaneous(rate=0.15, refractory=5, busy=0.8, seed=0)`; `step(memory, load) -> id|None` where memory = {id: score} and load in [0,1]. Rules: emits nothing when load >= busy or within `refractory` steps of the last emission; otherwise emits with probability rate*(1-load)**2; the id is drawn with weight (score + 0.05) / (1 + n_recent[id]) where n_recent counts emissions of that id decayed by 0.9 per step (novelty); `reset/snapshot/restore`; deterministic under the seed.
Bench (seeds 12000..12199, 400 steps): memory of 40 ids: 10 "hidden useful" with score 0.30, 30 junk with score 0.10 (neither is ever chosen by the foreground); load alternates 50 busy steps (0.9) and 50 idle steps (0.05). Baseline: the same rate/refractory/busy rules but the id drawn uniformly. Metrics: useful_share = fraction of emissions that are hidden-useful; coverage = number of distinct hidden-useful ids emitted; intrusions = emissions during busy steps.
PASS iff intrusions == 0 AND useful_share(bio) >= useful_share(base) + 0.15 AND coverage(bio) >= coverage(base). Else NULL. HARM iff intrusions > 0.
Caveat noted before the run: the toy gives the score prior a real signal, so a PASS only shows the surfacing rule does not waste it and respects the busy gate; it is not evidence that unprompted activity is useful in the live GWT. This overlaps the parent session's ECA work, which is not touched.

B11 result (2026-12-06): NULL (not HARM: detection 1.0, latency 0). Resolver vs fixed threshold with cooldown: flap alerts 7.9 vs 10.0 (needed <= 5.0), chronic-background alerts 2.17 vs 0.07 (worse), delay to "resolved" 2.5 vs 0.02 steps (limit +2). Reading: with tau_i = 5 the leaky integrator accumulates a sustained stimulus to about 5x its level, so a chronic 0.8 background ends above the alert threshold (tolerance subtracts only 0.5*T, T tracking I); blips are only partly suppressed. The pre-registered parameters are not tuned; the module is a faithful implementation of the spec, written by a free-pool agent and checked line by line against it. Stays off.
B12 result (2026-12-06): PASS. Useful-share of surfaced candidates 0.253 (uniform draw) -> 0.435; hidden-useful ids covered 3.7 -> 5.5 of 10 per run; busy-step intrusions 0 and 0. Caveat as pre-registered: the prior carries a real signal in this toy. Module by a free-pool agent; I added a float-rounding fallback in the weighted draw (the draw could return None when r landed past the last cumulative sum), tests still pass.
