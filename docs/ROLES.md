# Free API roles (`mgd_roles.py`): see who works for which role, and respawn

Order (Immortal, 2026-11-30): "make a way for me to see the free api working with their specific role and even a respawn button". GUI tab **Free API roles**.

A role is one job in the GWT bound to an omnipool class: **head** (head of the GWT / immune system, class `code`), **vorstufe** (thinking pre-stage, class `json`), **okulus** (seeing and hearing, class `reason`). The omnipool (API-OMNI-BRAIN) ranks the models; the module only talks to it through the injected `fetch` and `llm`, holds no provider URL and never sees a key value (test `no_provider_url_and_no_key_in_output`).

## What the tab shows
Pool line (keys ok/total, models, probed, scanning) and one card per role: class, current model (provider, p, latency, n), up to 5 alternatives, the last live probe (ok, ms, reply), and the active bans with seconds left. The stub provider `t` and models whose last probe failed are never offered.

## Buttons
- **Probe**: one tiny live call to the role's current model ("Reply with exactly: OK"). Changes nothing.
- **Respawn**: bans the current model for `BAN_S` = 900 s, takes the next healthy one and PROVES it with one live call (up to `MAX_ATTEMPTS` = 3 candidates; failed candidates are banned too). `no_alternative` or `probes_failed` change nothing for the role. The pickers of the immune system, the Vorstufe and Okulus read the bans through `skip`, so the respawn really changes who works.
- **Rescan pool**: asks the omnipool to run its probe round again (`/api/lauf`).

## Stable order (measured trap)
The omnipool's `/api/waehle` order is exploratory: the same call returned a different first model on consecutive calls. The first live UI respawn banned a model the card was not showing. So the view, a respawn and the pickers all sort healthy candidates the same way: best `p` first, then latency, then name. The card's "current" is therefore the model the pickers really use first (tests `current_is_stable_best_by_p...` and `picker_order_is_stable...`).

## Endpoints
`GET /api/omni/roles`; `POST /api/omni/respawn {role}`, `/api/omni/probe {role}`, `/api/omni/rescan` (header `X-MGD: 1` required).

## Limits (honest)
Bans live in memory only (a GUI restart clears them). A probe proves that the model answers, not that it answers well. Roles map to omnipool classes, not to fixed models: with no ban, the omnipool's own ranking decides.
