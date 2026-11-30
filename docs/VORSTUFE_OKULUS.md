# Pre-stages: Okulus and the thinking Vorstufe (`mgd_okulus.py`, `mgd_vorstufe.py`)

Order (Immortal, 2026-11-30): keyword **cognitive offloading by pre-filtering**. Two pre-stages sit in front of the main cognitive layer (the GWT/GRID): **Okulus** for seeing and hearing, and an unnamed **Vorstufe** for the thinking itself. Everything else (world model, router signals, immune alarms) converges in them. Machine God itself receives only the **evaluation**: one dense, information-rich, short text. Both pre-stages call models only through the omnipool (API-OMNI-BRAIN); no local model, no provider URL in the code (test `no_provider_of_its_own`).
Ported from FranKenstein (`vorraum/vorstufe.py`, minipc `okulus/`). Acceptance = `test_mgd_vorstufe.py` (11) and `test_mgd_okulus.py` (16), written before the modules.

## Vorstufe (thinking)
One call per turn on the retrieval candidates: hypotheses and counter-hypotheses, at most 3 `broadcast_ids` (only ids that exist), tool choice from a fixed list, epistemics (known/unknown), at most 3 self-queries answered by the guest's RL2, ONE reflection round (never a round 3), one negotiation. A world model is carried in the same envelope: `world_facts` typed FACT/OBSERVATION/PROPOSAL/EFFECT/AUTHORITY (a wrong or mixed domain is dropped), `self_state`, `impact`. The NEEDLE effect check is mechanical (regex), not the model's opinion. Secrets are redacted before anything is sent. Lessons (max 20) persist in the GWT store KV `vorstufe_lessons`.
Fail open: any failure means the thinker simply gets no package. Router signal `vorstufe.package` (producer `vorstufe` only).

## Okulus (seeing and hearing)
Own Retina only (text, never an image), hearing as numbers/labels only, and GRID posts (own posts and Retina copies skipped). A thalamus (hashed bag-of-words, per-channel habituation, burst/relay thresholds) skips routine input; one model call then yields a possibility space plus a judgment (`bewertung`, `moeglichkeiten` with p / expected / refuted-if, `urteil`, `lehre`). Memory in `okulus_*` tables in its own file `gwt-immune/okulus.db` on the brain disk (never the shared `unified.db`: Okulus writes every beat, and a VM kill mid-write leaves a hot journal that RL2's read-only index sync cannot read, which then drops every db document from the index; measured as `t_brain` failing on the third boot); learning by Brier score, lessons must cite decided readings; readings expire after 7200 s. Pacing: 120 s minimum gap, 600 s heartbeat, error backoff 2^n. After 5 decided readings it posts `okulus.urteil` to the GWT only when relevance >= 0.6, confidence >= 0.6 and the content changed. The hand-over is the processed verdict only.

## The evaluation text
`POST /api/gwt/auswertung {prompt,cands}` composes `[LAGE]` (Okulus) + `[DENKEN]` (Vorstufe incl. world model) + `[SIGNALE]` (router line), max 1200 chars, secrets redacted, each part with its own share. Load relief is measured: Vorstufe `entlastung` = in_chars/out_chars/share/picked/of; Okulus = seen/thought/habituated/share.

## Switches (all default safe)
- `~/.machine-god/gwt-vorstufe/AUS` turns the Vorstufe off; `~/.machine-god/gwt-vorstufe/ON` makes the prompt hook use `/api/gwt/auswertung` (default OFF: the hook keeps using `/api/gwt/cycle`; fallback on timeout/error).
- `~/.machine-god/okulus/AUS` stops Okulus; without `VORSTUFE_GATE_AN` the thalamus only measures (rows in `okulus_vorstufe`) and every beat still thinks.
- `MGD_OKULUS=0` turns the 30 s thread off.
- Endpoints: `GET /api/gwt/okulus`, `GET /api/gwt/vorstufe`, `POST /api/gwt/okulus/tick`, `POST /api/gwt/auswertung`.

## Deviations and limits (honest)
- The thalamus constants (DIM 128, EMA tau 90 s, BURST_Z 3.0, RELAY_Z 1.5) are my approximation of Okulus's, not byte-copied.
- Not ported: hearing "zusammenschau" (no microphone in the guest), the GRID-cell/EntityOS hyperposition senses, the Claude/GRID output split (collapsed into one gated GWT post).
- Verified by unit tests with stub models; live model quality is not measured yet. The relief numbers come from character counts, not answer quality.
