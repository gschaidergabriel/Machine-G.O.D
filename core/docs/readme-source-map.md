# README source map and integration findings

Repository: `gschaidergabriel/machine-god-v1` · branch: `main` · inspected revision: `ae20dcd638b9f36682a79d2b7fe5947b285f4d6c` · review date: 2026-12-03.

The current source declares version 0.1.3. The application release list inspected during the review returned v0.1.2 platform assets and separate `models-v1` / `models-v2` model releases. This is a dated observation, not a promise about the next release.

## Source-backed claims

| Claim | Source and boundary |
| --- | --- |
| Rust terminal entry point | [`src/main.rs`](../src/main.rs); launches `run_tui` |
| Organs and workspace are declared library modules | [`src/lib.rs`](../src/lib.rs): `pub mod organs`, `pub mod arbeitsraum` |
| Internal organ coordination | [`src/organs/mod.rs`](../src/organs/mod.rs): appraisal → E-PQ; ACC inputs/events; Accumbens signals; Hippocampus offers; outcome handlers |
| Functional organ mechanisms | [`Amygdala`](../src/organs/amygdala.rs), [`ACC`](../src/organs/acc.rs), [`Accumbens`](../src/organs/accumbens.rs), [`E-PQ`](../src/organs/epq.rs), [`Hippocampus`](../src/organs/hippocampus.rs), [`body sensors`](../src/organs/koerper.rs) |
| Admission → gating → competition → block | [`src/arbeitsraum/mod.rs`](../src/arbeitsraum/mod.rs), [`zulassung.rs`](../src/arbeitsraum/zulassung.rs), [`gating.rs`](../src/arbeitsraum/gating.rs), [`wettbewerb.rs`](../src/arbeitsraum/wettbewerb.rs) |
| Citation/outcome feedback | `Arbeitsraum::nachbereiten`, `Lernen::buchen`, `Gating::rueckkanal`, `Organe::nach_turn`; caller classification is required |
| A tool-failure observation edge is wired | [`src/app/events/tool_updates.rs`](../src/app/events/tool_updates.rs) calls `organs::koerper::melden` on transition to `ToolCallStatus::Failed` |
| Optional Omnipool bridge endpoint | [`src/agent/bridge.rs`](../src/agent/bridge.rs), [`src/omnipool.rs`](../src/omnipool.rs) |
| Builtin-plugin discovery | `BUILTIN_PLUGINS` and `builtin_plugins` in [`bridge.rs`](../src/agent/bridge.rs); present directories passed as `MACHINE_GOD_BUILTIN_PLUGINS` |
| GRID FTS5 retrieval is integrated | [`grid/udb.js`](../grid/udb.js) imports [`retrieval.js`](../grid/retrieval.js); `recall` uses `recallFast` with legacy fallback |
| Separate GRID request path | [`grid/core.js`](../grid/core.js); persona, recall, ranking, Fusion and provenance |
| GRID salience is distinct from provider routing | [`grid/engine.js`](../grid/engine.js), [`grid/core.js`](../grid/core.js), [`grid/capabilities.js`](../grid/capabilities.js) |
| Unix installed convenience commands | `machine_god_launcher_contents` in [`scripts/install/install.sh`](../scripts/install/install.sh) dispatches extra tools before the native binary |
| Source builds and npm use different launch boundaries | [`src/lib.rs`](../src/lib.rs) has native CLI variants; [`bin/machine-god.js`](../bin/machine-god.js) forwards arguments without the Unix script wrapper's dispatch |
| Additional hooks have external dependencies | [`zentrum_hook.py`](../plugins/zentrum/scripts/zentrum_hook.py) requires `mg-zentrum`; [`dbpulse` hook](../plugins/dbpulse/hooks/hooks.json) checks for `mg-pulse` |
| Selfimprove Stop hook is shadow-gated | [`hook_stop.py`](../plugins/selfimprove/mg_selfimprove/hook_stop.py), distinct from [`reflect/`](../reflect/) |

## Runtime/documentation mismatches

### 1. Terminal loop adapters are not established

[`docs/ARBEITSRAUM.md`](ARBEITSRAUM.md) says:

- `agent/client.rs::prompt_with_images_and_pastes` calls `arbeitsraum::praeambel`;
- `app/events/streaming.rs` collects response text;
- `app/events/turn.rs` calls `arbeitsraum::turn_ende` on completion/error.

Those calls were not found in the complete inspected versions of [`src/agent/client.rs`](../src/agent/client.rs), [`src/app/events/streaming.rs`](../src/app/events/streaming.rs) and [`src/app/events/turn.rs`](../src/app/events/turn.rs). Additional inspection of `src/agent/wire.rs` and `src/agent/events.rs` did not supply those edges either. The README therefore calls the engine implemented and marks the claimed terminal boundary as not established. It does not infer a closed live loop from comments or test names.

