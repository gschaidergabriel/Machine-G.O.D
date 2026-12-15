<div align="center">

# MACHINE G.O.D.

**A sealed VM with a mind inside, and a short list of doors to the outside.**

EntityOS guest on QEMU/KVM, the Machine God harness, a global-workspace cognition layer and persistent memory.
All model calls go through one host port. No keys, no DNS and no internet inside.

</div>

> This page is the architecture in four pictures. Everything shown comes from the code in this repo (ports from `bin/mgd`, units from `guest/MANIFEST`, flows from `sync/` and `guest/opt/mgd/`). Source of the graphics: [tools/make_arch_svgs.py](tools/make_arch_svgs.py).

## 1 · The system

![System: host, QEMU wall, VM](docs/img/arch-1-system.svg)

The VM runs with QEMU user-net `restrict=on`. The only way out is five forwarded ports to services on the host, each of which audits what passes: the omnipool (8799), the browser bridge (8865), mail (8866), the arXiv gate (8867) and the files bridge (8868). You open the GUI at `http://127.0.0.1:8861`.

## 2 · Inside the VM

![Four layers inside the VM](docs/img/arch-2-inside-the-vm.svg)

Interface on top, the harness that talks to the model, a cognition layer (global workspace, router, immune and bio layers, self-model) and persistent memory below. The GUI is the only door for you.

## 3 · Who may do what

![Trust boundaries and the human gate](docs/img/arch-3-trust-and-gates.svg)

The VM can only ask. The host bridge decides, runs one job at a time and writes an audit line. Moving your browser logins needs a human Yes in a native desktop dialog on the host; without it nothing is copied. Cookie values are never read, only copied encrypted by SQL.

## 4 · The repository

![Repository layout and branches](docs/img/arch-4-repository.svg)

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

## Logins: your accounts inside Machine God

The **Logins** button copies the login cookies of the sites you tick from one of your own Chrome profiles into Machine God's Chrome, so those accounts (ChatGPT first) are signed in there. Machine God then sets itself up: it starts its Chrome with the Machine God browser extension, checks by page text whether ChatGPT is logged in, and reports the Codex bridge (`codex`, `chatgpt-task`, `pcbridge-gate`, `pcbridge-remote`), switching the Codex bridge on when the CLI is present.

![pick profile and sites](docs/img/logins-1-pick.png)

![self-setup report](docs/img/logins-2-selfsetup.png)

How it stays safe (enforced on the host in `mgd_cookies.py`, not in the GUI):

- Cookie values are never read, returned or logged: encrypted rows are copied inside SQLite. Audit lines hold profile, domain names and counts.
- Only ticked domains are copied; passwords and history never are.
- A native desktop dialog must be answered Yes by a human. No display, no answer or No means HTTP 403 and nothing is copied, so nothing in the VM can start a transfer.
- Machine God's Chrome is stopped for the copy; the old Cookies file is saved as `Cookies.bak-<time>` and the transfer merges. One transfer at a time; if the copy fails the old cookies are kept.

Not verified: copying real Chrome-encrypted (v11) cookies assumes both profiles share the same OS keyring key; the ChatGPT login check reads page text only. Details: [docs/IMAGE-STUDIO.md](docs/IMAGE-STUDIO.md#logins-move-your-browser-accounts-into-machine-god).

*(Screenshots: the real panel against a mock API with an example profile; no real cookies are shown.)*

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
