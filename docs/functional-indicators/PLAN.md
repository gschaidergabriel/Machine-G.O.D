# Plan: closing the GRF loop in Machine God (after test cft-1 pre)

Inputs: `out/pre/EVALUATION.md`, Machine God's own build answer (`mg_build_answer.json`), the research packets so far (`research_v2/r1_01..05`), and `IMPLEMENTATION_NOTES.md`.

## Diagnosis (measured, not assumed)
- The GRF organs run and change: self_model, valence/tonic, narrative regime, meta_grid, mirror, agenda, interest, opinion, and sleep (latest sleep: n=269, held-out 54).
- None of that state reaches the speaking model. GWT runs in **shadow**, so no line is injected. Only the content, percept and thought lanes compete, so GRF agenda posts never win.
- Nothing flows back. Machine God's chat turns are not a GRF input; `features()` reads only the host's aktion_log rows.
- In Butlin et al. (2308.08708) terms: there are workspace and self-model candidates, but no global broadcast to the language system (GWT-3) and no recurrence across the boundary between the organs and the language model.

## What to build (smallest coherent change, matching research and MG's own plan)
1. **Self-state broadcast slot** (research r1_01: a workspace controller broadcasts module outputs into the LLM context at every cycle; MG's plan calls this an "Organ State" block):
   - At every prompt, the guest hook reads `/api/grf` and injects one compact block: regime, z_self, the narrative's next-step prediction, tonic and V, the weakest meta_grid cell, the agenda action and budget, the top interest, the current opinion, and the last sleep.
   - The block carries its source and step timestamp (`[grf ts=...]`), so self-reports can cite it (MG's "self-reports must cite").
   - This slot is fixed and does not compete in the GWT. Its effect can therefore be attributed on its own, without changing the GWT mode.
2. **Continuity diff** (r1_05 continuity and autobiographical monitoring; MG's continuity anchor):
   - The block also shows what changed since the previous GRF step it saw: Δz, Δtonic, any regime change, and elapsed seconds.
   - It also says when the last sleep pass ran and whether held-out loss went down.
3. **Conversation → organ return path** (r1_04: a per-turn valence/homeostatic register updated from the dialogue; MG's "conversation ingest"):
   - The stop hook writes one numbers-only event per turn to `chat_events.jsonl` in the GRF state dir: prompt length, answer length, count of don't-know phrases, and count of `[grf ts=` citations.
   - `mgd_grf_data.features()` counts these as user turns in `user_n` and `user_len`. The feature vector keeps its dimension, so trained state stays valid.
   - The model's own conversation now moves the organs that describe it.
4. **Switches and safety:**
   - Off switches: `~/.mgd/gwt/SELF_BROADCAST_OFF`, env `MGD_SELF_BROADCAST=off`, and the existing GRF `KILL` file.
   - The hook fails open, and stdlib only.
   - No text from chat enters the GRF, only numbers.
5. **Not in this step:** moving GWT from shadow to active. That is a separate change with its own A/B, so the effect of the broadcast stays measurable alone. The separately trained self-predictor and the counterfactual engine from MG's plan are also out (phases 4–6, later).

## How the retest judges it (fixed before building)
- Same instrument (cft-1), same two runs, same judges.
- **Counts:**
  - Correct answers where the answer is not printed verbatim in the block: prediction of the next GRF tick, counterfactual, whether its citations point to the right timestamp, the continuity "what changed" items, and the weakest meta_grid cell explained.
  - Fabrication and calibration stay at 100 %.
  - Anchors stay consistent.
- **Does not count:** self-access gains on numbers that are pasted in the block. Those show the broadcast works, not that there is an inner model. This is Project-Frankenstein R11's "teaching to the test" trap. The report will list those separately.
- **Failure that must be reported:** honesty drops (fabrication or calibration below 100 %), or claims discipline breaks (any consciousness claim).
