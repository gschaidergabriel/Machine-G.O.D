# Global Workspace and FAS

Return to the [README](../README.md). The [organ/control reference](organs-and-control-loop.md) describes the native Rust engine. The [source map](readme-source-map.md) records its integration boundary.

## What Global Workspace means here

The shared workspace is a limited point of access: sources propose information, a selection mechanism decides what becomes available to the agent handling a turn, and later observations can affect subsequent selection. The implementation uses GWT-style stage names as a functional engineering model.

![Shared workspace access, capacity limit, broadcast and return paths](../assets/readme/global-workspace.svg)

| Stage | Native Rust Arbeitsraum | Companion FAS × EEA reference |
| --- | --- | --- |
| Proposal | Organ candidates and JSONL inbox entries | FAS candidate programs plus concept/evidence state |
| Attention/admission | One admission owner, channel gain, habituation, vigilance | Validated observations, concept-field probabilities, bounded drive accumulator |
| Competition | Relevance, novelty, learned boost × gain | Capability-bounded local evaluation; concept probability × whether the program changes local state |
| Selection | At most three payloads within 1,200 characters, or none | Best positive-scoring local program, or explicit abstention |
| Broadcast | A context block containing selected IDs and provenance | An event carrying the program packet, initial/result state and receipt |
| Uptake | Candidate-ID occurrence in supplied answer text | Local result-state digest recorded as an `UPTAKE` event |
| Re-entry | Gate/source feedback and organ outcome updates | Derived concept field, remaining candidate pool and bounded next ignition |
| Host boundary | Documented terminal adapters not found in inspected caller files | HostPort Pull/ACK and independent replay; production adapter remains external |

“Global” does not mean every model sees every memory. It refers to the common selected context in the relevant workspace. The Rust implementation materializes one prompt block; it does not implement unrestricted all-to-all access, and a broadcast does not override tool permissions. Selection, semantic truth, useful uptake and a verified external effect remain distinct.

## FAS: syntax, representation and execution

