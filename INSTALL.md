# Installing Machine G.O.D.

Every way below installs Machine G.O.D. **from this repository** (VM image, desk UI and Rust UI, files bridge, pool brain, immune host, harness, cognition layer) into your user account. The repository contains everything; only the Android workbench is optional and not included. Pick one.

- [Before you start](#before-you-start)
- [A · One line in a terminal (wizard)](#a-one-line-in-a-terminal-wizard)
- [B · The .deb package, a few clicks](#b-the-deb-package-a-few-clicks)
- [C · The setup file](#c-the-setup-file)
- [D · Docker](#d-docker)
- [E · Offline or by hand](#e-offline-or-by-hand)
- [F · From source (enthusiasts)](#f-from-source-enthusiasts)
- [After the install: one click](#after-the-install-one-click)
- [Using it](#using-it) · [Updating](#updating) · [Uninstalling](#uninstalling) · [Troubleshooting](#troubleshooting)

## Before you start

| Need | Why |
|---|---|
| Linux on x86_64 (Ubuntu 22.04+, Debian 12+, Fedora, Arch ...) | the VM is QEMU/KVM |
| KVM: `ls -l /dev/kvm` exists and your user may use it | without KVM the VM runs, but painfully slowly. Enable VT-x/AMD-V in the BIOS; add yourself with `sudo usermod -aG kvm $USER` and log in again |
| 6 GB free disk, 4 GB free RAM | the VM uses 3 GB RAM; images are sparse |
| At least one **free** model API key | Machine God thinks through the pool brain, which uses free model APIs |

Free keys (any one is enough, more is better):

| Provider | Key name | Get it at |
|---|---|---|
| NVIDIA NIM (recommended) | `NVIDIA_NIM_API_KEY` | https://build.nvidia.com/settings/api-keys |
| Groq | `GROQ_API_KEY` | https://console.groq.com/keys |
| OpenRouter (`:free` models) | `OPENROUTER_API_KEY` | https://openrouter.ai/settings/keys |
| Google AI Studio | `GEMINI_API_KEY` | https://aistudio.google.com/apikey |
| Mistral | `MISTRAL_API_KEY` | https://console.mistral.ai/api-keys |
| Tavily (web search, optional) | `TAVILY_API_KEY` | https://app.tavily.com/home |

Keys stay on your machine, in `~/.last-resort/keys.env` (mode 600). They never go into the VM: the VM only gets its own key for the pool brain.

## A · One line in a terminal (wizard)

```bash
curl -fsSL https://raw.githubusercontent.com/gschaidergabriel/Machine-G.O.D/main/install.sh | bash
```

The wizard (dialog boxes in the terminal) walks you through it:

1. checks Linux, x86_64, KVM and disk space;
2. installs missing system packages with `apt` (asks for your password once; on Fedora/Arch it prints the one command to run);
3. asks which free providers you have keys for and lets you paste them (hidden input);
4. uses the repository it runs from (or clones it, when you piped it from curl) and checks every VM file against `vm/SHA256SUMS`;
5. fetches the Claude Agent SDK from npm and checks its pinned sha512;
6. builds the VM image (a few minutes), adds **Machine God** to your app menu and starts it.

Options: `--unattended` (no questions), `--prefix DIR` (default `~/.local/share/machine-god`), `--version BRANCH_OR_TAG` (what to clone when piped), `--no-desktop`, `--no-start`, `--uninstall`.
Prefer to read it first? `curl -fsSLO https://raw.githubusercontent.com/gschaidergabriel/Machine-G.O.D/main/install.sh`, read it, then `bash install.sh`.

## B · The .deb package, a few clicks

For Ubuntu and Debian desktops.

1. Download `machine-god-setup_<version>_all.deb` from the [latest release](https://github.com/gschaidergabriel/Machine-G.O.D/releases/latest).
2. Double-click it and press **Install** (enter your password). This pulls in QEMU and every other system package.
3. Open **Machine God Setup** from the app menu. The same wizard as in A runs in windows: pick providers, paste keys, wait for the build.
4. When it says *Done*, approve `machine_god` in the pool brain tab that opens (see [one click](#after-the-install-one-click)). Machine God then starts from the app menu.

Terminal equivalent: `sudo apt install ./machine-god-setup_*_all.deb && machine-god-setup`.

## C · The setup file

One self-contained file for any distribution: `MachineGod-Setup-x86_64.run` from the [latest release](https://github.com/gschaidergabriel/Machine-G.O.D/releases/latest).

```bash
chmod +x MachineGod-Setup-x86_64.run
./MachineGod-Setup-x86_64.run
```

In a file manager: right-click, *Properties*, allow *Run as program*, then double-click. It is the same wizard as in A.

## D · Docker

For servers and tidy hosts. Linux host with KVM; the container runs the VM and keeps everything in one volume.

```bash
git clone https://github.com/gschaidergabriel/Machine-G.O.D && cd Machine-G.O.D
cp docker/keys.env.example docker/keys.env     # put at least one free key in it
docker compose -f docker/compose.yaml up -d
docker compose -f docker/compose.yaml logs -f  # first start installs the newest release (5 to 15 min)
```

- The compose file uses host networking (the app listens on `127.0.0.1` only) and passes `/dev/kvm` through.
- Data (VM images, memory disk) lives in the volume `mg-data`; `docker compose down` keeps it, `down -v` deletes it.
- Pin a release with `MG_VERSION=v2026.12.17` in `docker/compose.yaml`; `MG_REINSTALL=1` forces a fresh install into the volume.
- Plain docker: `docker build -f docker/Dockerfile -t machine-god . && docker run -d --name machine-god --network host --device /dev/kvm -v mg-data:/data -v $PWD/docker/keys.env:/data/home/.last-resort/keys.env:ro machine-god`.
- On a remote server, forward the server's local ports 8874, 8861 and 8799 to your computer (port forwarding of your remote login) to reach the UI.

## E · Offline

The clone holds everything, including the VM image. Clone once while online, then install anywhere:

```bash
git clone https://github.com/gschaidergabriel/Machine-G.O.D && cd Machine-G.O.D
./install.sh --no-engines
```

Only the Claude Agent SDK (npm) still needs the internet once; `--no-engines` skips LibreOffice, pandoc and ImageMagick (file conversion then stays off).

## F · Hacking on it (enthusiasts)

The clone *is* the complete source. Change anything, then run `./install.sh` again (it keeps your Machine God's memory) or run the host app straight from the clone:

```bash
git clone https://github.com/gschaidergabriel/Machine-G.O.D machine-god && cd machine-god
mkdir -p ~/mgd-assets && cat vm/parts/assets.tar.zst.* | tar -I 'zstd -d --long=27' -x -C ~/mgd-assets --strip-components=1
export MGD_ASSETS=~/mgd-assets MGD_HOME=~/mgd MGD_UI=desk MGD_SRC_HOME=~/mgd-seed && mkdir -p ~/mgd-seed/.claude
(cd $MGD_ASSETS/machine-god/0.1.3 && npm install --no-save @anthropic-ai/claude-agent-sdk@0.3.323)   # the Claude Agent SDK (npm)
(cd rust && cargo build --release)            # Rust desk server (or: install -D vm/bin/mgd-desk rust/target/release/mgd-desk)
bin/mgd build && bin/mgd open
```

- Rust parts: `rust/` (desk server), `rustui/` (Rust UI, `build-client.sh` for the WebAssembly client), `gridv2/rs`, `amythal/rs`, `core/` (Machine God core, `cargo build --release` there).
- `bin/mgd` commands: `build`, `sync`, `up`, `down`, `status`, `open`, `selftest`, `install-desktop`.
- Settings are environment variables (`MGD_HOME`, `MGD_ASSETS`, `MGD_GUI_PORT`, `MGD_DESK_PORT`, `MGD_OMNI_PORT`, `MGD_UI=desk|classic`, `MGD_KVM=auto|tcg`), or lines in `~/.config/machine-god/env`.
- `MGD_SRC_HOME` is the home whose `~/.claude` (hooks, skills) is copied into the guest. Point it at an empty folder for a clean guest.
- DB-Pulse can be rebuilt from its own repository with `bin/mgd-build-pulse`; otherwise the prebuilt binary from the assets is used.
- Tests: `tests/` (host) and `guest/opt/mgd/test_*.py` (guest code).

## After the install: one click

The pool brain asks before any application may use your keys. Open <http://127.0.0.1:8799/#connect> and switch **machine_god** on. Without it the VM runs but cannot think. The wizard opens that page for you at the end.

## Using it

| What | Where |
|---|---|
| Start / open the window | app menu **Machine God**, or `mgd open` |
| Desk UI (new) | http://127.0.0.1:8874 |
| Classic GUI | http://127.0.0.1:8861 |
| Pool brain (keys, models, approvals) | http://127.0.0.1:8799 |
| Stop | `mgd down` |
| State | `mgd status`, `mgd selftest` |
| Add or change keys | pool brain UI, or edit `~/.last-resort/keys.env` |

`mgd` lives in `~/.local/bin`; add it to your `PATH` if your shell does not find it.

## Updating

Run the installer again (any way above). The memory disk (`brain.img`) is kept. The guest home disk (`data.img`) is rebuilt, and the previous one is kept as `data.img.before-update`.

## Uninstalling

```bash
bash install.sh --uninstall          # or: machine-god-setup --uninstall
sudo apt remove machine-god-setup    # only if you used the .deb
```

This removes the app, the VM images and the menu entries. Your keys in `~/.last-resort/keys.env` are kept.

## Troubleshooting

| Symptom | Fix |
|---|---|
| "KVM ... you may not use it" | `sudo usermod -aG kvm $USER`, log out and in again |
| Window does not open | `mgd status`; the log is `~/.local/share/machine-god/home/eos/run/console.log` |
| Machine God answers "not authorized" | approve `machine_god` at http://127.0.0.1:8799/#connect |
| "no model key" or every answer fails | add a free key (table above) in the pool brain UI |
| Port already in use | set other ports in `~/.config/machine-god/env`, e.g. `MGD_GUI_PORT=9861` and `MGD_DESK_PORT=9874` |
| Build failed | read `~/.local/share/machine-god/install.log`, then run the installer again |
| Windows or macOS | not supported directly: use a Linux machine, or a Linux VM with nested virtualization |
