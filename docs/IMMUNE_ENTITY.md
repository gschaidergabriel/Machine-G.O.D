# Machine God immune entity (design, 2026-12-15)

Gabriel's order (2026-12-15, after the brain-disk rebuild): build into the immune system a tool that fixes exactly such faults by itself. The immune system keeps everything in shape from the inside, and it also gets a smallH outside the VM that can repair and restart Machine God from the outside (and from the inside too).

The immune system is its own entity, with a continuous unified.db and every mechanism for learning from faults. FranKenstein feels its body, notices everything and tells the immune system what to fix. A strong coding model then takes over the immune role and writes into the same DB, so the two are one entity. When it needs help, it calls strong coding models with the keys, including Claude Code.

In the UI there is a mode "Claude Code + auto omnipool" with three variants: default model, auto, and intelligence. Intelligence uses Claude Code as cleverly as possible: it switches models, tries things, keeps planning new strategies to stay token-neutral, and puts as much as possible on the omnibrain.

## What exists (measured 2026-12-15)
- **Guest `mgd-immune.py` (369 lines, root, systemd):**
  - circuit breaker per guest unit, probes, restart waves, kill file `AUS`, shadow unless the file `ARMED` exists;
  - escalation = `claude -p` through the omnipool as user mg;
  - its own `immune.db`.
- **Guest `mgd_gwt_immune.py` (486 lines):** the GWT's own immune system (frozen smallH persona, equilibrium with settle/rollback, best coding model from the omnipool, daily improver). Docs: `docs/GWT_IMMUNE.md`.
- **Host:** nothing watches Machine God from outside. `bin/mgd down` kills qemu without a clean guest shutdown, which leaves the data disks with an unreplayed ext4 journal (`needs_recovery` on brain.img and data.img).
- **Keys:** the guest holds no Anthropic key. `mgd_sync` strips the ANTHROPIC_* variables on purpose (22cabc4), and the "anthropic" models in the guest are served by the omnipool's free route.

## Faults of 2026-12-15 the entity must handle alone (first playbooks)
| Fault | Sign | Repair | Check |
|---|---|---|---|
| Bridge misses the 10 s init (host load) | chat exit 22 "Agent bridge did not initialize" | warm + retry (done in eece790) | chat round trip |
| Persistent log replayed as one run | eea replay_ok false after restart | code fix + test (0255e7b) | t_eea |
| Unparsable JSONL line hides state | /api/grf last=null | per-line guard (b381373) | test |
| Brain DB polluted by host rows | /api/brain rows above bootstrap bounds | rebuild unified.db while **keeping MG's own tables** (pulse_*, dopamine_state, f2_meinung, grf_reading) | BRAIN_OK + pulse ticks keep growing |
| Offline edit undone by journal replay | file malformed after boot | clean shutdown, or `e2fsck -fy` before any `debugfs -w` | needs_recovery = 0, sha after write |
| Disk/tmp too small for a selftest copy | "database or disk is full" | free space or move the copy | GWT_OK |

## Architecture: one entity, two places, one memory
1. **Memory (one continuous DB):**
   - `~/mgd/immune/unified.db` on the HOST, so it outlives VM crashes and disk rebuilds: host schema, own rows only.
   - Tables: incidents, symptoms, repair_attempts, outcomes, playbooks (with success counts), body_state, repair_requests, budget_ledger.
   - The guest reaches it through a host endpoint on guestfwd `10.0.2.100:8869` and spools locally when the host is unreachable.
   - Every writer (guest immune, host watchdog, FranKenstein, an escalated coding model) writes as the same entity id, `mg-immune`, plus a `worker` field saying who acted.
2. **Inside (guest `mgd-immune`, extended):** probes, plus the playbook runner for in-guest faults (units, DB integrity, disk, GUI endpoints, bridge). It learns: a playbook's success rate decides whether it runs, and a new fix becomes a playbook only after its check passed.
3. **Outside (host `mgd-immune-host`, systemd user unit, smallH via omnipool):**
   - watches heartbeats (GUI /health, the immune heartbeat, qemu pid);
   - restarts the VM with a clean shutdown (`system_powerdown` over the QMP socket, fall back to kill + `e2fsck -fy`);
   - does offline repairs on the disk images (backup first, own-tables rule);
   - deploys through `image/patch_image.py` with rollback;
   - can restore snapshots.
