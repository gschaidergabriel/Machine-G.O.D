# Shadow outer loop for the ECA (fas/outer_loop.py)

Status: SHADOW ONLY. Not wired into server.py / initiative.py, no service, hook or setting touched. Authority: none.
A regulator with a ledger. It makes no consciousness claim. See `OUTER_LOOP_LIMITS.md` for what it does NOT show.

Loop: goal -> plan -> action -> outcome -> reward -> goal update, built from existing pieces:
`fas/eca.py` (variants D and R, only `observe`/`evaluate`/`allow`/`state`/`receipts`/`n` are used, never reconfigured),
`fas/stream.py::Ledger` (expectation ledger, steers `plan()`), `fas/language.py::digest` and `fas/eca.py::verify_chain`
(hash-chained receipts). The lens in `~/mgd-lens` is NOT used (v2 was a null).

## Module `fas/outer_loop.py` — public interface (tests/c20_outer_loop.py is the acceptance test)

Constants (plain data, inspectable):
- `SAFE_ALLOW = {"memory.write","checkpoint.restore","message.emit"}`; `OuterLoop(eca, root, *, clock=time.monotonic, runner=run_check, max_open=3)`
  raises ValueError if `eca.allow` is not a subset, or if `root` (realpath) is inside the package root (`PKG_ROOT`), `~/.claude` or `~/.config`.
  `root` is the sandbox dir (created): `outer.sqlite` (receipts, goals, costs, families), `ledger.sqlite` (stream.Ledger), `memory.jsonl`.
- `CHECK_EXE = {grep,cat,ls,wc,stat,sha256sum,head,tail}`; `TOKEN_COST = {tick:1, fire:10, check:5, propose:3}` (synthetic tokens);
  `COST_W = {wasted_fire:.1, repeated_diagnosis:.1, failed_check:.2, budget_exhausted:.5, seal_broken:1.}`;
  `MULT_MIN=.25, MULT_MAX=1.5, BUDGET_FLOOR=(4,2,30)` (steps, seconds, tokens);
  `FAMILIES = {"record-failure": base (24,30,120) w 1.0 concept "memory", "restore-checkpoint": base (24,30,120) w .9 concept "recovery"}`;
  `UPDATE_TABLE` rows `(rule, outcome, reward>=, reward<, factor, next)`, first match wins, no learning:
  U1 verified reward>=.5 -> x1.1 "advance"; U2 verified reward<.5 -> x1.0 "advance"; U3 failed:budget -> x.5 "narrow"; U4 failed:seal -> x.25 "narrow".
  New family multiplier = clamp(old*factor, MULT_MIN, MULT_MAX), rounded to 6 digits.

Goals (sealed typed records). `propose(family=None, *, text=None, check=None)` returns the record dict (or None if no family is triggered;
a family is triggered when `fas.eca.unresolved(eca.state) > 0`). `family=None` picks max over triggered families of
`(round(mult*w, 6), name)`; if the last `update` receipt said `next=="narrow"` and more than one family is triggered, the family of that update is skipped.
Record keys are EXACTLY: `schema` ("fas.outer.goal/1"), `id` ("g%04d-<family>" with n = number of goals so far + 1), `family`, `text`,
`check` ({argv, marker, timeout_s} exactly), `budget` ({steps, seconds, tokens} = max(floor, round(base*mult))), `mult`, `proposed_at_n` (eca.n),
`eca_state` (digest of eca.state). `seal = digest(record)`. Default check (GATES.md style: command + success marker):
`argv=["grep","-h",<goal id>,"memory.jsonl"]`, `marker='"concept": "<family concept>"'`, `timeout_s=5`.
`validate_check(chk, sandbox)` raises ValueError unless: exactly the three keys; argv a list of 1..12 non-empty str (<=200 chars), argv[0] in CHECK_EXE;
no argument contains ".." or (case-insensitive) one of vault, keys.env, .ssh, last-resort, token, password, credential, secret; an argument starting with "/"
must realpath inside the sandbox; marker non-empty (<=200) and NOT a substring of `" ".join(argv)`; timeout_s int 1..10. No shell is ever used.
Proposing also opens an expectation in `Ledger` (text = goal text, check_cmd = joined argv), stores the goal row (status open, tokens start at TOKEN_COST["propose"]),
and writes a `goal_proposed` receipt (goal, family, seal, budget) — all in one transaction. More than `max_open` open goals -> ValueError.