### 2. Organ-only shadow environment parsing

`organs::Modus::aus_umgebung` has explicit off/active branches, a test-build fallback and a normal active fallback. It lacks a `shadow`/`schatten` branch. `MG_ORGANE=shadow` therefore selects active in a normal build at this revision. The enum variant and the workspace's shadow-organ comparison code exist; this is an environment-selector mismatch.

Workspace-level `MG_ARBEITSRAUM=shadow` does suppress the prompt block. It is not full state isolation: the ordinary preparation path can update gate/organ state, and outcome handling is not guarded solely by active versus shadow.

### 3. Reward input does not distinguish raw success/failure

`Accumbens::reward` ignores `_raw_mag`. `Organe::nach_turn` calls the same `action_success` channel for verified outcomes and errors. The different raw arguments do not create a success-versus-zero reward distinction. The error branch separately emits E-PQ `task_failure` and a body failure observation. The README describes channel dynamics without claiming outcome-sensitive reward magnitudes that are not implemented.

### 4. Persistence is partial

`Organe::sichern` saves selected scalar state and the Hippocampus serialization. Gate state, learned workspace source boosts and the complete Hippocampus learned model are not checkpointed/restored. Hippocampus memory serialization is a custom line/pipe format despite `.jsonl`; the raw multiline Q/A string supplied by the coordinator is relevant to round-trip fidelity. No claim of a lossless full-system checkpoint is made.

### 5. Sensor and label semantics

ACC has more input fields than the coordinator populates. Unpopulated fields retain defaults. Body probes check file existence or TCP reachability. Amygdala `Block` classifies an appraisal rather than enforcing a permission veto. Organ candidates receive an `Epistemic::Measured` enum label, which does not independently prove their semantic claims. Citation matching is uptake, not a causal performance test.

## Interface and graphic provenance

The supplied screenshot is copied unchanged from `Screenshot_2026-12-02_23-28-20.webp`. Its exact desktop-shell source/launcher was not identified in the inspected tree. It documents appearance and visible controls only.

| Asset | Provenance |
| --- | --- |
| `frankenstein-hero.png` | New generated branding art: terminal-style ASCII skull, server crown and cable tentacles; black/white/crimson; `FRANKENSTEIN`, `ENTITYOS / MACHINE GOD`, `Measure first. Then believe.` |
| `frankenstein-interface.webp` | Maintainer's original screenshot, unchanged |
| `system-map.svg` | New editable source/deployment map |
| `organ-map.svg` | New editable map of the organ coordinator's internal connections |
| `control-loop.svg` | New editable control loop; terminal adapter boundaries are visually distinguished |
| `memory-paths.svg` | New editable map of distinct memory and ledger paths |
| `global-workspace.svg` | New editable map of shared selection, bounded broadcast and return paths |
| `fas-path.svg` | New editable representation/execution map; companion and host boundaries are explicit |

All assets live under `assets/readme/`. Old repository images are left untouched.

## Validation scope

The documentation refresh changes README text, these two reference documents and new assets. It does not change agent runtime behavior, environment parsing, reward handling, persistence or terminal integration. The repository was inspected through GitHub's read APIs and selectively materialized; an authenticated Git clone was unavailable.

Documentation validation checks link targets against the inspected tree, internal anchors, Markdown parsing/fence balance, SVG structure and rendered diagram layout. The supplied screenshot is compared byte for byte. A self-contained HTML preview is generated from the actual README and its images. Diagram inspection uses MuPDF rasterization; the environment's Chromium launcher lacked a backing browser binary.

Rust and Bun were unavailable in the review environment. No Rust application build, organ/GRID runtime test suite, live model call or retrieval benchmark was run. The sync commit's message reports earlier test passes; that report is not promoted to a test run from this documentation review.

## FAS companion verification

The FAS base project was inspected through the GitHub plugin at `gschaidergabriel/FAS-Claycode-3`, revision `1265b035e41e235f15e3e417e0dc90fac4a5cb43`. Its pinned codebook was materialized with exact original bytes before executing the base pilot demo; a text-copy newline difference was rejected by its codebook gate before that correction.

The separately supplied `Frankenstein_FAS_EEA_Complete_v0.5.zip` (artifact version 2, SHA-256 `135021cae5502dc06e0b28d1be31e9bac2c54c902ba95149513b8db46c6aa048`) supplied the extended workspace, runner, host port, adaptive overlay and optional model-pipeline reference. Its full local Core suite passed **104 tests** under Python 3.12 after complete fixture materialization; `demo_complete.py` and `demo_async.py` also exited 0. Optional model tests/training were not run.

The companion source and archive were inspected as evidence. They are not copied into Machine God's runtime by this documentation refresh. [Detailed scope and integration boundary](global-workspace-and-fas.md)
