# FranKenstein · Machine God v1

![FranKenstein — EntityOS / Machine God. Terminal-style machine skull in black, white and crimson. Measure first. Then believe.](assets/readme/frankenstein-hero.png)

**A Rust agent workbench with persistent memory, connected models and a global-workspace architecture.**

Machine God has grown beyond its terminal origin. The repository now contains functional limbic and memory organs, a thalamic gate, competing context candidates, outcome feedback, adaptive SQLite retrieval and a plugin layer around the agent session. The terminal is the working surface of a larger agent architecture.

**FranKenstein** is the identity presented by the interface. **Machine God** is the repository and executable family. **EntityOS** is the broader architecture for identity, state, workspace and effects. **Omnipool / Omni Brain** supplies an optional inference gateway. Their implementation and deployment boundaries are described below.

[Interface](#the-interface) · [Organs](#the-organs) · [Global Workspace](#the-global-workspace) · [Control loop](#the-control-loop) · [FAS](#fas--a-compact-executable-language) · [Memory](#memory-has-more-than-one-path) · [Install](#get-started)

## The interface

![Maintainer-supplied FranKenstein EntityOS interface: Console, Omni Brain, Free API, Consciousness Stream and Settings; an ASCII machine figure, code-analysis cards and connection/session controls.](assets/readme/frankenstein-interface.webp)

The current supplied interface brings **Console**, **Omni Brain**, **Free API**, **Consciousness Stream** and **Settings** into one surface, with session/model information and connection switches alongside the console. Code analysis, debugging and architecture review are visible entry points.

*This is the maintainer's supplied interface capture. The Cargo workflow below launches the Rust terminal core; the source path and launcher for this exact desktop shell were not established in this review. Visible labels document the surface, not the health of another installation.*

## Inside the system

![Machine God source architecture: Rust terminal and SDK bridge, the compiled organ/workspace engine with an explicitly marked terminal integration boundary, separate GRID/Fusion memory tools and bundled EntityOS runtime sources.](assets/readme/system-map.svg)

| Layer | Responsibility | Source |
| --- | --- | --- |
| **Terminal + SDK bridge** | Conversations, tools, trust, session history, diffs and configuration; NDJSON between Rust and TypeScript/Bun | [App](src/app/), [bridge](src/agent/bridge.rs), [SDK bridge](agent-sdk/src/bridge.ts) |
| **Organs + Arbeitsraum** | Appraisal, internal state, conflicts, memory offers, admission, gating, competition and feedback | [Organs](src/organs/), [workspace](src/arbeitsraum/) |
| **GRID + Fusion** | Shared persona/context, provider selection, labelled answers and provenance | [GRID](grid/core.js), [Fusion](fusion/fusion.js) |
| **Adaptive retrieval** | FTS5 search, compact hits, full-text drill-down and evaluated parameter updates | [Retrieval](grid/retrieval.js), [storage](grid/udb.js) |
| **Plugin layer** | Session hooks, review workflows, re-entry, offloading and coordination adapters | [Bundled plugins](plugins/), [plugin discovery](src/agent/bridge.rs) |
| **EntityOS source bundle** | Separate service, identity/session binding, bounded goals, effect journals and recovery | [Runtime sources](zero/code/produkt/), [export provenance](zero/code/UEBERSICHT.md) |

**Integration status:** the organ and workspace modules are declared in the Rust library and their internal control path is implemented. At the inspected revision, the prompt-injection and answer/outcome calls described in `docs/ARBEITSRAUM.md` were not found in the named terminal caller files. The diagram marks those boundaries explicitly. An implemented engine and a fully connected terminal loop are separate milestones. [Exact findings](docs/readme-source-map.md)

## The organs

The organ names describe computational roles. Their states, thresholds and feedback are inspectable Rust data; names such as “mood” and “dopamine” identify functional variables rather than measurements of subjective experience.

![Organ coordination map: Amygdala appraisal and Accumbens reward signals update E-PQ; body sensors and appraisal history inform ACC; E-PQ vigilance modulates thalamus gain; Hippocampus and organ signals offer candidates to the workspace.](assets/readme/organ-map.svg)

| Organ | Input and computation | Contribution to the workspace engine |
| --- | --- | --- |
| **Amygdala** | Two-stage appraisal: a phrase lexicon with negation/intensifiers, plus learned fingerprint associations. Categories include hostility, identity threat, manipulation, loss/rejection, system probes and warmth. | Emits an appraisal candidate and E-PQ events. `Note`, `Warn` and `Block` are appraisal classifications; `Block` is not itself a terminal permission veto. |
| **ACC** | Compares internal belief/state with supplied observations across mood, vigilance, coherence, body, prediction, identity and activity. Conflict thresholds adapt over time. | Offers up to two salient conflicts and can emit E-PQ conflict events. Only some input fields are supplied by the current organ adapter; others use defaults. |
| **Accumbens** | Channel-specific reward adaptation, predicted reward, reward-prediction error, phasic/tonic state, monotony and recovery. | Updates E-PQ and can offer a motivation-state candidate. The current `reward()` implementation uses configured channel magnitude and ignores its raw-magnitude argument. |
| **E-PQ** | Event-driven precision, risk, empathy, autonomy, vigilance and mood, with bounded changes, repetition attenuation and homeostatic pull. | Its vigilance directly modulates thalamic gain. Other state dimensions influence organ calculations; they are not all independently injected into every prompt. |
| **Hippocampus** | Hashed lexical features, similarity, recency, usefulness, a learned ranker, associations and consolidation. | Offers up to three retrieved memories above the adapter's similarity cutoff; reported uptake supplies retrieval feedback. |
| **Körpersensoren / body sensors** | TCP/file probes and a rolling count of observed tool/turn failures. Probe results are cached. | Supplies ACC with operational observations. File presence and TCP reachability are shallow probes, not complete service-health proofs. |

The organs execute when the workspace preparation API is called. They do not create a second background thinking loop. [Detailed organ reference](docs/organs-and-control-loop.md#organ-reference) · [Coordinator](src/organs/mod.rs)

## The Global Workspace

The **Global Workspace** is the shared, capacity-limited context through which candidate information can become available to the model handling a turn. In the Rust implementation, it is the **Arbeitsraum**. Organs and inbox producers offer information; they do not each append unrestricted text to the prompt.

![Global Workspace: independent sources submit candidates, a shared admission and attention boundary gates them, competition selects a small set, and a materialized context block makes the selected information available to the model through a caller adapter. No winner and later feedback are explicit paths.](assets/readme/global-workspace.svg)

Its functional stages are **proposal → admission/attention → competition → selection → broadcast → uptake → re-entry**. Here, broadcast means a selected context block prepared for one agent turn. Uptake is approximated by the answer citing a selected ID; re-entry changes later gate/source/organ state through the feedback APIs. This is a GWT-inspired software mechanism, not a claim that every organ independently receives every message or that global availability establishes consciousness.

The Rust workspace's terminal adapter boundary remains the integration finding described above. A separate **FAS × EEA reference workspace** implements the full local sequence with durable event lineage, state-driven threshold crossings and replayable interpreter results. The two workspaces should not be silently equated. [Global Workspace and FAS reference](docs/global-workspace-and-fas.md)

## The control loop

The architecture's central idea is **selection followed by feedback**: an organ offers a candidate, the gate decides whether its channel can relay, competition decides what fits this turn, and later outcome/uptake can change the next selection.

![Control loop with solid internal engine edges and dashed terminal adapter boundaries: organ/inbox candidates, admission, thalamus, competition, materialized context, model response, caller-classified outcome and feedback into future organ and gate state.](assets/readme/control-loop.svg)

1. **Offer.** Organ signals and external JSONL inbox entries become typed candidates with channel, source, payload and provenance.
2. **Admit.** One admission function applies route bounds, redaction, truncation, image/empty rejection and cross-route deduplication. The ledger accounts for offered, admitted and dropped candidates.
3. **Gate.** The thalamus combines base gain, habituation, attention mode, vigilance, novelty/burst, prediction error and feedback. A channel below **0.25** is not relayed. Recovery and edge-triggered overrides limit permanent saturation.
4. **Compete.** Candidate value is **(0.70 relevance + 0.10 novelty + 0.20 learned boost) × channel gain**. Missing history reallocates its weight to relevance. Echo, coverage, floor and relative-score checks filter candidates.
5. **Materialize.** At most **three** candidates win, with a combined **payload** budget of **1,200 characters**. Headers and provenance add overhead. No winner is a normal outcome. Selected blocks are labelled as data and carry IDs for uptake reporting.
6. **Return an outcome.** The engine accepts `Verifiziert`, `Beendet` or `Fehler` from its caller. It does not independently prove task correctness. The terminal adapters must provide both the selected context and the response/outcome.
7. **Feed back.** On a `Verifiziert` outcome, cited candidate IDs update learned source boosts and channel bias. Uncited offers lose relative reinforcement. Organ outcome handlers update E-PQ, reward state and memory. Subsequent preparation uses that changed state.

A citation is an **uptake proxy**. It establishes that an ID appeared in the answer, not that the candidate caused a better result. The feedback learner, gate and parts of organ state are also not all persisted across restarts. [Equations, channels and persistence](docs/organs-and-control-loop.md)

### Operating controls

| Setting | Actual scope |
| --- | --- |
| Default workspace configuration | Active when its API is invoked; unrelated unit-test defaults are isolated |
| `MG_ARBEITSRAUM=shadow` | Computes and logs selection without materializing a prompt block; do not treat this as a guarantee of zero internal state changes |
| `MG_ARBEITSRAUM=off` | Bypasses workspace preparation and feedback |
| `MG_ARBEITSRAUM_DIR` | Selects the workspace directory, inbox, ledger and organ-state location |
| `<workspace-dir>/KILL` | Disables the workspace path on its next check |
| `MG_ORGANE=off` | Disables the organ coordinator when constructed |

**Organ-only shadow mode has a parser mismatch in this revision:** `Modus::Schatten` and a shadow competition path exist, but `MG_ORGANE=shadow` is not explicitly parsed and falls through to active in a normal build. Use the workspace-level setting above for non-injection diagnostics. [Source-level details](docs/readme-source-map.md)

## FAS — a compact executable language

**FAS Claycode 3** is the companion language for explicit, shared agent operations. Its wire alphabet is **`a`, `.` and `0`**; triples encode opcodes and operands against a versioned codebook. A readable program becomes a compact wire body, then a checked packet and typed syntax tree. A Python interpreter evaluates it under caller-supplied capabilities and produces a replayable receipt.

![FAS path: readable program and versioned codebook, ternary wire packet, validation and AST, capability-bounded interpreter, state plus receipt, independent replay and host adapter. The separate FAS/EEA workspace can select and broadcast these packets; native Machine God integration is marked as a boundary.](assets/readme/fas-path.svg)

For example, the original recovery program is:

```text
IF_TEST_FAIL
  RESTORE
  RECORD_FAILURE
```

Its wire body is **`a.0.aa0a.`**. In the local demo, a failed test restores the last verified symbolic revision while recording the failure against the revision that actually failed. The interpreter operates on supplied state copies; it does not turn arbitrary language output into unrestricted Python or a host rollback.

The companion **FAS × EEA v0.5** kit adds a bounded local GWT cycle, event-driven scheduling, learned macros with lossless expansion, durable sidecar events, replayable broadcast bundles and Pull/ACK. Its runner waits for input, stop or a calculated threshold-crossing deadline, rather than periodically calling an LLM. This review ran **104 Core tests and both complete/async demos successfully** against that kit; it did not verify a production Machine God/FAS deployment.

Three symbols do not guarantee fewer LLM tokens. The FAS project's recorded pilot counts are 8 versus 17 tokens, but its larger recorded corpus is 2,178 FAS versus 2,136 controlled-English tokens under the reported tokenizers. Codebooks, packet metadata and learned-macro manifests also cost bytes. The optional tokenizer/embedding/head adaptation pipeline belongs to the v0.5 kit; its stored toy model fails its free-translation validation gate and is not a validated production translator.

FAS is a **representation and bounded execution layer**, rather than another limbic organ. No FAS adapter was found in the inspected Rust workspace coordinator. [FAS repository](https://github.com/gschaidergabriel/FAS-Claycode-3) · [Integration, scheduling and measurement details](docs/global-workspace-and-fas.md)

## Memory has more than one path

![Three distinct state paths: Rust Hippocampus and its local snapshot, GRID's SQLite durable memory with FTS5 and evaluation feedback, and the workspace's append-only selection/outcome ledger. These stores are not silently presented as one already-unified database.](assets/readme/memory-paths.svg)

**Hippocampus** supplies organ-level recall to workspace competition. Its adapter saves selected E-PQ/tonic state and a memory serialization in the workspace's `organe` directory. Persistence is partial: the learned model and all transient control state are not restored as a full runtime checkpoint.

**GRID's `unified.db`** stores shared turns, persona/configuration and durable memories. The new retrieval layer indexes `durable_memory` with **SQLite FTS5**, combines BM25 with term coverage and recency, deduplicates results and emits compact hits. A full-memory lookup can provide drill-down feedback. Reformulation aliases and ranking parameters have evaluation/versioning paths; the parameter acceptance path can check holdout quality and latency. Legacy recall remains a fallback.

**The workspace ledger** records admission, gains, rankings, selected IDs and outcomes as a projection with event IDs. It does not become a second writer to the canonical database merely because it records a selection.

`MG_RETRIEVAL=legacy` selects the legacy recall path. The checked-in retrieval specification includes performance targets; this README does not present those targets as new benchmark results. [Retrieval implementation](grid/retrieval.js) · [Acceptance runner](grid/retrieval.check.mjs) · [Specification](docs/udb-retrieval-spec.md)

## GRID and Omnipool

GRID gives connected models a shared persona and retrieved context. It ranks configured providers by declared capabilities, calls through Fusion and records provider/memory provenance. The models retain separate weights. Provider-specific tools stay in the product that owns them.

The JavaScript **GRID salience engine** and the Rust **workspace thalamus/competition** are distinct mechanisms. GRID's request adapter fills G6–G10 (code, request/goal cues, memory hits, novelty and length); G1–G5 remain zero there. Salience frames record signal changes; the capability router selects providers.

**Omnipool / API-OMNI-BRAIN** is an optional local inference gateway. Bridge startup can discover an existing installation and use its endpoint, normally `127.0.0.1:8799`. Local gateway placement does not make every downstream provider local. Set `MACHINE_GOD_OMNIPOOL=0` before launch to bypass this integration.

| Decision | Owner |
| --- | --- |
| Which context candidates can influence a turn? | Arbeitsraum admission, thalamus and competition, when invoked |
| Which connected AI receives a GRID task? | GRID capability routing |
| Which backend serves a gateway request? | The configured Omnipool installation |
| Which remembered context is retrieved? | The relevant memory path; GRID FTS5 and Rust Hippocampus are separate |

[GRID](grid/core.js) · [Fusion](fusion/fusion.js) · [Omnipool integration](src/omnipool.rs) · [Omnipool project](https://github.com/gschaidergabriel/API-OMNI-BRAIN)

## Plugins, research and coordination

The bridge discovers present bundled plugin directories and passes them to the SDK launch configuration. Individual hooks can require separately installed local commands.

| Component | Role and boundary |
| --- | --- |
| [FranKenstein 3](plugins/frankenstein3/) | Portable Claude Code hooks, state/path resolution and status checks |
| [Ponytail](plugins/ponytail/) | Bundled audit, review and debt-management skills |
| [DBPulse](plugins/dbpulse/) | Session-start re-entry through a locally available `mg-pulse` command |
| [Offload](plugins/offload/) | Prompt/offloading hooks and a guard on selected delegated tool calls |
| [Selfimprove](plugins/selfimprove/) | A separate code-task feedback pipeline; its Stop hook queues tasks only with `MG_SELFIMPROVE=shadow` |
| [Zentrum](plugins/zentrum/) | Presence, session coordination and advisory file leases through an external `mg-zentrum` executable |
| [Interest organ](interest/README.md) | Invoked research rounds using topic weight, novelty and boredom |
| [Reflection](reflect/README.md) | Versioned lessons and reviewed code/configuration proposals, with backup/test/restore on the proposal path |

These components are related to the architecture, but they are not synonyms for the Rust organs or a single universal learning system.

The [bundled EntityOS runtime](zero/code/produkt/) separately contains identity/session binding, retrieval, workspace/effect records, bounded goals, wake conditions and recovery. It requires its own service environment. **Consciousness Stream** is an interface label; the exported service explicitly reports `consciousness_daemon: false`. The project studies emergence and agent continuity without treating interface labels as evidence of experience.

## Get started

### Current source

The inspected source declares **0.1.3**. At review time, the newest application release assets returned by GitHub were **v0.1.2**, so a release install and a current-source build should not be assumed identical.

Use Rust **1.89** (pinned toolchain), Node.js **24+ with npm**, Bun on PATH for debug source runs, and native build tools. Interactive Claude workflows require the Claude CLI and authentication.

```sh
git clone https://github.com/gschaidergabriel/machine-god-v1.git
cd machine-god-v1
npm ci
npm run build --prefix agent-sdk
cargo run -- --help
cargo run -- --no-update-check
```

[Development](docs/src/development.md) · [First session](docs/src/usage.md) · [Testing](docs/src/testing.md)

### Packaged releases

The repository currently requires authorized GitHub access. Use the [release assets](https://github.com/gschaidergabriel/machine-god-v1/releases) and [installation guide](docs/src/installation.md) for your platform; the installers select a platform archive and check its SHA-256. The application assets inspected cover Linux, macOS and Windows on x64/arm64. Local-model assets have separate model release tags.

The Unix script install supplies a `machine-god` wrapper that dispatches `grid`, `ais`, `interests`, `mailbox` and `improve`, then falls through to `machine-god-core`. Those convenience commands are wrapper behavior, rather than native Rust CLI variants. The npm launcher and a Cargo source run are separate launch paths. From a checkout, the explicit tool entry points are:

```sh
bun grid/cli.js --help
bun interest/cli.ts list
bun reflect/cli.ts status
```

The latter two open their local tool state, initializing it if needed. Once GRID and a provider are configured, its shared-memory workflow is:

```sh
bun grid/cli.js remember "Release builds use the amber theme."
bun grid/cli.js recall "release theme"
bun grid/cli.js route "Which theme do release builds use?"
bun grid/cli.js ask "Which theme do release builds use?"
```

Only the final command in this example calls a provider. A cloud provider receives the request and assembled context.

## Explore and verify

[Organs and control-loop reference](docs/organs-and-control-loop.md) · [Global Workspace and FAS](docs/global-workspace-and-fas.md) · [README source map and integration findings](docs/readme-source-map.md) · [Workspace implementation notes](docs/ARBEITSRAUM.md) · [Terminal architecture](docs/src/architecture.md) · [Research archive](docs/research-archive.md) · [Capability records](docs/zero/status.md)

Organ tests are in [`tests/organs_*`](tests/); workspace/gating/admission tests are in [`src/arbeitsraum/tests.rs`](src/arbeitsraum/tests.rs) and [`tests_zulassung.rs`](src/arbeitsraum/tests_zulassung.rs). GRID retrieval has its own [acceptance runner](grid/retrieval.check.mjs). Test presence and a commit message reporting earlier passes do not establish a new test pass. This documentation refresh changes no runtime code; its validation scope is recorded in the [source map](docs/readme-source-map.md).

---

Machine God is Gabriel's fork of [claude-code-rust](https://github.com/srothgan/claude-code-rust) by srothgan. The terminal core uses Anthropic's Claude Agent SDK. FranKenstein / Machine God is an independent project.

[Apache-2.0](LICENSE) · [Attribution](NOTICE.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

