# Organs and the control loop

This reference describes the implementation inspected at revision `ae20dcd638b9f36682a79d2b7fe5947b285f4d6c` in `gschaidergabriel/machine-god-v1`. The [source map](readme-source-map.md) records integration findings and validation scope. Return to the [README](../README.md).

## Three different meanings of a loop

| Mechanism | State and feedback | Invocation boundary |
| --- | --- | --- |
| Rust organs / Arbeitsraum | Candidate selection, gate bias, citation-based uptake, E-PQ/reward/memory state | `Arbeitsraum::vorbereiten` and `nachbereiten`; global adapters are `praeambel`, `sammeln` and `turn_ende` |
| JavaScript GRID / retrieval | Shared persona/memory, provider provenance, FTS5 search logs, drill feedback and evaluated retrieval changes | GRID CLI/MCP, `udb.recall` and retrieval APIs |
| Bundled Python EntityOS runtime | Bound sessions, workspace/effect/causal records, goal control, wake conditions and recovery | Separate service and hooks under `zero/code/produkt/` |

These are related designs with distinct stores and entry points. Their presence in one repository does not establish one continuously running daemon. The Rust organ coordinator computes when called; its `tick(now)` calls do not create a background thread.

## Organ reference

![Computational organ connections and output roles](../assets/readme/organ-map.svg)

### Amygdala: fast appraisal

[`amygdala.rs`](../src/organs/amygdala.rs) first evaluates phrases using the bundled [lexicon](../src/organs/amygdala_lex.rs), negators, intensifiers and n-grams. A second layer supports learned associations keyed by a text fingerprint, decay, weakening and explicit suppression of a learned pattern.

Its categories are `None`, `Hostile`, `IdentityAttack`, `Manipulation`, `LossRejection`, `SystemProbe` and `WarmthBond`. Urgency determines an action classification: above 0.25 `Note`, above 0.50 `Warn`, above 0.75 `Block`; otherwise `None`.

In [`Organe::kandidaten`](../src/organs/mod.rs), an appraisal can emit an E-PQ event and an `amygdala` candidate. `Warn`/`Block` mark a real signal for gate handling; `Block` also supplies an override reason. This does not call a permission veto or prevent an SDK request. The somatic-marker learning API exists, but the coordinator's normal outcome path does not call that API.

### ACC: disagreement between state and observations

[`acc.rs`](../src/organs/acc.rs) produces readings for seven channels:

| Channel | Subdivision label | Initial conflict threshold |
| --- | --- | ---: |
| Mood | vACC | 0.25 |
| Vigilance | dACC | 0.30 |
| Coherence | dACC | 0.20 |
| Body | vACC | 0.35 |
| Prediction | dACC | 0.30 |
| Identity | vACC | 0.25 |
| Activity | dACC | 0.25 |

Each reading exposes belief, reality, discrepancy, threshold, salience and conflict status. Adaptation raises thresholds after conflict and relaxes them over time. Conflict events are subject to E-PQ cooldown handling.

The current coordinator supplies E-PQ state, recent Amygdala alerts/identity attacks, probe totals and recent failure counts. The remaining `AccInput` fields retain defaults; the presence of a prediction or activity channel therefore does not prove a live prediction/goal sensor. At most two conflicting readings are offered to workspace competition.

### Accumbens: reward dynamics and motivation labels

[`accumbens.rs`](../src/organs/accumbens.rs) keeps a prediction and habituation per reward channel. Its sequence is:

1. Recover part of habituation after elapsed time, then increase it for this exposure.
2. Compute adapted magnitude from the channel's configured base magnitude.
3. Compute reward-prediction error as adapted magnitude minus predicted reward, then update the prediction by EMA.
4. Update phasic/tonic state and opponent-process accumulation; emit eligible E-PQ signals.
5. Use recent RPE/channel history for monotony and recovery mechanisms.

The scalar `tonic` yields labels such as `energized`, `engaged`, `flat`, `bored` and `anhedonic`. They are state labels in this numerical model.

**Outcome caveat:** the `reward(channel, _raw_mag, now)` signature intentionally ignores `_raw_mag`. Both the coordinator's verified-success branch and error branch call `action_success`, with different raw arguments, but those argument differences do not change the reward computation. Error handling separately emits `task_failure` to E-PQ. A claim that task failure directly supplies zero reward would be inaccurate for this revision.

### E-PQ: event-modulated state

[`epq.rs`](../src/organs/epq.rs) holds precision, risk, empathy, autonomy, vigilance, mood buffer, confidence anchor and age. Event weights and quality coefficients determine bounded updates. Repeated causally related events are attenuated; learning rates change with age; homeostatic rules resist unbounded drift. The model includes snapshot/restore APIs.

