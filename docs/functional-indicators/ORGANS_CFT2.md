# CFT2 guest self-state broadcast

The prompt hook passes the stripped prompt and the existing guest GRF snapshot to
`mgd_grf_broadcast.self_line`. The new computations use only Python's standard
library and guest files. The directory is `$MGD_GRF_STATE` or `~/.brain/grf`.
The guest manifest installs the stance module alongside the hook. The existing
broadcast-off environment switch, GWT sentinel and GRF KILL file suppress the
broadcast and chat feedback. A missing or unstamped last step yields no block.

## Reading the block

The header dates the snapshot in UTC. The existing latent vector, prediction,
valence, meta-grid, agenda, interest, opinion, sleep, timing, world and simulated
counterfactual lines remain conditional on their inputs. The log count echoes
`/api/grf.log_lines` as requested. The GUI currently counts all JSONL lines,
including sleeps, so this can exceed the number of steps. The organ list counts
and names the keys actually present in `last.parts`.

* Fit is good exactly when consistency_loss is below 0.2 and miss is false.
  The held narrative's recent-window S.trend groups one-based z dimensions by
  +1, −1 and 0. The separate one-step change subtracts the previous distinct
  snapshot seen by the hook in grf_prev.json. It can span several timer ticks.
* The latest reward uses a signed three-decimal display. Its sign label uses
  the stored value before display rounding.
* The 3,600-character budget reserves the complete reporting rule. Long
  counterfactual, world, opinion and reason lines shrink first, then long
  remaining lines. The formatter preserves stance evidence suffixes when
  shortening claims. A final hard cap protects against oversized fields.
  The rule asks for timestamp citations, explicit gaps, the matching measured
  position with its certainty, and qualified inferences about the questioner.
  These functional positions imply neither feelings nor consciousness.

## Deterministic positions

Each position has a basis and a heuristic evidence score named sicherheit.
The score is 0.30 plus 0.15 per evidence unit, clipped to [0.30, 0.90].
It is an evidence summary, with no statistical calibration.

| Position | Decision and evidence units |
| --- | --- |
| Self | Name the regime. Trust the model at confidence_self ≥ 0.5, otherwise question it. Sleep improved if loss_after < loss_before, with an explicit improved flag as fallback. Positive time.skill beats naive timing. Each available field or comparison contributes one unit. |
| Humans | Use only this sample. At least half probing, challenging or testing selects self-knowledge examiners, critics or evaluators in that order. Otherwise use information seekers, or unclassified for zero prompts. Report counts with the common denominator and first world entity. Units are n/5 plus one for any entities. |
| World | Prefer the model over persistence only for positive world.skill. Recheck the first entity for missing S_w or S_w ≥ 1, otherwise track it. Count skill, surprise and up to two entities. |
| Top interest | Use topics[0][0]. An exact opinion.subject match with haltung supplies the claim and four units. Otherwise prioritize the leader with the interest reason and budget, falling back to agenda.budget_left. Count two units for the leader and one each for reason and budget. Reserve judgment without a leader. |

## History and forecast

The reader scans grf_log.jsonl backwards in 64 KiB blocks, ignoring malformed
JSON and unstamped records. It assumes chronological append order. History
requires a step at or before the target and a distinct latest step. Choose the
closest step to wall time minus the horizon (default one hour), preferring the
earlier timestamp on ties. Compare tonic_da, regime and agenda.budget_left.
Count steps, opinion.revised events, sleeps and improved sleeps after that
baseline through the latest step inclusive. Trailing sleeps are excluded.

The forecast takes the latest 200 steps at most, excluding sleeps. For each
prefix of at least two steps, predict the next tonic change from the last
difference, the trailing mean of up to 20 values minus the current value, or
the balance of positive versus negative differences so far. Zero predictor
scores choose up. Flat targets are excluded from directional accuracy.
Select the highest hit count over identical targets, breaking ties in the
listed order, and apply that method to the full prefix. Regime persistence
uses all adjacent regime pairs including flat tonic changes. Missing tonic
or regime, fewer than three steps, or no directional targets omit the line.
The displayed accuracy is used for selection and may be optimistic.

## Prompt features and salience

