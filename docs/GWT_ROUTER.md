# GWT router: every guest system into the workspace, calibrated (`guest/opt/mgd/mgd_gwt_router.py`)

Goal (Immortal, 2026-11-30): all systems converge in the GWT and exchange, but not every piece of information is worth sending. The router decides
**who** gets **what**, **how**, **when** and **why**, and it measures whether its decisions were right. Acceptance = `guest/opt/mgd/test_mgd_gwt_router.py` (written first).

## Model

- **Signal** `{system, kind, key, text, severity 0..1, value}` posted by a system. `sig = base(kind) * (0.4 + 0.6 * severity)`.
- **Kind registry** (fail closed, reuses `mgd_gwt.Registry`): non-competing kinds (class state/event, lanes state/veto) go through `register_kind`; competing kinds (class candidate, lane percept) register their system as a publisher.
  | kind | system | class/lane | base | ttl s | min interval s |
  |---|---|---|---|---|---|
  | `immune.unit_down` | immune | event/veto | .9 | 600 | 20 |
  | `omni.backend` | omnipool | state/state | .8 | 300 | 10 |
  | `connector.changed` | connectors | state/state | .4 | 600 | 5 |
  | `epq.mood` | epq | candidate/percept | .5 | 900 | 60 |
  | `retina.percept` | retina | candidate/percept | .6 | 120 | 5 |
  Retrieval hits (RL2) keep coming from the prompt hook as candidates.
- **Consumers** (who): `claude` (inject into the prompt, min_sig .35, interrupt severity .8, budget 260 chars), `gui` (pull, everything), `immune` (pull, `omni.backend`, min_sig .4), `epq` (pull, `immune.unit_down` + `omni.backend`, min_sig .6). The ledger is the audit consumer.
- **What / when gates at post time**: `unknown_kind`, `wrong_producer`, secrets redacted (`sk-...`, `Bearer ...`, `password|token|key = ...`, 32+ char blobs) and text cut to 160 chars, `unchanged` (same value as the last post of that kind+key), `baseline` (first look at a key with severity < .5 is stored, never routed: no news), `rate` (min interval). A newer pending signal with the same id supersedes the old one.
- **How (per consumer)**: pull consumers get items in a bounded inbox (100) with a cursor (`since`); items below the consumer's effective min_sig are dropped with `below_sig`; kinds outside the subscription are dropped silently (counted only).
  `claude` is decided at turn time: alarm (non-competing lane and severity >= interrupt) interrupts once without matching the prompt; competing lanes enter the GWT competition together with the RL2 candidates (relevance to the prompt decides); non-competing below the interrupt level = `not_interrupt`; over the char budget = `budget`; ttl over without winning = `stale:<last reject reason>`. Shadow mode decides and records (`shadow`), injects nothing.
- **Why**: bounded decision ledger (200) `{t, id, consumer, decision delivered|shadow|dropped, reason, sig}`; plumbing drops (`unchanged`, `rate`, `baseline`, not subscribed) are counters only.
- **Calibration**: per (consumer, kind) `used`/`unused` from the teaching signal of `/api/gwt/learn` (content attribution, the same one that trains the retrieval boosts). trust = (1+used)/(2+used+unused), UNKNOWN below 8 observations (then nothing changes);
  effective min_sig = clamp(base + 0.4 * (0.5 - trust), .05, .95). A system whose signals go unused gets a higher bar, a useful one a lower bar. Only `claude` produces outcomes; pull consumers are unmeasured (no adaptation, said so in `/api/gwt/calibration`).
- **Collectors** (pure, in the router module): omnipool up/down, immune unit states (gruen/orange/rot -> severity 0/.6/.9), connector switches. EPQ and Retina post through `POST /api/gwt/signal` (no collector yet).
- State: one KV key `router` in `mgd_gwt_kv` (last values, queue 200, inboxes 100, stats, ledger 200, this turn's delivered signals), written once per post batch / cycle / outcome.

## Endpoints (mgd-gui.py)

`POST /api/gwt/signal` (one signal or a list), `POST /api/gwt/cycle` now also takes `collect:true` (guest collectors post first) and returns `interrupts` and `dropped`, `/api/gwt/learn` merges the turn's delivered signals into the attribution and feeds the outcome back,
`GET /api/gwt/inbox?consumer=X&since=N`, `GET /api/gwt/why?n=`, `GET /api/gwt/calibration`.

## Limits (stated, not hidden)

Trust is measured against word overlap between payload and answer (the port's attribution), not against whether the answer was better. Interrupt text is advice, not an order. EPQ and Retina collectors are not built.

## Measured (2026-11-30, in the VM, dry cycle with `collect:true`)

The guest collectors read real state: right after boot the immune daemon had restarted `mgd-gui.service` (orange, severity .6). The router posted it, did NOT interrupt Claude (`not_interrupt`: below the .8 alarm level) and kept it for the pull consumers; a few seconds later all four units were `gruen`.
Side finding (not fixed here, other area): `mgd-immune` restarts `mgd-gui.service` several times during boot (incident log shows 4 restarts), probably probing the unit before it is up.
Test status: `test_mgd_gwt_router.py` 16 checks, `tests/t_gwt.sh` covers the endpoints (spoofed producer rejected, alarm interrupts, unknown consumer 404), `tests/run_all.sh` = 13 of 13 `t_*.sh` OK.

## Collectors: EPQ mood and Retina percept (`mgd_collectors.py`)
Two kinds were registered but nobody posted them. `gwt_collectors_loop` (every 60 s after a 90 s boot wait; `MGD_COLLECTORS=0` turns it off) reads the guest's EPQ status (no probe, so the personality state is not touched) and its OWN Retina (text only) and posts one signal each: `epq.mood` (key `mood`, value = the mood word) and `retina.percept` (key `screen`, value = the content hash, text cut to 160 chars and scrubbed). Severity 0.5, because the router treats a first post below 0.5 as a silent baseline. The router does the rest: an unchanged value is dropped, the per-kind rate limit applies, text is redacted. `POST /api/gwt/collectors/tick` runs one round, `GET /api/gwt/collectors` shows the last result. Not duplicated with the EPQ build of another session: this only transports the existing `/api/epq` state into the router.

## Amygdala and ACC in the router (2026-12-11, docs/AMYGDALA.md)
Two systems read the router and condense it. New kinds: `amygdala.alarm` (event / veto lane, base .9, ttl 600 s, min interval 10 s: the condensed alarm, severity >= .8 interrupts the main layer), `amygdala.prio` (candidate / percept, base .6, ttl 300 s), `acc.conflict` (candidate / percept, base .5, ttl 300 s, min interval 60 s). New pull consumer `amygdala` (every kind except `amygdala.*` and `acc.*`: no loop). New method `Router.absorb(ids, by)`: pending items another system has condensed into its own signal are not delivered to the main layer a second time; the ledger says `dropped / absorbed:<by>`. `mgd_amygdala` calls it only after its own post was accepted, so a failing amygdala leaves the originals untouched (fail open). Tests: `test_mgd_gwt_router.py` unchanged (19 checks), the new checks are in `test_mgd_amygdala.py` and `test_mgd_acc.py`.
