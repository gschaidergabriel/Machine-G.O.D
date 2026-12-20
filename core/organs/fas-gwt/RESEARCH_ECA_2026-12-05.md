# ECA research notes, 2026-12-05 (parent session bbc29341)

Question: how do open projects and papers decide WHEN an always-on agent acts without a prompt, and how do they show it beats a timer?
Status key: V = I checked the claim in the source text myself; C = reported by ChatGPT web research, not checked; D = found by search, not read.

## What decides "when" (mechanisms)
- V. Theater of Mind for LLMs (arXiv 2604.08206, 2026-04-09): workspace stagnation is detected by semantic entropy H(W) of the workspace; generation temperature T_gen = T_base + alpha * exp(-beta * H(W)), so low entropy (looping, redundancy) raises exploration. Seeded with a "Genesis State" at t = 0 because the system is otherwise dormant. (text lines 214-253 of the PDF)
- V. Heartbeat-Driven Autonomous Thinking Activity Scheduling (arXiv 2604.14178, 2026-03-28): a Heartbeat Scheduling Controller picks which thinking activity runs at each beat from the agent's own state; the policy is learned, not hard-coded. The beat itself is still a clock.
- C. TaCoS (arXiv 2406.01163): learns (action, time-to-next-decision) = pi(s); at matched interaction budgets it earned higher return than fixed intervals; noisier dynamics needed more wake-ups. Clearest "beats a timer" evidence, but in continuous control, not LLM agents.
- C. Alice (github LlmKira/Alice): six pressures update on cheap ticks, crossing a threshold triggers an action that relieves the pressure. No wasted-fire or timer comparison reported.
- C. Inner Thoughts (arXiv 2501.00383): stored thoughts are rescored as the conversation evolves; the top thought must clear a motivation threshold to take a turn and a higher one to interrupt. 82% preference vs next-speaker prediction. Needs incoming messages, so silence-time wake-ups are not covered.
- C. Lewis and Canamero robot (PMC5152795): deficits accumulate, a pleasure variable modulates cue weights; deaths in the hard arena 9/10 low fixed gain, 2/10 medium fixed gain, 5/10 modulated gain. Lesson: gain and persistence must be tuned; modulation is not automatically better.
- C. D2A desire-driven autonomy (arXiv 2412.06435): desires decay with probability p_d per step; advantage lost significance in the fixed-start test.
- D. Idle-triggered curiosity engine (Technical Disclosure Commons, 2026-06), Sophia (arXiv 2512.18202, curiosity + coherence + self-consistency reward), Szeider "What do LLM agents do when left alone" (arXiv 2509.21224), EILS homeostatic signals (arXiv 2512.22200), functional homeostasis under load (arXiv 2612.01076), GitHub: giansha/Global-Workspace-Agents, Zuga-Technologies/zugamind, MIAOMIAO-owo/wake-gate, muxueqingze/heartbeat-agent-framework.

## Failure modes named in the sources
- Noisy TV: an intrinsic signal that is unpredictable but uninformative attracts activation (ulissesflores/noisy-tv-measurement-channel, C/D). Our earlier toy benchmark had the opposite flaw: R shared `unresolved()` with the score, so the trigger knew the answer.
- Runaway or repetitive loops (HHVG: pure interestingness repeats), depressive drift of a self-driven loop (dev.to hiper2d, D), harmful unpredictable wake-ups where actions have side effects (OpenAI forum thread, D).

## What this means for ECA (design consequences, to be tested, not claimed)
1. The comparison that counts is fires-per-hour matched across triggers (TaCoS style): fixed timer, Poisson timer, plain threshold on one signal, ECA variants. Report useful-fire rate, wasted-fire rate, latency from event to first useful fire, and missed events.
2. The benchmark must contain a noisy-TV channel (high-variance, zero-information signal) and bursty event arrivals, and the trigger must not read the scoring variable.
3. Ablate each ECA part (hysteresis, refractory, fatigue, field coupling, re-entry) and add one candidate from the literature: an entropy/stagnation term (Theater of Mind) that raises drive when the system keeps producing the same state.
4. Real data beats toy data: the live world mode and initiative service (G4-G6) already produce real health-check transitions; replay them as the second benchmark.

## Correction and result (2026-12-05, after benchmark v2)
- Correction: only an ABSTAIN leaves ECA disarmed; a productive fire re-arms. An earlier free-pool digest claimed every fire disarms; measured wrong (fas/eca.py evaluate()).
- Variant R (incident backoff, delay min(64, 4*2^n) steps after an abstain, persisted in snapshot) is built and tested (tests/c18_retry.py).
- bench/bench_v2.py (frozen rule in bench/prereg.json), 300 paired episodes, synthetic: on fixable fault episodes latch resolves 0.0 and backoff 1.0 (the scenario encodes the abstain-deadlock by construction); timer resolves 0.72 but fires on every noisy-TV healthy episode (false diagnosis 1.0, 100 fires) vs 0.0 for latch/backoff; backoff spends 12 fires on never-fixable episodes (latch 3, timer 71). Promotion rule passes, but this shows R cures the deadlock, not that it beats latch on the real fault mix. Next: replay real mg_initiative world-mode transitions before any live shadow.
