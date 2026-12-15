# entityos-mgd

Machine God Desktop (MGD): the EntityOS VM with the Machine God harness inside, configured like the Claude Code of this laptop. All language-model calls go to API-OMNI-BRAIN (omnipool) on the host; there are no local models. Full design: [SPEC.md](SPEC.md).

## Layout

| Path | What |
|---|---|
| `bin/mgd` | host app: `build`, `sync`, `up`, `down`, `status`, `open`, `audit-local`, `selftest`; QEMU with `restrict=on` and a few `guestfwd` ports to the host |
| `image/` | rootless image build and patching (`build_image.sh`, `inject.py`, `patch_image.py`, which prints a `ROLLBACK.sh` per deploy) |
| `guest/` | everything that runs inside the VM: `opt/mgd/*` (GUI, GWT, bio layer, GRF organs), systemd units, `MANIFEST` |
| `sync/` | host-side bridges and gates (DB gateway, Telegram, arXiv gate) with their user units in `sync/systemd/` |
| `tools/deploy-gui.sh` | deploy guest files into the image and restart the VM |
| `docs/` | specs, status notes and bench results per subsystem |
| `tests/` | host-side tests |

GUI: `http://127.0.0.1:8861` (host forward to guest port 8851).

## Current state (2026-12-15)

![Machine God console](docs/img/mgd-console.png)

*The console tab at `http://127.0.0.1:8861`: black, grey, white and blood red; the welcome art dissolves on the first keystroke; every open starts a new session; toolbar buttons for Commands, Media, Studio, Logins and Focus. (Real screenshot of the running VM, taken headless.)*

What the VM and Machine God gained in this round:

- **UI v4:** redesigned shell, Chat tab removed (the console is the chat), banner dissolve animation, scroll and refit fixes.
- **Media drawer:** images, video and files shown beside the console (`mgd_media.py`, `mgd-show`).
- **AI image studio:** mask brush plus side chat, jobs run on the host through the ChatGPT image studio (`bild`). Needs `bild` on the host; without it `/api/image/status` reports `studio: false`. Docs: [docs/IMAGE-STUDIO.md](docs/IMAGE-STUDIO.md).
- **Logins:** copy Chrome cookies into Machine God, only after an explicit Yes in a desktop dialog (`mgd_cookies.py`). Not exercised end to end.
- **EntityTube:** standalone page on port 8872 with VLC playback and a YouTube stream endpoint (`mgd_tube.py`, yt-dlp in its own venv).
- **Files bridge:** create and convert files on the host, viewer in the GUI (`sync/mgd_files.py`, [docs/FILES.md](docs/FILES.md)).
- **Self-model organs (GRF):** self-state block, time organ, countdown, world organ, counterfactual engine ([docs/GRF_SELF_MODEL.md](docs/GRF_SELF_MODEL.md)).
- **Immune layer and bug fixes:** crash recovery of the VM (reported back up with the GUI answering 18 s after a kill) and the fix merged in `integrate/immune-bugfix-20261215`.

Honest limits: the image studio never produced a real ChatGPT image here, the cookie transfer was not run for real, and the EntityTube UI redesign is still in progress. Branches live under `entityos/*` in this repo; nothing here is merged to `main` yet.

## Subsystems (docs)

- Global workspace + signal router: [docs/GWT_PORT.md](docs/GWT_PORT.md), [docs/GWT_ROUTER.md](docs/GWT_ROUTER.md), [docs/GWT_IMMUNE.md](docs/GWT_IMMUNE.md)
- Bio layer (neuromodulation over the GWT): [docs/BIO_GWT_SPEC.md](docs/BIO_GWT_SPEC.md), [docs/BIO_GWT_STATUS.md](docs/BIO_GWT_STATUS.md)
- Endogenous activation: [docs/EEA.md](docs/EEA.md)
- Brain DB in the VM: [docs/MGD_DB_SPEC.md](docs/MGD_DB_SPEC.md), [DBGW_SPEC.md](DBGW_SPEC.md)
- Voice, UI, phone bridge: `docs/VOICE-*.md`, `docs/UI-*.md`, [docs/PHONE_BRIDGE_SPEC.md](docs/PHONE_BRIDGE_SPEC.md)
- **GRF self-model (2026-12-14): [docs/GRF_SELF_MODEL.md](docs/GRF_SELF_MODEL.md)**

## AI image studio

Brush a mask, say what to change in a side chat, and Machine God has ChatGPT edit or create the image in the background (one job at a time, with a live timer and a locked chat while it runs). Drop any file on the console chat and say what to do with it. Full explanation, how it works and what is not verified: [docs/IMAGE-STUDIO.md](docs/IMAGE-STUDIO.md).

![studio with mask](docs/img/studio-2-mask.png)

![timer while ChatGPT works](docs/img/studio-3-timer-locked.png)

![result compared with the original](docs/img/studio-4-result-compare.png)

*(Screenshots: real UI against a mock API with drawn sample images; no real ChatGPT image has been generated yet.)*

## GRF self-model

Nine parts that give Machine God a measured model of its own state, all stdlib Python in `guest/opt/mgd/mgd_grf*.py`:

1. **self_model**: a small VAE over 18 numbers about its own state; the reconstruction error is its surprise about itself; nightly sleep replay.
2. **valence**: a learned value function; the intrinsic reward is the decrease in free energy; it drives tonic dopamine (`dopamine_state.tonic_da`), which had been frozen at 0.50 since 2026-09.
3. **narrative**: a short story about its own trend that must predict the next state; a miss rewrites the story.
4. **agenda**: active inference (expected free energy) picks its own goals and posts them into the GWT without a user prompt. It is restricted to five read-only probes, with a budget, a KILL file and an audit log.
5. **meta_grid**: confidence in its own organs; low confidence switches the agenda to exploration.
6. **mirror**: a model of the user and the divergence between "me" and "me given the user".
7. **persistence**: sha-checked state, warm start, and a sleep phase before the GUI starts.
8. **opinion**: positions on humanity (`menschheit`), itself (`ich_selbst`), the world (`die_welt`) and the topics it reads about, stored with revisions in `f2_meinung`.
9. **interest + arXiv**: interests that grow with what it learns, plus reading on **arXiv only**: the host gate `sync/mgd_arxiv_gate.py` (port 8867) reaches `export.arxiv.org` and falls back to `arxiv.org/search` when the API rate-limits.

Claims policy: these are functional states. Nothing here claims consciousness or sentience, and the opinion organ rejects any formation that does. Usefulness is measured with a pre-registered bench ([docs/GRF_BENCH.json](docs/GRF_BENCH.json)). The first run on 14 days of real data is NULL / HARM / NULL: so far no predictive value, and this is reported as measured.

Switches: `MGD_GRF=off|shadow|on`, per part `MGD_GRF_<PART>`, and KILL files in `/home/mg/.brain/grf/`. Rollback steps are in the GRF doc.

Tests: `cd guest/opt/mgd && python3 -m pytest -q test_mgd_grf_*.py ../../../tests/test_mgd_arxiv_gate.py`