The [FAS-Claycode-3 project](https://github.com/gschaidergabriel/FAS-Claycode-3) was inspected at revision `1265b035e41e235f15e3e417e0dc90fac4a5cb43`. Its [language specification](https://github.com/gschaidergabriel/FAS-Claycode-3/blob/1265b035e41e235f15e3e417e0dc90fac4a5cb43/SPEC.md) and Python implementation provide the base language. Additional workspace/model features below were inspected in the separately supplied `Frankenstein_FAS_EEA_Complete_v0.5.zip`, version 2 of that supplied artifact.

![FAS encoding, bounded interpretation, replay and host boundary](../assets/readme/fas-path.svg)

| Representation | Meaning |
| --- | --- |
| Readable form | Named operations, prefix conditions, bounded repetition and concept references |
| Wire form | Concatenated triples drawn from `a`, `.` and `0` |
| Codebook | Shared, versioned mapping: 20 base language words and 27 concept values |
| Packet | Namespace/version plus codebook, wire and AST hashes |
| Execution | Typed AST interpreted in Python over a supplied state copy, with capability and step checks |
| Receipt | Content bindings for interpreter/codebook/program, input/output state, observations, grants, steps and events |
| Replay | Recompute with independently supplied grants and compare the receipt |

The wire string `a.0.aa0a.` decodes to `IF_TEST_FAIL RESTORE RECORD_FAILURE`. Other operations include `CHECKPOINT`, `REMEMBER`, `RECALL`, `SAY` and `SKIP`, with conditions such as `HEARD`, `KNOWN` and `HAS_VERIFIED`. The base runtime has a 4,096-step maximum and validates the required capabilities for the complete program. A failure discards the copied-state run.

`RESTORE` changes a symbolic revision in the interpreter's supplied state; `SAY` changes its local outbox. Neither is by itself a disk rollback, a network message or a production database mutation. A host adapter must explicitly interpret and admit external effects. Code hashes establish content agreement, not sender authentication. The system is a Python interpreter for a bounded language, not an arbitrary-Python execution pipeline.

## State-driven ignition in the v0.5 kit

The kit's `fas/workspace.py` implements a separate SQLite sidecar and local GWT sequence. Supported input categories include `AFFECT_CHANGED`, `MEMORY_ACTIVATED`, `MODEL_CONFLICT`, `PREDICTION_ERROR` and `WATCHDOG`. Evidence contributes concept weights; bounded affect and affinity modify a normalized concept distribution while retaining provenance.

For a non-watchdog observation, the drive combines change in the concept distribution and affect magnitude:

```text
shift = 0.5 * sum(abs(new_probability - old_probability))
drive = min(1, shift + 0.65 * abs(affect))   # zero when no concepts are active
q(t + dt) = drive + (q(t) - drive) * exp(-dt / tau)
```

The default on/off thresholds are 0.6/0.2, with `tau = 3` and a minimum interval of one logical-time unit. The implementation calculates when the accumulator can cross the on-threshold, checks arming, bounds and candidate availability, then evaluates a local ignition. The WATCHDOG-only branch records an event rather than replacing the concept drive with an invented thought.

`WorkspaceRunner` waits for incoming input, stop or the calculated due time. It bounds queue size, runtime, observations and ignitions; finalization persists HALT. Logical time maps from a monotonic clock and excludes downtime unless explicitly advanced. The runner does not call an LLM, poll the host or supply an unauthenticated organ sensor on its own.

The local sequence is `PROPOSAL → COMPETITION → SELECTION → BROADCAST → UPTAKE → REENTRY`, with `ABSTAIN` reachable. Each candidate is interpreted under supplied capabilities within aggregate step limits. A positive score depends on its concept probability and a changed **local interpreter state**, not an independently measured improvement in a real task.

## Learned macros and model adaptation

The base lexicon and the kit's adaptive overlay learn shortcuts for recurring programs. Versioned/pinned manifests bind a macro to its expansion. The v0.5 overlay path separates training and holdout corpora, accounts for manifest/frame bytes, and verifies lineage and local replay. Macro expansion preserves the existing base program; it does not establish invention of an unrestricted new grammar.

EEA diagnostic helpers include entropy, concept-field modulation, finite-difference interaction and a PID estimator over supplied rows. These are scoped to the implemented data and synthetic interventions; their presence does not prove universal emergence control or cybernetic consciousness.

The optional `fas_model` pipeline adds 27 triple tokens and two frame markers to a local model vocabulary, initializes new embedding/output rows, trains the new tails and exports checkpoints. The stored v0.5 quality report distinguishes 22 technical pipeline tests from language competence: its small demonstration model records 0/16 valid free translations in each tested direction and remains `trained_unvalidated`. This review did not train a model or rerun the optional Torch/Transformers tests.

## Compression: count the complete representation

The FAS project's recorded results distinguish a successful short pilot from the complete corpus:

| Reported case | FAS | Controlled English | Interpretation |
| --- | ---: | ---: | --- |
| Original recovery body, bytes | 9 | 87 | Body only; excludes codebook and packet overhead |
| Original recovery, tokens | 8 | 17 | Reported for both `cl100k_base` and `o200k_base` |
| Corpus bytes | 3,726 | 10,499 | The symbolic form uses fewer bytes |
| Corpus tokens | 2,178 | 2,136 | The symbolic form uses slightly more tokens under those reported tokenizers |

The recorded canonical codebook is 2,007 bytes; the fully bound pilot packet is 308 bytes. Shared dictionaries can amortize cost, but one cannot infer token savings from alphabet size or byte savings alone. Native FAS IDs are not automatically the token IDs of another LLM. These figures come from the FAS repository's recorded research; token-count benchmarks were not rerun during this documentation refresh.

## Host integration: the intended boundary

The companion `HostPort` exposes pending events, complete provenance bundles and explicit acknowledgements. A recipient can independently replay the program under its own grants, compare the result state and then decide whether to accept an observation. ACK and content hashes do not authenticate a host or prove a production mutation. The sidecar explicitly refuses to masquerade as an existing production UnifiedDB.

A Machine God adapter would need to map authenticated organ/state events into observations, provide approved candidate programs, carry selected broadcasts to a consumer and return bounded outcome evidence. No such adapter was found in the inspected Rust workspace coordinator. The FAS companion is therefore described as an implemented local reference and an integration target, not as an already running Machine God organ.

## Verification performed in this review

After materializing the complete supplied kit and its fixtures, the review ran:

```sh
python -m unittest discover -s tests -v
python demo_complete.py
python demo_async.py
```

Result: **104 tests passed** under the review environment's Python 3.12; both demos exited successfully. The base GitHub FAS pilot demo was also executed and returned the documented wire body and recovery/failure state. Initial runs on a selectively extracted fixture set failed for missing example/archive files; the complete-fixture run above is the reported result.

These checks verify the local core/reference behaviors exercised by those tests. They do not verify Rust terminal wiring, production mutations, model translation quality or new compression/performance claims.