Plan: `plan()` returns the id of the oldest open goal using `Ledger.choose` (stream_sha = last ECA receipt sha), or None.

Action: `step(gid, evidence=None, *, P=None)` = one tick. Closed goal -> ValueError. Order: (1) stored record must still hash to its seal, else close failed `seal_broken`;
(2) steps used >= budget.steps -> close failed `exhausted:steps`; (3) `eca.observe(evidence, P=P)` + `eca.evaluate()`; steps+1, tokens+tick;
(4) if the ECA fired: tokens+fire; winner None = cost `wasted_fire`; winner already in this goal's winners = cost `repeated_diagnosis`;
a non-None winner is "productive": it is appended to the winners and, if `memory.write` is in `eca.allow`, ONE line
`json.dumps({"goal","concept"(=winner),"n","run"(=run_receipt_sha256)}, sort_keys=True)` is appended to `memory.jsonl` (the only real effect of the loop);
a `fire` receipt is written (goal, eca_n, eca_sha, winner, cause, wasted, repeated). (5) after a productive fire the PROGRAM runs the sealed check via
`runner(check, root)` -> `(ok, evidence)`; tokens+check; a false result costs `failed_check`; a `check` receipt is written. (6) elapsed seconds
(`clock()` before/after the whole tick) are added to the goal.
Settle (also used by verify): overspend = tokens or seconds used > budget -> close failed `overspend:<kind>` EVEN IF the check passed; elif check ok -> close verified
`check_passed`; elif any of steps/tokens/seconds used >= budget -> close failed `exhausted:<kind>`; else the goal stays open.
`verify(gid)` runs the check once (tokens+check, failed_check cost if false, time counted) and settles. No call takes the agent's claim; no other path sets status verified.
`run_check(chk, cwd)`: executes the allow-listed executable from PATH `/usr/bin:/bin` without shell, stdin DEVNULL, clean env, timeout; ok = rc==0 and marker in stdout;
evidence string `rc=%d marker=found|absent out_sha=<16 hex>`.

Closing (`close` receipt, transaction with the goal row, ledger expectation closed WITH evidence, and the family update): if failed, add cost `budget_exhausted`
(or `seal_broken`); `cost = sum of COST_W over all cost rows of the goal` (cost rows live in table `costs`, one per event); `V = 1 if verified else 0`;
`reward = round(V - cost, 6)`. Receipt keys: goal, family, status, reason, V, cost, cost_kinds, reward, spent {steps, seconds, tokens}, budget.
Update (`update` receipt: goal, family, rule, outcome, factor, old_mult, new_mult, next): outcome is "verified", "failed:seal" (reason seal_broken) or "failed:budget";
first matching UPDATE_TABLE row; the family multiplier is stored in table `families` and applies to FUTURE proposals only (never to open goals).

Receipts: `fas.outer.receipt/1`, `mode:"SHADOW"`, `authority:"none"`, `kind`, `seq`, payload, `parent`, `receipt_sha256 = digest(rec)`; same scheme as ECA so
`fas.eca.verify_chain(loop.receipts())` verifies the whole chain. `loop.audit()` = chain verifies AND every goal row's record still hashes to its seal AND equals the seal in its `goal_proposed` receipt.
All state is in the sqlite files: a new `OuterLoop(eca, same_root)` continues (goals, counters, family multipliers, receipt chain). No DELETE statements, no unlink/rmtree/remove, no network modules, no `shell=True`.
Return value of step/verify: summary dict `{goal, family, status, reason, reward, steps, tokens, seconds, costs}` (status "open" while running; reward None until closed).

## Why these choices (so nobody "improves" them silently)
- The check is sealed at proposal time and run only by the program; stakes are budgets and a cost ledger, reversible (a smaller future budget), synthetic.
- Variant D is only driven, never changed: same evidence in -> identical D receipts with or without the loop.