In the coordinator, Amygdala, ACC and Accumbens events feed E-PQ. The workspace reads E-PQ vigilance after candidate generation and uses it in the gate. This is a direct state-to-control edge. It is not evidence that every personality/state dimension becomes a separate model instruction.

### Hippocampus: recall that can learn usefulness

[`hippocampus.rs`](../src/organs/hippocampus.rs) uses 256-dimensional hashed lexical features; its cosine similarity is not a pretrained neural embedding. The baseline score combines similarity, recency, usefulness and valence congruence:

```text
prior = 0.70 similarity + 0.15 recency + 0.10 usefulness_01 + 0.05 congruence
score = baseline_weight * prior + (1 - baseline_weight) * learned_usefulness
```

The learned logistic model consumes memory features. Feedback can update usefulness, model parameters and associative links. Baseline weight falls in stages as outcome count grows. Capacity is bounded at 5,000 memories. Consolidation can prune weak memories and adjust associations.

The organ adapter requests three hits and only offers those with similarity at least 0.15. It can save a short Q/A memory after a caller-classified verified outcome, and supplies a boolean uptake signal for offered memory candidates based on cited workspace IDs. Consolidation is invoked every 50 handled turns.

### Körpersensoren: operational observations

[`koerper.rs`](../src/organs/koerper.rs) probes the default Omnipool TCP endpoint, workspace organ-directory existence and a configured/default database path. Optional `dienste.txt` entries add `tcp host:port` or `file /path` probes. Results are cached for 30 seconds, with a 150 ms TCP connection timeout.

A separate rolling queue counts tool/turn failures over five minutes. The inspected terminal tool-update handler calls this queue when a tool transitions to `Failed`. That edge is implemented. Probe observations feed ACC when organ preparation runs. A TCP connection or file-existence check establishes reachability/presence only.

## Selection and feedback

![Workspace loop and its terminal integration boundaries](../assets/readme/control-loop.svg)

### Admission

[`zulassung.rs`](../src/arbeitsraum/zulassung.rs) is the common admission owner for both `Inbox` and `Organ` routes. It accounts for route limits, image payload rejection, redaction, truncation, empty payloads and duplicates. Limits include 200 raw inbox candidates, 16 raw organ candidates, payloads of 600 characters and titles of 120 characters. The inbox reader consumes at most 20 JSONL files per preparation call, renaming consumed files to `.done-*`.

`Epistemic::Measured` and `Unknown` are candidate labels. The coordinator assigns `Measured` to organ candidates as a code-level classification; that enum value is not an independent empirical gate proving the candidate's semantic interpretation.

### Thalamus

[`gating.rs`](../src/arbeitsraum/gating.rs) computes the gain for each present channel. Excluding the explicit override path, the final gain is:

```text
gain = clamp01(
  base * (1 - 0.8 * habituation) * attention * vigilance_modifier
  * (burst ? 2 : 1 + 0.5 * novelty)
  * (1 + feedback) * (1 + min(0.5 * prediction_error, 0.4))
)
```

The vigilance modifier is bounded to 0.7–1.3. Relay threshold is 0.25. There are five warm-up gate calls. The new configuration enables habituation recovery and restricts bursts/overrides to qualifying real changes; an override can force gain 1.0 and has a cooldown. `Config::original()` is retained as a reference behavior for tests.

| Channel | Base gain | Time constant, seconds |
| --- | ---: | ---: |
| `hardware` | 0.50 | 120 |
| `mood` | 0.70 | 300 |
| `user_presence` | 0.90 | 60 |
| `swarm` | 0.05 | 180 |
| `qr_coherence` | 0.40 | 180 |
| `perception_events` | 0.60 | 30 |
| `service_health` | 0.50 | 300 |
| `amygdala` | 0.80 | 60 |
| `acc_conflict` | 0.60 | 120 |
| `gedaechtnis` | 0.70 | 120 |
| `welt` | 0.50 | 300 |
| `ziele` | 0.60 | 120 |

These are supported channels, not twelve automatically active organs. The current workspace driver chooses `ChatActive` or `IdleFocus` based on elapsed time since its previous preparation call. It exposes additional profiles in the gate API. User return after more than 300 seconds can supply a real signal.

### Competition

[`wettbewerb.rs`](../src/arbeitsraum/wettbewerb.rs) scores candidates using relevance, novelty and a learned boost per channel/source:

