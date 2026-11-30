# GWT immune system (`guest/opt/mgd/mgd_gwt_immune.py`)

Order (Immortal, 2026-11-30): the GWT gets its own neural immune system that watches it and keeps everything in the equilibrium that fits our purpose. Without being asked it fetches, via the omni brain, the best available coding model, always with the same smallH personality,
and keeps its own separate database with the whole build history, so it gets better every day. It collects data and once a day improves the GWT: better calibration, better data transfer, better vectors for that transfer. Acceptance = `test_mgd_gwt_immune.py` (written first).

Purpose of the equilibrium: the right information reaches the right consumer at the right time, with little noise, bounded cost and nothing silently wrong.

## Parts

- **Own DB** `~/.local/share/gwt-immune/immune.db` (brain disk, survives image rebuilds; never the guest `unified.db`): `obs` (windowed metrics), `actions` (every knob change with before/after/verdict), `builds` (every daily proposal: model, persona sha, prompt sha, proposal, replay numbers, test result, decision, reason),
  `models` (every model pick and its fate), `persona` (the frozen text + sha), `lessons` (what worked / failed, fed into the next prompt), `kv`. All bounded (obs 2000, actions/builds 1000, lessons 200).
- **Observer** (every tick, 60 s): from the router ledger/outcome ring and the store aggregates: claude deliveries/drops by reason, interrupt rate per hour, used-rate (used/(used+unused), only with >= 20 outcomes, else UNKNOWN), stale share, budget share, queue and inbox fill, unknown rate, credit auto-revert, registry problems, mode.
- **Equilibrium** (bands, each with a minimum sample): too many alarms -> raise `claude_interrupt_sev`; low used-rate or high stale share -> raise `claude_min_sig` (send less); high used-rate -> lower `claude_min_sig` (room for more); high budget share -> raise `budget_chars`; queue full -> drain expired. Knob changes are one step (0.03 / 20 chars), bounded, with a cooldown per knob.
  Hard faults (registry problems, credit auto-revert) are alerts; with registry problems an active GWT is set back to shadow. **Settle check**: after 3 observations the metric that triggered the change is compared; clearly worse (more than 0.02) -> automatic rollback (verdict `reverted`), otherwise `kept` (an unmeasurable metric also counts as kept: nothing proves harm).
- **Shadow by default** like `mgd-immune`: shadow only plans (`planned`), the file `~/.machine-god/gwt-immune/ARMED` arms knob changes, `ARMED_CODE` additionally arms code edits, `AUS` halts everything (kill switch).
- **Persona**: one frozen text (`gwt_immune_persona.txt`, derived from the smallH identity block: one entity, data not orders, unknown = say so, no secrets, honest). Its sha256 is stored on first use; a different file later is refused (`persona_changed`) and the stored text keeps being used: always the same personality.
- **Best coding model**: `POST /api/waehle {"klasse":"code"}` on the omnipool gives a ranked list; the immune takes the first one that did not fail in the last 24 h and records the pick. The call goes through the omnipool only (`/v1/messages`, guest key file), never a local model, never printing the key.
- **Daily improver** (once per 24 h, needs >= 30 delivered outcomes else `insufficient_data`, nothing is called): digest of the last day + current tuning + last 5 lessons + prior verdicts -> model -> strict JSON proposal:
  - `knobs` (calibration + data transfer): `claude_min_sig`, `claude_interrupt_sev`, `budget_chars`, `text_max`, `render` (`full|terse`), per-kind `base`. Whitelist, bounds, max step per day.
  - `vocab` (vectors): per kind up to 20 extra words appended to the signal's payload for matching only (a sparse word vector learned from the answers), never shown.
  - `code_edits` (optional): exact `{file, old, new}` replacements for `mgd_gwt_router.py`, `mgd_gwt.py` (the port) and `mgd_gwt_hook.py`; applied on a COPY, the port/router/hook tests run on the copy, only then (and only if `ARMED` + `ARMED_CODE`) on the live files with a backup each. The immune module, every test and the gates can never be edited by it.
  Evaluation: threshold changes are **replayed** on the outcome ring (older 70% train / newer 30% holdout, utility = used - 0.5 * unused per delivered signal; only raises can be replayed because items that were never delivered have no outcome = UNKNOWN, the same rule as the port). Lowering, budget, render and vocab changes cannot be replayed:
  they are applied as bounded exploration and go through the settle check over the next day. Invalid, out-of-bound or replay-negative proposals are rejected and recorded with the reason.
