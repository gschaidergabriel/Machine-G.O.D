# Machine God: sleep, day-dreams and night-dreams

Order (Immortal, 2026-12-16): the owner goes to bed between 1 and 2 at night; Machine God sleeps then too.
The bedtime is asked once at first setup and stays changeable in Settings. While awake it day-dreams
(a few seconds, on topics that occupy it); while asleep it has long night-dreams. Loop gets a sub-menu
"Dreams" with day- and night-dreams in separate colours; every reflection can be answered and opened
as a new session.

FUNCTIONAL design. Nothing here claims experience; "dream" names a scheduled consolidation process.

## What Project-Frankenstein's dream daemon does well (services/dream_daemon.py, read 2026-12-16)

Adopted:
1. Three phases: Replay (recent material -> patterns, triggers, unresolved, surprises, JSON),
   Synthesis (new hypotheses, causal links, deep patterns, updates confirmed/refuted/modified on old
   hypotheses), Consolidation (2-5 first-person image-like reflections, E-PQ homeostasis pull 0.15
   toward targets, memory boost +0.3 for touched memories, decay 0.95 for the rest).
2. Interrupt/resume: progress saved after every step into the db; a pause never loses work; resume
   continues at the exact phase.
3. Hypotheses live on across dreams (`dream_hypotheses`, status active/confirmed/refuted/modified).
4. Idle gate: no dreaming while the user is active.

Changed on purpose:
- PF dreams on idle + 6 h cooldown at any hour. Here night-dreams run only inside the owner's sleep
  window (bedtime..wake, crossing midnight), in up to 4 cycles about 90 min apart (first 20 min after
  bedtime), each cycle one full Replay->Synthesis->Consolidation. Later cycles carry the previous
  cycle's unresolved items forward, so one night is one long, connected dream sequence.
- PF runs a whole phase blocking. Here one tick runs ONE phase step (one model call), so a wake-up or
  a user message stops it within one tick.
- PF's idle measure falls back to "idle" when detection fails; here an unknown last-activity counts as
  idle only inside the sleep window.
- PF calls a local micro-LLM; here the model is the injected omnipool `llm(system, prompt)` (same as
  the cdaemon), never a paid route.
- New: day-dreams. Awake, every ~25 min (jittered 0.6-1.4x, configurable 5-240), one model call on a
  topic that currently occupies Machine God (open goals, words from its last reflections, the last
  conversation), 1-2 sentences, stored as kind `day` with its duration in seconds.
- While asleep the cdaemon's idle thoughts pause (`cd.asleep = True`); sensing/mood loops keep running.

## Settings (`~/.machine-god/dream/settings.json`)

| key | default | rule |
|---|---|---|
| bedtime | "01:30" | HH:MM 24 h |
| wake | "09:00" | HH:MM 24 h, bedtime == wake -> never asleep |
| tz | "" | IANA name from the browser; "" -> tz_offset_min, then UTC+7 |
| tz_offset_min | null | minutes EAST of UTC (browser: -getTimezoneOffset()) |
| asked | false | true once the first-setup question was answered |
| sleep | true | false -> never sleeps, no night-dreams |
| daydreams | true | false -> no day-dreams |
| daydream_every_min | 25 | clamped 5..240 |

Off switch: `~/.machine-god/dream/AUS` stops the dream loop (cdaemon wakes).

## HTTP (guest mgd-gui.py; desk forwards /api/*)

- `GET /api/dream` -> status (asleep, next_change, settings, cycle, phase, counts, last dreams)
- `GET /api/dream/list?kind=day|night&limit=50&before=<id>` -> `{"items":[...]}` newest first
- `GET /api/dream/settings`, `POST /api/dream/settings` (X-MGD: 1, JSON) -> cleaned settings
- `POST /api/dream/now` `{"kind":"day"}` -> one day-dream now (manual test button)

## Desk

- First start: if `asked` is false a card asks "When do you go to sleep?" (bedtime, wake), saves, sets `asked`.
- Settings tab: row "Sleep" with bedtime/wake, day-dream switch; saved to the guest.
- Loop tab: chips Reflections | Dreams | Log. Dreams has filter All | Day | Night; day = amber, night = indigo.
  Each dream and each reflection: "Respond" (inline answer -> new session with the dream quoted, sent)
  and "Open as session" (new session, quote pre-filled in the composer).