4. **Body sense (FranKenstein):** the time block, pulse, cdaemon, GRF and /api/* feed `body_state`. The in-guest agent gets a tool `report_fault(symptom, evidence, priority)` that writes a `repair_request`; it can also see the immune status.
5. **Escalation ladder (cheapest first):** playbook → smallH diagnosis (omnipool) → strong free coding model (omnipool `code`) → **Claude Code headless on the host**, over the logged-in `claude` CLI (Gabriel 2026-12-15: no API key); nothing of it enters the VM. Each step:
   - works in a throw-away git worktree;
   - must pass the relevant tests + a live check;
   - is then deployed via patch_image with rollback.
   It is logged in the immune DB and in `merke.py tat`.
6. **UI mode "Claude Code + auto omnipool"** (model picker group `claudecode`), served by the host relay; its paid route is the host's logged-in `claude` CLI, no API key:
   - `claudecode-default`: the Claude Code default model.
   - `claudecode-auto`: the omnipool decides per request, and Claude only when the pool fails the task.
   - `claudecode-intelligence`: a planner that tries strategies (pool first, Claude for planning/review only, model switching, caching, splitting the task). It records cost and outcome per strategy in the immune DB and prefers the cheapest strategy that passed (a bandit), so it stays token-neutral.

## Guardrails
- Shadow by default, armed by file. There is a kill file in the guest and on the host.
- Never touches the vault, host hooks, money/trading code or gate code. Never deletes real data without a backup; data deletion outside a rebuild Gabriel ordered stays his call.
- Every repair has a backup + rollback + a mechanical check. A fix that fails its check is rolled back and stays an incident.
- **Paid model calls (Claude Code with keys): a daily budget cap set by Gabriel, logged in budget_ledger;** the entity stops escalating when it is reached.
- Coordination: before a VM restart the host watchdog posts to the Buero / other sessions and waits for a free window, except in a real outage.

## Phases (each its own commit series, gates first)
- **P1 Outside + memory:**
  - host `mgd-immune-host` (shadow), immune unified.db + guestfwd API;
  - clean shutdown + journal replay in `bin/mgd down`;
  - playbooks for the six faults above.
  - Gate: an injected fault of each kind is detected and repaired, or planned in shadow, with an incident row.
- **P2 Inside + body sense:**
  - guest mgd-immune writes to the shared DB;
  - FranKenstein's `report_fault` tool;
  - playbook learning.
  - Gate: a report from the chat agent becomes a repair_request and a closed incident.
- **P3 Escalation:** omnipool coding model → Claude Code headless on the host in a worktree, test gate, patch_image deploy, budget cap. Gate: an unknown injected fault is fixed by an escalated model and is rolled back if its check fails.
- **P4 UI mode:** model group `claudecode` with the 3 variants through the host relay, plus the strategy ledger. Gate: each variant answers a chat round trip, and intelligence logs strategy + cost.

## Gabriel's decisions (2026-12-15)
- Budget (Gabriel 2026-12-15, "NO CAP BUT AS LESS AS POSSIBLE"): no hard daily cap; Claude Code is the last rung after smallH and the omnipool coder, every paid call is logged in budget_ledger, and an optional `CLAUDE_CAP` file (a number) in the state dir restores a daily cap.
- Start mode: shadow first. A playbook is armed once it has passed an injected-fault test (file `ARMED`). The brain rebuild has its own arm file (`ARMED_brain_rebuild`) because it deletes rows.
- Order: P1 (outside + memory) first.

## P1 contract (acceptance = `host/test_mgd_immune_host.py`, written before the code)
- Module `host/mgd_immune_host.py` (stdlib only). Its state dir is `$MGD_IMMUNE_HOST_DIR` (default `~/mgd/immune`), holding `unified.db`, `AUS` (kill), `ARMED`, `ARMED_brain_rebuild` and `HOLD` (another session holds the VM: no restart).
- `ImmuneDB`: tables incidents, repair_attempts, playbooks, body_state, repair_requests and budget_ledger. Every row carries entity `mg-immune` and a worker.
- `tick(env)`: probe → match playbooks → shadow: record the plan; armed: run the actions through `env.run`, then check → record the outcome and update the playbook stats.
- Playbooks:
  - `vm_down`: VM not running without a STOP marker → fsck + up.
  - `gui_unhealthy`: health failed 3 ticks in a row → clean restart.
  - `journal_dirty`: VM down + an image needs_recovery → e2fsck -fy.
  - `brain_polluted`: /api/brain rows above the bootstrap bounds → rebuild with own tables kept, only with ARMED_brain_rebuild.
  - `selftest_disk_full`: incident + link to brain_polluted.
  - `bridge_init`: chat.jsonl bridge failures → incident.
- Unknown sign → smallH diagnosis through `env.ask` (omnipool-smallh), stored in the incident.
- A playbook with a success rate < 0.3 after >= 3 tries is not run again; it becomes a repair_request (escalation in P3).
- `bin/mgd down`: QMP `system_powerdown`, wait up to 60 s, then fall back to TERM/KILL + `e2fsck -fy` on data.img and brain.img.
