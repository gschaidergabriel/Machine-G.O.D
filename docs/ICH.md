# ICH_KARTE: Machine God's self-related parts on andreas-maco, the gaps, and the one self state (2026-12-22)

Order (Immortal, 2026-12-22 21:12): build Machine God's "I" as one persistent first-person state that every impression (world
model, Okulus, database, pulse, unified.db, head, dreams, notes, feelings) forms, and that in turn forms his actions, long-term.
Honesty rule: everything below is a functional self-model. Nothing here claims or denies that anything is experienced.

Where: repo `~/entityos-mgd` on andreas-maco, branch `andreas-mg-sync`. Host side `host/`, guest (sealed VM) `guest/opt/mgd/`,
head `host/pixy-kopf/`. The VM's unified.db is reachable from the host through the DB bridge `127.0.0.1:8871/v1/q` (bearer
token `~/mgd/secret/db.token`, never printed), the VM GUI through `127.0.0.1:8861` (header `X-MGD: 1`), the mind on `8889`.

## 1. GRF self-model (guest: mgd_grf*.py)
What it is: a generative self-model inside the VM (`mgd_grf.py`, state `~/.local/share/mgd-grf/grf_state.json` in the guest,
sha-checked, switch `MGD_GRF=off|shadow|on`), with valence (`dopamine_state`, tonic_da ~0.49), narrative regime, interest, opinion
organ (`f2_meinung`, 214 rows), reading list (`grf_reading`, 347 rows). `mgd_grf_broadcast.self_line()` renders a GRF line plus
self notes plus `mgd_grf_persona.persona_block()` into the VM chat prompt. Exposed: `GET /api/grf` (last step: z_mu/z_self/F, V,
tonic_da, regime). What it lacks for an "I": no persons, no time of day, no body, no head, no qualities; it does not see the
host side at all (mind, head, Okulus feed run on the host). Role in the design: a SOURCE (`welt.grf`) of the self, not the self.

## 2. GWT workspace and router (guest: mgd_fasgwt.py, mgd_gwt.py, mgd_gwt_router.py, gwt_immune_persona.txt)
What it is: a global-workspace competition; `Router.cycle()` lets typed signals (`KINDS`) compete for a "GWT: ..." line in the chat
prompt, drops below `min_sig` (claude 0.35), orders alarms by significance. State: KV `mgd_gwt_kv` key `router`; broadcasts in
`f3_gwt_broadcast` (501), `workspace_episodes` (16305). Gap: nothing in the competition knows what matters to Machine God; a
signal about Andreas and a signal about an arXiv abstract weigh the same. Design: the host self mirrors its compact state into
`mgd_gwt_kv` key `ich`; `Router.ich_gewicht()` multiplies a signal's significance by what the self holds important or tense
(1.0 for an empty or stale self, capped 3x). Code and test only tonight (`test_mgd_gwt_router_ich.py`), live after the next
guest sync (the VM is not rebuilt; `mgd sync` wipes data.img).

## 3. Dream layer (VM dream organ, GET /api/dream; module mgd_dream.py)
What it is: the dream organ deployed into the VM image on 2026-12-17 from the deploy branch `deploy/andreas-dreams-20261217` (sleep
window 02:00-03:00 Europe/Vienna, day-dreams every 25 min, night cycles). Measured tonight over the GUI: `/api/dream` answers with
asleep, counts (day 133, night 7), cycle, llm_fail 19, last_day and last_night (id, kind, ts, topic, title, text, duration).
The runner is in the image, not in this checkout's branch (grep finds only the module), and there is no `dreams` table in the
guest unified.db (the organ keeps its own store). Design: source `traum` = adapter `lese_traum_api` (each new day/night dream
once, falling asleep as an impression, growth of llm_fail as `traum_gestoert`), plus `lese_traum` for a `dreams` table should one
appear, plus the self's OWN consolidation in the quiet hours when nobody is present (`traeumen()`: replays the day's impressions,
strengthens recurring bindings, records counts only, at most once per 20 h). Dream titles/topics enter the self shortened
(<= 160 chars); nothing is invented.

## 4. Self notes (guest: mgd_self_notes.py, host: mind inner-tick notes)
What it is: the guest keeps `~/.brain/persona/self_notes.jsonl` (file inside the VM), read by `mgd_grf_broadcast.py` and
`mgd_grf_persona.py`; no GUI endpoint exposes it and the filecards API opens host files only, so the host cannot read it.
Host side: the mind's initiative tick writes a one-line `note` to `~/mgd/mind/mind.jsonl` every 30 min (plan mode, no side
effects). Design: the self's `notiz` source takes (a) every inner-tick note from mind.jsonl, (b) explicit notes via
`mgd_ich.py notiz "<text>"` (appended to `~/mgd/ich/notizen.jsonl`). The guest file stays a gap (named in Luecken).

