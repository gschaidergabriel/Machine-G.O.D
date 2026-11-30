# Why the session kept stopping, and the fix (2026-11-30)

Order (Immortal): "no stop till you finish Machine God ... you stop all the time, how can we fix that". Measured cause, not a guess:

1. The global `unlazy` Stop hook (`~/.claude/skills/unlazy/scripts/stop-hook.mjs`) looks for `GATES.md` (or `.unlazy/<scope>/GATES.md`) under the **session's cwd**, which is the agentzero prototype repo. The Machine God ledger lives in `entityos-mgd/GATES.md`, so for this session the hook found nothing and stayed silent (`target.files` empty -> `allow(null)`). Nothing held the session; every turn could end.
2. Even a found ledger holds a session at most `MAX_BLOCKS = 6` times in a row without progress (loop guard), so a ledger is a brake on laziness, not a guarantee.
3. Turns also end on their own when the model decides it is waiting (a background job, a long boot). Waiting must be done inside the turn with a blocking loop (`until ...; do sleep; done`, up to 10 min per call), not by ending it.

## Fix
- A **session-bound scope** in the cwd repo: `.unlazy/mgd-keepgoing/{GATES.md,session}` where `session` holds this session's id, plus an inert second scope `.unlazy/idle/` so the single-scope auto-pick never binds other sessions. The hook then blocks only the bound session (measured: block for the bound id, "none bound to this session; not blocking" for any other). `.unlazy/` is excluded in `.git/info/exclude`; nothing global was edited.
- Its single gate `K1` is true only when no gate of `entityos-mgd/GATES.md` is unchecked, so the hook holds the session until the real ledger is met (`frank-gate done` rc 0).
- Work in waves inside one turn, long waits as blocking loops, every remaining item as a gate in the ledger.

## Limits (honest)
- It is a brake, not a leash: after 6 blocks without any gate changing state the hook releases the session on purpose (anti-loop design); the user's own "stop" always wins.
- A new session needs its own `session` file (`node ~/.claude/skills/unlazy/scripts/gate-check.mjs --bind SESSION --scope mgd-keepgoing`).
