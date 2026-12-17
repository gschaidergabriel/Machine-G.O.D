<div align="center">

<img src="docs/media/banner.gif" width="100%" alt="MACHINE G.O.D.">

# Architecture

### How you build a god that is not allowed out.

You are on the branch **`architecture`**. The product lives on [`main`](https://github.com/gschaidergabriel/Machine-G.O.D). The how-to lives on [`manual`](https://github.com/gschaidergabriel/Machine-G.O.D/tree/manual). This page is for the people who want to see the wiring.

</div>

---

## 1 · The system

![System: host, QEMU wall, VM](docs/img/arch-1-system.svg)

One computer, one sealed VM. QEMU runs it with user networking and `restrict=on`: the guest has no route to anything. What it *can* reach is a short list of `guestfwd` doors, each one a single host service that checks the request and writes a log line. The list below is read straight from the QEMU line in [`bin/mgd`](bin/mgd).

| Inside the VM it dials | On the host it lands at | Who answers |
|---|---|---|
| `10.0.2.100:8799` | relay `8880`, then pool brain `8799` | [`host/mgd_claudecode_relay.py`](host/mgd_claudecode_relay.py) in front of API-OMNI-BRAIN: model calls, your keys stay here |
| `10.0.2.100:8865` | browser bridge `8865` | its own Chrome, the image studio, login moves behind a human *Yes* |
| `10.0.2.100:8866` | mail bridge `8866` | host-side mail, audited; the VM holds no mail credentials |
| `10.0.2.100:8867` | arXiv gate `8867` | reaches `export.arxiv.org` and nothing else |
| `10.0.2.100:8868` | files bridge `8868` | [`sync/mgd_files.py`](sync/mgd_files.py): LibreOffice, pandoc, ImageMagick, headless |
| `10.0.2.100:8869` | immune host `8869` | [`host/mgd_immune_host.py`](host/mgd_immune_host.py): brings it back after crashes and reboots |
| `10.0.2.100:8874` | Android agent `8878` | only when the optional Android workbench is installed |

And two doors *in*, both bound to `127.0.0.1` only: the console GUI (`8861` → guest `8851`) and `8853` → guest `8852`.

On the host, next to the VM, `mgd up` also starts the Desk (`8874`, Rust server), the Rust UI (`8876`), EntityTube (`8872`) and the Telegram/WhatsApp setup bridge (`8879`). The two local bridges (`8868`, `8879`) refuse requests that do not come from the Desk.

When the brain runs inside the VM (`brain-in-vm.on`, made by [`tools/brainvm-install.py`](tools/brainvm-install.py)), the `8799` door is dropped and the only way to a model provider is a keyless allowlist proxy ([`sync/mgd_egress.py`](sync/mgd_egress.py), hosts in [`host/egress-allow.txt`](host/egress-allow.txt)).

## 2 · Inside the VM

![Four layers inside the VM](docs/img/arch-2-inside-the-vm.svg)

Four layers on one small Debian 13 machine, each a set of systemd units:

- **Interface** · `mgd-gui` on `:8851`: console, media drawer, studio, logins, EntityTube, file cards.
- **Harness** · the Machine God core (Rust) plus the agent CLI, with hooks, skills and plugins. It talks to models only through `10.0.2.100:8799`.
- **Cognition** · a global workspace (content competes, the winner is broadcast), a signal router, an immune layer, a bio layer (neuromodulation over the workspace), the GRF self-model in nine parts, endogenous activation.
- **Memory and body** · brain DB with an FTS5 ledger, a DB gateway with token auth, a pulse, a digital twin. Three virtual disks: the root overlay, `data.img` and `brain.img`.

Everything the image carries is listed in [`guest/MANIFEST`](guest/MANIFEST) (382 entries). A test ([`tests/test_guest_manifest.py`](tests/test_guest_manifest.py)) fails if a guest file is missing from it. That test exists because once one was missing and the GUI died on import, quietly, over and over, while the supervisor kept restarting it.

## 3 · Who may do what

![Trust boundaries and the human gate](docs/img/arch-3-trust-and-gates.svg)

The VM can only *ask*. The host bridge decides, runs one job at a time and writes an audit line. Two flows shown:

- **Image job.** Studio → bridge (`X-MGD: 1`, no `Origin`) → host tool → ChatGPT in the background, on your account and quota. No retries. The result is stored once with its version history.
- **Move my logins.** The panel names sites, the bridge counts, and then **you** must click *Yes* in a native desktop dialog. No display, no answer or *No* = `403`, nothing copied. Cookie values are never read; rows are copied encrypted by SQL.

Secrets (bot tokens, API keys) go from the setup UI straight into the host vault and are never shown again, not even to the thing that asked for them.

## 4 · The repository

![Repository layout and branches](docs/img/arch-4-repository.svg)

That sketch predates the one-repository layout. The current map of `main`:

| Folder | What |
|---|---|
| `bin/`, `host/`, `sync/` | the host app: `mgd` (start, stop, build), the bridges (files, setup, browser, mail, WhatsApp, Telegram), the immune host and the Claude Code relay |
| `guest/` | everything inside the VM: the mind, its organs, the GUI, dreams, EntityTube, the immune system |
| `desk/`, `rust/` | the Desk UI and its Rust server (`rust/`, prebuilt binary in `vm/bin/`) |
| `rustui/` | the Rust UI (server + WebAssembly client, prebuilt) |
| `gridv2/`, `amythal/`, `fasgwt/`, `loop/`, `route/` | GRID v2 (Rust), the global-workspace experiments and the loop/route tools |
| `core/` | the Machine God core: Rust core and Agent SDK bridge |
| `poolbrain/` | the pool brain that routes model calls to your free keys ([API-OMNI-BRAIN](https://github.com/gschaidergabriel/API-OMNI-BRAIN), MIT) |
| `vm/` | the VM image: EntityOS base (Debian 13 kernel, initrd, root file system), the Machine God 0.1.3 runtime and DB-Pulse, in parts checked against `vm/SHA256SUMS` |
| `image/`, `tools/`, `tests/` | image builder, tools, tests |
| `docker/`, `packaging/` | Docker files, `.deb` and setup-file builder |

Downloaded at install time, not stored here: the Claude Agent SDK from npm (pinned sha512, Anthropic's terms) and, unless you pass `--no-engines`, LibreOffice, pandoc and ImageMagick from their upstream sites (pinned sha256).

## 5 · What `./install.sh` actually does

1. Checks Linux, x86_64, `/dev/kvm` and 8 GB free disk.
2. Installs missing system packages (QEMU, e2fsprogs, zstd, ...). This is the only step that asks for your password.
3. Asks for one or more free API keys and stores them on the host, mode 600.
4. Checks every `vm/` part against `vm/SHA256SUMS`, copies the repository (without `.git` and `vm/`) to the app folder and unpacks the EntityOS base.
5. Fetches the Claude Agent SDK from npm and checks its sha512; fetches the file engines unless `--no-engines`.
6. Runs `mgd build`: root file system, `data.img`, `brain.img`, every file from `guest/MANIFEST`. On an update `brain.img`, the memory, is kept.

Then `mgd up` boots the VM, the bridges, the Desk and the Rust UI; `mgd down` stops all of it.

Tested in an isolated network namespace with no internet: install `rc=0`, `mgd up` `rc=0`, GUI healthy, Desk `200`, pool brain `200`, `mgd down` `rc=0`.

## 6 · Deeper

| Topic | Read |
|---|---|
| Building, testing, changing it | [docs/DEVELOPER.md](docs/DEVELOPER.md) |
| Brain inside the VM | [docs/BRAIN-IN-VM.md](docs/BRAIN-IN-VM.md) |
| Global workspace port, router, immune | [docs/GWT_PORT.md](docs/GWT_PORT.md), [docs/GWT_ROUTER.md](docs/GWT_ROUTER.md), [docs/GWT_IMMUNE.md](docs/GWT_IMMUNE.md) |
| Self-model (GRF) and its bench | [docs/GRF_SELF_MODEL.md](docs/GRF_SELF_MODEL.md), [docs/GRF_BENCH.json](docs/GRF_BENCH.json) |
| Endogenous activation | [docs/EEA.md](docs/EEA.md) |
| Bio layer | [docs/BIO_GWT_SPEC.md](docs/BIO_GWT_SPEC.md), [docs/BIO_GWT_STATUS.md](docs/BIO_GWT_STATUS.md) |
| Immune entity | [docs/IMMUNE_ENTITY.md](docs/IMMUNE_ENTITY.md) |
| Files bridge | [docs/FILES.md](docs/FILES.md) |
| Image studio | [docs/IMAGE-STUDIO.md](docs/IMAGE-STUDIO.md) |
| DB spec | [docs/MGD_DB_SPEC.md](docs/MGD_DB_SPEC.md) |
| Android bridge (optional) | [docs/ANDROID.md](docs/ANDROID.md) |

Functional, not phenomenal. Every organ here is wiring and numbers. Nobody is claiming anyone is home.

## License

[Apache License 2.0](LICENSE).
