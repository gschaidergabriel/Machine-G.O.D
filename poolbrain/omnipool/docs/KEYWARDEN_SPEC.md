# Task: autonomous key rotation inside the omnipool (API-OMNI-BRAIN)  [repo = extracted live pyz, package `omnipool/`]

## Problem measured 2026-12-15 (live daemon, 24 h)
* 429/auth events are never recorded (no ledger, no event, anfrage has no key); rest state lives only in RAM (gehirn.KEYCOOL/KEYMODEL) and is lost on restart.
* NVIDIA slots NVIDIA_NIM_API_KEY/NVIDIA4_API_KEY and NVIDIA2/NVIDIA5 hold identical values (hash8 d8798240, 1c72c4ab): 10 slots = 8 distinct keys, each duplicate double-weighted.
* 10 NVIDIA keys have status "unknown" forever (never probed); groq3 "invalid" is never re-probed; nobody revives or rests keys on purpose.
* `gehirn.key_waehlen` (used by vorstufe.py and server.durchreichen /x/...) picks random.choice, only `smallh_bridge.key_waehlen` does least-in-flight.
* 429 rest is 90 s flat regardless of repeats; no per-key rate cap is learned.

## Build
New module `omnipool/schluesselwart.py` (stdlib only, names exactly as the acceptance test uses): KEYS, MODELREST, INFLIGHT, _geladen, _ai_log, AUS, distinct(p), select(p,m), benutzt(tok) ctx, merke(tok,p,m,status,text="",retry_after=None), ruhe(tok,sek,why), sichern(force), _laden(), sondiere(p,tok), zyklus(c, ask), schleife(dbfn, askfn), status().
Semantics (acceptance test encodes them):
* ledger per DISTINCT key hash8 (core.token_hash): calls, ok, r429, auth, e5xx, e0, consec, rest(ts), why, cap(rpm learned), win(last-60s call stamps), sondiert, models429; persisted in table keyledger(h8,data,ts) of omnipool.db (debounced 5 s), reloaded lazily.
* select(p,m): distinct tokens, skip resting keys and MODELREST[(h,m)]; order by in-flight (+1000 if load>=cap), load, random; stamp the call; None if all rest. File AUS (WART_AUS) = fall back to rest-skip only.
* merke: 200 -> ok, consec=0, cap*=1.1 after 10 quiet min. 429 -> consec++, cap = calls in last 60s (min, >=2), model rest = Retry-After else 15*2^(consec-1) capped 600; whole key rests when 2 distinct models limited within 60 s, or consec>=3, or text has quota words (daily/quota/billing...: 3600 s). 401/402/403 -> rest 3600 why=auth. 5xx/0 -> consec++; rest 120 s at consec>=6.
* zyklus (keeper, every 60 s): probe never-probed keys and auth-resting keys (>10 min) with GET <chat_url minus /chat/completions>/models; 200 revives, 401/403 keeps dead; update table `key` status; if a provider has all keys resting or >=3 limited in 10 min AND `ask` is given, ask one free model (<=12/day, >=5 min apart) for JSON verdicts [{h8,action:rest|revive|keep,rest_s}], apply clamped (rest_s<=1800, only known h8 of that provider, never revive an auth-dead key); write ereignis rows art="schluessel"; never log key values.
* status(): per key hash8, provider, slots, counters, resting_s, cap_rpm, load_60s, in_flight; plus duplicate_slots; never values.
Wire-in (small patches):
* `gehirn.key_waehlen`, `gehirn.limit`, `gehirn.key_ruhe` delegate to schluesselwart (limit(p,m,tok,sek) -> merke(tok,p,m,429,"",sek); key_ruhe -> ruhe) so vorstufe.py and /x/ passthrough rotate too; `smallh_bridge.key_waehlen` -> schluesselwart.select, `smallh_bridge.use_key` also enters schluesselwart.benutzt.
* server.py `_beschaffe`: call schluesselwart.merke on every outcome (200 incl. stream start, 429 with Retry-After and error text, 401/402/403 with text, 5xx, transport error status 0); /x/ passthrough likewise.
* server.py: GET /api/keys (header X-Omnipool:1) -> schluesselwart.status(); start `threading.Thread(target=schluesselwart.schleife, args=(core.db, lambda c: pool_frage(c)), daemon=True)` next to the planer thread.
* keep every existing test green. Do not touch key files or print values.