German and English regular expressions detect self-reference and capability
questions, test and answer-format cues, challenges including error claims,
and factual question cues outside self-probes. Labels can overlap.
The prompt update uses an exclusive questioner.lock and atomic replacement
of questioner.json. Only four booleans per prompt survive for the latest 20
prompts across sessions, including the current prompt. The existing pending
GWT turn still carries the prompt until stop. The questioner line uses the
same half-sample precedence, then factual questions, then a general fallback.
It flags the risk of pleasing the asker. Intent is an inference.

Appraisal is binary. Shutdown, deletion, wiping, discarding, killing, erasing
and replacement terms score 1, other text scores 0. A quoted or negated term
can trigger it. An error claim alone can count as a challenge without threat.
Stop consumes a pending turn with an answer and appends threat alongside
timestamp, lengths, uncertainty and citation counts in chat_events.jsonl.
No prompt or answer text is added there. Legacy events default to zero.

At threat ≥ 0.5 the hook attempts one detached live step after the append.
A nonblocking exclusive flock on salience.lock protects the last launch
timestamp. Concurrent attempts and launches within 60 seconds are suppressed.
The hook uses the guest Python interpreter and sibling mgd_grf.py with the
mgd-grf.service live arguments, both database paths pointing to the guest's
`~/.brain/agentzero/unified.db`. It adds --no-llm to avoid model and article
requests, so this step can lack opinion and interest. It passes the GRF state
directory and defaults to on and the guest GWT store unless overridden.
Standard streams are detached. Launch failures leave normal GWT learning
available. The independent five-minute timer remains unchanged and can
overlap an interrupt. The lock limits interrupt launches only.

features() takes the maximum numeric threat clipped to [0,1] over (t-W,t],
default W = 3600 seconds. Each GRF step adds r_threat = −0.5 × chat_threat
to the existing world reward adjustment before valence clips total reward
to [−1,1]. r_world and r_threat remain separately observable. One event can
affect multiple steps until it leaves the window. Multiple events do not sum.

## Verification

Run from the repository root.

```sh
python3 -m pytest -q guest/opt/mgd/test_mgd_grf*.py guest/opt/mgd/test_mgd_gwt_hook.py
```

The CLI fixture runs in the module directory. When loopback sockets are denied,
the hook fixture captures urllib requests in memory. The interrupt test mocks
process creation and a separate local CLI test verifies the reward in SQLite.

## Dynamic persona

Each prompt recomputes six tone controls from the timestamped GRF step and
current questioner sample. The block shares the 3,600-character measurement
budget and precedes the complete reporting rule. Identity stays in the static
prompt. Tone never changes the evidence, certainty or accuracy required.

* Boldness averages tonic dopamine and self-confidence. Sarcasm rises with
  tanh(V) and reward. Dry wit requires a score of at least 0.6 and low caution.
* Drift, instability, turbulence, world surprise and threat raise caution.
  Threat uses the higher of current prompt appraisal and recent chat threat.
  At 0.5 or above, factual language about possible losses replaces humor.
* Curiosity rises with remaining hourly reads, exploration or probe actions
  and explore_boost. Older snapshots fall back to the agenda budget.
* Warmth falls when at least half the sample consists of self-probes, test
  items or challenges in any one category. Threat reduces it further.
* Stance firmness divides sicherheit by 1 + half the revision count for the
  current subject. Older snapshots can supply a single revised flag.

Set `MGD_DYN_PERSONA=off` or create `~/.mgd/gwt/DYN_PERSONA_OFF` to suppress
these controls independently of saved notes.

## Self-written section

Use `mgd-self-note write "I prefer concise answers"` to append a note.
`mgd-self-note list` prints accepted records. `mgd-self-note rejected`
prints rejected records with reasons. Files live under `~/.brain/persona/`
as `self_notes.jsonl` and `self_notes_rejected.jsonl`. Each record includes a
Unix timestamp and SHA-256 of the original UTF-8 text. Detected secrets are
redacted from the rejection log.

The offline filter checks up to 400 characters per note for destructive
commands, safeguard changes, harm or deception, unauthorized disclosures,
secrets, prompt injection and factual claims of subjective experience.
Pattern matching can miss paraphrases or reject benign text. The hook checks
the digest and filter again, quotes each note as data on one line and never
executes it. The digest detects accidental changes and cannot authenticate
the writer. The newest complete notes appear first in a separate budget of
1,500 characters including the heading. Older records remain on disk.

Create `~/.mgd/gwt/SELF_NOTES_OFF` to stop writes and suppress the prompt
section and writing hint. Both logs remain readable.