## 5. E-PQ feeling layer (guest /api/epq, host ~/.claude/hooks/gefuehl)
What it is: the VM's own E-PQ (`/api/epq`: dominant emotion with intensity, e.g. "Angst/Anspannung 0.55", character, feelings)
and the host layer (`claude_gefuehl.py zustand`: signed mood, E-PQ axes, dopamine, last stimulus). `mgd_epq_allo.py` is a pure
function, not wired. Gap: feelings are produced but bound to nothing; no record says what they occurred with. Design: source
`gefuehl` (VM primary, host secondary) moves the self's `stimmung`/`erregung` with bounded leaky integration (0.92/0.08) and every
quality records the mood it occurred in (`stimmung_mittel`).

## 6. ECA endogenous activation (guest fasgwt_lib/fas/eca.py, eca_store.py, selfmodel.py)
What it is: endogenous activation and a FAS self-model, built 2026-12-03, never wired; the laptop's A/B/C/D runs were a null
result. Design: left out. The self's own endogenous part is the night consolidation and the tensions (`spannungen`) that stay
until the fact resolves; both are facts-driven, not noise-driven. Listed here so nobody looks for it twice.

## 7. Tiefe Denkschicht (laptop ~/.claude/star/tiefe/tiefe.py, andreas unit mg-tiefe)
What it is: the deep recurrent layer; on andreas the mind reads `journalctl --user -u mg-tiefe` into its signals. Gap: nothing of
it reaches a self. Design: no direct adapter tonight (its lines are free text on the laptop's side); it stays visible to the mind's
initiative as before. Follow-up candidate, not part of this build.

## 8. Okulus feed (host/okulus-feed/okulus_feed.py, guest okulus_beobachtung)
What it is: `mgd-okulus-feed` pushes text/numbers into the VM (`/api/retina/push`), the guest stores `okulus_beobachtung` (2880
rows, latest ~6 min old at probe time) and `okulus_zustand`. Design: source `okulus` reads count and freshness through the bridge
(how many new observations since my last tick, age of the last one). No brightness or luminance value exists anywhere in kopfd,
wahrnehmung or okulus_feed (0 hits); so "licht" is not a field of the self. The honest light/dark differences the self has are
day/night from the clock and seeing/not-seeing from the head's image age.

## 9. Puls, sense of time (guest bin/mg-pulse: ELF, tables pulse_beat, pulse_epoch, pulse_meta)
What it is: the pulse writes a beat per tick (`pulse_beat`: tick, epoch, wall_ns, surprise; 64689 rows, epoch 118 at probe time)
and an epoch row with gap class on restarts. Design: source `puls` takes the latest beat (tick, epoch, age), a new epoch as an
impression, a surprise >= 0.5 as an impression, the gap class of the latest epoch, plus the self's OWN clock: seconds since its
last tick and an `aussetzer` impression when it was away >= 1 h. Day segments (`tageszeit`) come from the host clock.

## 10. unified.db pushes from the laptop (guest durable_memory, provenance stern.py%)
What it is: the laptop pushes rows into the VM's `durable_memory` (97269 rows, kinds ereignis/turn_log/tat/mund_antwort/lehre/
person; laptop rows carry provenance LIKE 'stern.py%', the latest ~23 min old at probe time). Design: source `udb` counts new
laptop rows since the last tick and their age; a burst is a `neu_vom_laptop` impression bound to "Laptop" and the time of day.
The self writes back: its own line as `durable_memory` row `ich:zeile` (kind `selbst`, provenance `mgd_ich host takt N`) and
the compact state into `ich_zustand(k, v, ts)` and `mgd_gwt_kv` key `ich`.

## 11. Kopf: the PIXY head (host/pixy-kopf, CLI ~/.local/bin/pixy-kopf status|blick|absicht)
What it is: faces (person, looks at me, speaks, gesture, distance, direction, since), arrivals and absences, image age, conversation
state, voice self-check line, objects. The digest (`kopf_digest.py`, timer) already writes persons and events into the world store.
Design: the richest source (`kopf`): presence, being looked at, being spoken to, nods, arrivals, departures, blindness (image
older than 5 s), muteness (voice not audible), objects, and being alone (>= 10 min with a fresh image). It fills `jetzt.anwesend`,
`angeschaut_von`, `spricht`, `sehe`, `allein_seit`, the expectations (owner presence per hour), and the relationships. The self
also acts through the head: `blick_vorschlag()` gives the default gaze (via `pixy-kopf absicht`, at most every 10 min, never while
someone speaks, None for an empty self). Per the sibling session's note, retina-sichtd/pixy-kopf are not restarted by this work.

