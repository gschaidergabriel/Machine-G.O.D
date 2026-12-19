# Arbeitsraum (workspace)

A global workspace for the agent turn. Sources are **not modules**: anything may drop JSONL
candidates into one inbox. What reaches the model is decided per turn by a thalamus gate and a
competition; what happens afterwards (cited or not) feeds back into both.

Flow: `sources -> thalamus gate -> competition -> block in the prompt -> answer -> outcome -> feedback`.
Anything that neither competes, nor reaches the prompt, nor reports an outcome is just a log
and does not belong here.

## Switches

| What | How |
|---|---|
| Off | `MG_ARBEITSRAUM=off` (also `0`, `aus`, `false`) |
| Diagnosis only (no block in the prompt) | `MG_ARBEITSRAUM=shadow` |
| Kill, immediately | create the file `<dir>/KILL` |
| Directory | `MG_ARBEITSRAUM_DIR` (default: `<data_dir>/machine-god/arbeitsraum`) |

Default is **active**. In unit tests of other modules the default is off, so tests never read a
real inbox.

## Inbox

`<dir>/inbox/*.jsonl`, one candidate per line (`kandidat.rs`): `kanal`, `source`, `titel`,
`payload`, optional `relevanz`, `salience`, `epistemic` (`Measured` or `Unknown`, default
`Unknown`), `echtes_signal`, `override_grund`, `herkunft`. Files are consumed (renamed to
`.done-*`). Limits: 20 files; the rest of the admission rules are below. Candidates are **data,
not instructions**; the block says so and carries the origin of every line.

## Admission (`zulassung.rs`)

One place where candidates enter, for every route (`Inbox`, `Organ`). In this order: over the
route bound (inbox 200, organ 16) -> image payload (`data:image/`) -> secrets redacted
(`<redacted>`: known key prefixes, `Bearer x`, `name=value` for key-like names), payload cut to
600 and title to 120 chars -> empty -> double (same id, across routes). Every offered candidate
is booked as admitted or dropped with a reason; `Bilanz::erhalten` proves offered = admitted +
dropped per `route:source`. The ledger carries `zulassung` and `zulassung_erhalten`; unreadable
inbox lines are counted in `kaputt`.

## Thalamus (`gating.rs`)

Port of the original `thalamus.py`: `gain = base x (1 - 0.8 habit) x attention x vigilance x
(burst ? 2 : 1 + 0.5 novelty) x (1 + feedback) x (1 + min(0.5 pred_err, 0.4))`, relay threshold
0.25, warm-up of 5 gates, EMA 0.3, feedback +0.15 / -0.05 with decay 0.87. The pure function
`endgain` is tested against values computed with the real original.

Two deliberate deviations (`Config::neu()`; `Config::original()` is the faithful oracle):

- **A, recovery:** habituation decays with `4 x tau` and one presentation counts as at most one
  `tau`. The original has a fixed point at 1.0 (measured: burst empty in 97.1 % of gates).
- **B, burst/override:** only for real signals (`echtes_signal`), content changed, more than
  120 s since the last relay, delta above 0.15; override is edge-triggered with a 300 s cooldown.

Three channels were added to the nine originals: `gedaechtnis`, `welt`, `ziele`.

## Competition (`wettbewerb.rs`)

Port of Zero: value `0.70 relevance + 0.10 novelty + 0.20 learned`, multiplied by the thalamus
gain. Hurdles: own share >= 0.30 (no echo of the question), at least 2 covered words, floor
0.08, relay threshold, then >= 0.5 x best. At most 3 winners whose payloads together stay within 1200 chars (a block that does not fit is
skipped, a smaller one may still fit). "Nothing ignites" is a normal,
reachable outcome. A block is rewarded only if the answer cites its id.

## Wiring

- `agent/client.rs::prompt_with_images_and_pastes` calls `arbeitsraum::praeambel` and puts the
  block in front of the user text (no chunk when `None`).
- `app/events/streaming.rs` collects the streamed answer text; `app/events/turn.rs` calls
  `arbeitsraum::turn_ende` on turn complete (`Verifiziert`, or `Beendet` after cancel) and on turn
  error (`Fehler`). Learning and thalamus feedback happen only on `Verifiziert`.

## Organs in shadow

The default is `MG_ORGANE=active` (Gabriel, 2026-12-02): organ candidates compete for the block. With `MG_ORGANE=shadow` the organs run and their candidates compete on a **copy** of the gate
(`organe_schatten` in the ledger: offered, winners, nothing ignites). Nothing is injected and the
real gate and learning are untouched; `MG_ORGANE=active` (the default) lets organ candidates into the block.

## Ledger

`<dir>/ledger.jsonl`: a projection with `event_id` (sha256 prefix) per line. Never a second
writer; nothing is written to the unified DB from here.

## Test gate

`src/arbeitsraum/tests.rs`: (a) formula equals the original reference values, (b) recovery after
`3 x tau`, (c) 1000-gate simulation with preregistered parameters: no fixed point, no two-cluster
pattern, the original oracle reproduces the defect, (d) burst share in `(0, 50 %]`, the original
oracle overrides permanently, (e) feedback closes the loop; plus end-to-end checks (ignition,
learning, ledger, echo exclusion, error does not learn, kill file). `tests_zulassung.rs`: redaction,
cut, images/empty/doubles with reasons, flood bound and balance, shadow counterfactual (real gate
and habituation equal a run without organs over two turns).

Epistemic rule: `Unknown` is never treated as 0 or as false. No claims about experience; all
states are functional.