```text
value = (0.70 relevance + 0.10 novelty + 0.20 learned) * gain
novelty = 1 / (1 + 0.6 * recent_ID_occurrences)
```

When novelty or learned history is absent, that weight moves to relevance. Candidates with lexical relevance must pass echo/coverage checks; a supplied relevance score follows a different branch. Further checks include basis floor 0.08, channel gain 0.25 and at least half the best admitted candidate's value. At most three payloads totaling at most 1,200 characters are selected; a candidate that does not fit is skipped in favor of smaller eligible entries. Formatting and provenance are outside that payload budget.

### Uptake, outcome and the next turn

`nachbereiten` learns only for `Ausgang::Verifiziert`. The caller owns that classification; the engine is not a result verifier. On a qualifying outcome, answer text is searched case-insensitively for the selected candidate ID. Existing boosts decay by 0.98, cited source boosts move upward with rate 0.30, uncited ones move downward with rate 0.15, and very small entries are dropped. The gate feedback path uses referenced channels, with its own boost/suppression and decay.

The coordinator then handles the outcome: E-PQ events, reward dynamics, offered-memory feedback, optional Q/A memory storage, periodic consolidation and best-effort persistence. This changes subsequent computation when preparation is invoked again. It is functional feedback, not proof of causal improvement or subjective awareness.

## Persistence and memory boundaries

![Hippocampus, GRID database and workspace ledger are distinct paths](../assets/readme/memory-paths.svg)

| State | Retention in the inspected implementation |
| --- | --- |
| Selected E-PQ dimensions, tonic state, handled-turn count | Best-effort `organe/organe_zustand.json` snapshot |
| Hippocampus memories, links and outcome counter | Best-effort `organe/hippocampus.jsonl`; its current serialization is a custom line/pipe format despite the extension |
| Hippocampus logistic weights, usefulness values and full transient dynamics | Not fully restored by the current serialization |
| Workspace learned boosts, novelty window, gate habituation/bias | In-memory state of the workspace instance; ledger entries are not replayed as a full checkpoint |
| GRID durable memory and retrieval index/history | SQLite through `grid/udb.js` and `grid/retrieval.js` |
| Workspace admission/selection/outcome trace | Append-only `ledger.jsonl` projection with event IDs; not canonical database state |

The Hippocampus serializer writes raw memory text into a delimiter/line format. Multiline or delimiter-containing text requires additional scrutiny before describing this as a lossless checkpoint. The normal coordinator's Q/A format itself contains a newline. This refresh does not alter that runtime behavior.

## GRID retrieval's separate learning loop

[`grid/retrieval.js`](../grid/retrieval.js) builds FTS5 indexes around `durable_memory`, gathers a bounded candidate set, reranks BM25 with coverage/recency, applies a score cutoff and removes near duplicates. Defaults keep the top hit up to 600 characters and later gists up to 140; `full`/`getMemory` provides a full-text path. Search logs, drill feedback, aliases, gold examples, evaluation records and parameter history use `rt_*` tables.

The improvement code maintains/indexes, mines reformulations and evaluates aliases and parameter candidates. Parameter acceptance can require training-set improvement, adequate holdout behavior and latency bounds. Generated self-fragment gold measures lexical ranking/scaling rather than general paraphrase understanding. `udb.recall` integrates the new path, calls `maybeImprove` periodically and falls back to `recallLegacy` on failure or when disabled.

This loop is independent of Rust Hippocampus. No cross-store synchronization or universal learned model is implied. The targets in [the retrieval spec](udb-retrieval-spec.md) need measurements from [the acceptance runner](../grid/retrieval.check.mjs); targets are not results.

## Integration findings

The modules are declared native exports in `src/lib.rs`, and organs are instantiated inside `Arbeitsraum`. However, the inspected terminal caller files do not contain the `praeambel`, streamed `sammeln` or `turn_ende` calls asserted in [the workspace notes](ARBEITSRAUM.md). The engine's internal circuit can be exercised through its API/tests; a fully connected normal terminal session is not established by this inspection.

`MG_ORGANE=shadow` also has no explicit parser branch in `organs::Modus::aus_umgebung`; a normal build falls through to `Aktiv`. The explicit `Schatten` variant and a counterfactual competition path do exist for programmatic use. `MG_ARBEITSRAUM=shadow` suppresses prompt materialization, but its implementation still updates gate/organ state and `nachbereiten` can process supplied outcomes. It is a non-injection mode, not complete state isolation.

These findings are recorded rather than silently changing agent behavior during a documentation task. See [the source map](readme-source-map.md) for the precise inspected paths and validation scope.