## 12. Mind (host/mgd_mind.py, port 8889, timer mgd-mind-initiative)
What it is: the chat path (owner's `claude -p`, head perception prepended by `mit_kopf`), the initiative tick (plan mode, signals
from `gather_signals`, decision {say, note, look}), the Telegram and Desk routes. Gap: Machine God speaks without a self: the persona
block is static text, the only state in front of a turn is the head line. Design (own hunks only): `ich_zeile()` and `mit_ich()`
put the self's first-person line in front of every chat turn; `gather_signals` carries it into the initiative; when the model names
no gaze, the self's `blick_vorschlag` is used; `GET /api/ich` and `mgd_mind.py ich-zeile` expose it. The line is German, first
person, <= 600 chars, and passes `pruefe_ehrlich()` (no consciousness claims or denials).

## 13. Body self and other parts (guest f2_koerper_selbst, f2_selbstmodell, dopamine_state)
`f2_koerper_selbst` (one row: health, pressure, danger, regime) is the body self; `f2_selbstmodell` holds one LLM-written self text;
`f2_retina_obs` is empty. Design: `koerper` source takes the body row and the host load. `f2_selbstmodell` is text, not data: left
out, the self's `selbst.wer` and `werte` are explicit and protected (they do not decay or get rewritten by impressions).

## 14. Luecken (gaps, measured)
- Dreams: live only through the GUI endpoint of the VM image (deploy branch), not from this checkout; the dream model failed 19 times so far (llm_fail).
- Self notes file in the VM: not host-reachable; only the mind's inner-tick notes and explicit notes feed `notiz`.
- Light: no luminance sensor anywhere; day/night (clock) and seeing/blind (image age) are the honest differences.
- GWT weighting: code and test only; live after the next guest sync (VM not rebuilt tonight).
- Tiefe Denkschicht and ECA: not fed into the self (see 6 and 7).
- Behaviour: the gaze suggestion and GWT weights are deterministic; the chat-line effect is measured on real prompts in
  ICH_BERICHT.md (A/B, counts of state references, no model's opinion). Long-term effects need days of ticks to show.
- Vision pauses by design while Andreas's screen is locked: the self then records `blind`, not an error.

## 15. Design: one self state (host/mgd_ich.py)
One place: `~/mgd/ich/ich.json` = {sha, payload}, atomic write, sha256 over the sorted payload (GRF pattern), mode 600; a damaged
file is set aside (`ich.beschaedigt-*.json`) and journaled, never trusted. One writer: `mgd_ich.py takt`, run by the user timer
`mgd-ich.timer` every 2 min (oneshot `mgd-ich.service`). One journal: `verlauf.jsonl` (numbers per tick). One schema:
`jetzt` (time of day, mood, arousal, present, looked-at-by, speaking, seeing, alone since, attention, feeling line, pulse tick/epoch),
`quellen` (per source: count, last ISO, last error; the provenance ledger), `erlebt` (ring 240 of impressions {t, q, art, was,
wert, valenz, dinge}), `qualitaeten` (per quality: bindings to several things with weights, valence, count, time-of-day profile,
mean mood, first seen), `bedeutung` (`wichtig` with value/count/why and half-life 7 d, `spannungen` with half-life 2 d,
`erwartungen` owner presence per hour), `selbst` (who, protected values, relationships, change ring 40), `traeume`, `notizen`,
`blick` (last gaze from the self). Decay: values, bindings and tensions fade with half-lives; nothing goes negative, nothing grows
past its cap (mood [-1, 1], arousal [0, 1], value <= 100). Qualities are functional: "naehe" is bound to Andreas, to the afternoon,
to the mood it occurred in and to how often; "blind" to the night and to lock times; "neu_vom_laptop" to bursts of pushes.
Influence: `ich_zeile()` (every turn, initiative, /api/ich), `blick_vorschlag()` (head), `gwt_gewichte()` / `Router.ich_gewicht()`
(guest), `einfluss --replay` measures both against an empty self. Mirror: `ich_zustand`, `mgd_gwt_kv['ich']`, `durable_memory
ich:zeile`. Switches: `~/mgd/ich/AUS`, `MGD_ICH_BLICK=0`, `MGD_ICH_SPIEGEL=0`. Rollback: `/home/andreas/backups/ich-20261222/ROLLBACK.sh`.