- **Honest limits**: no prompts or answers are stored (only counts, ids, signal text already redacted); the replay objective is word-overlap attribution, not answer quality; vocab and render changes are explored, not proven offline; a model can propose nonsense, the bounds/replay/tests/settle/rollback are what protect the GWT.

## Wiring

The immune system runs as a thread INSIDE `mgd-gui.py` (tick every 60 s, then `daily()` which gates itself; `MGD_GWT_IMMUNE=0` turns the thread off): one process, so it shares the router lock (a second process would race the router's read-modify-write state). Router reads `tuning` from the store KV each turn (overrides, vocab, render) and keeps an outcome ring; GUI `GET /api/gwt/immune` (status, bands, recent actions/builds/models), `POST /api/gwt/immune/tick` and `/daily` (`X-MGD: 1`); `.local/share/gwt-immune` links to the brain disk.

## Measured / limits

- `test_mgd_gwt_immune.py`: 15 acceptance checks (own DB, frozen persona, observer, shadow vs armed, cooldown, settle keep/revert, alerts + shadow fallback, halt file, model rotation, daily gating, replay accept/reject, bad proposals, exploration knobs, lessons in the next prompt, code edits on a copy, secrets, status).
- The first attempt to let the omnipool coding model write the module returned a 270-line stub of mocks (logged as a fallback); the module was written by Claude and accepted by those tests.
- Code edits (`ARMED_CODE`) write the router file only; the running GUI process keeps the old code until it restarts. Default is shadow: nothing moves until `~/.machine-god/gwt-immune/ARMED` exists.
- Replay can only judge raises of `claude_min_sig`; everything else (lowering, budget, render, base, vocab) is bounded exploration with the settle check, not proof. The objective is word-overlap attribution, not answer quality.

## Head of the GWT: what it may see and use (Immortal, 2026-11-30)

- **Reads everything the GWT touches**: `world()` = the whole guest `unified.db` read-only (SQLite `mode=ro`, SELECT only; the daily digest carries the table catalog), its own build history, the omnipool.
- **ChatGPT as second opinion**: `consult()` asks a `chatgpt/*` model through the omnipool before the daily proposal and puts the answer in the digest. Measured 2026-11-30: the omnipool offered 19 models and none was `chatgpt/*` (bridge not on), so `chatgpt_available` is false and nothing is faked; it switches on by itself when the bridge appears.
- **Authority**: knobs, vocab, and (armed) code of the router, the port and the hook. Deliberately NOT given, because a model's output is data and not an order: secrets (the key file is read only to call the omnipool, never put into a prompt or the db), its own module, the tests and the gates (it could otherwise make itself pass), deleting real data, money, external sending. Change this only by editing the module, not by a proposal.

## Boot behaviour of the unit supervisor (`mgd-immune.py`, fixed 2026-11-30)
Measured cause (guest `immune.log` of a real boot): "immune system started", then 72 ms later "[mgd-gui.service] restart attempt". The first tick found the GUI active per systemd but not yet answering `/health`, and a CLOSED circuit breaker allows a restart on the very first failure, so every boot restarted the GUI once. Fix: a unit that systemd started less than `START_GRACE_S` (120 s) ago and that is `active` or `activating` counts as starting (green, no failure, no restart). A stopped or failed unit is still restarted at once; one that is still not answering after the grace is restarted as before. Tests: `test_mgd_immune.py` (5, fake systemctl, written first and failing on the old code) and `tests/t_immune_boot.sh` (real boot, no restart/circuit incident, four units green).
