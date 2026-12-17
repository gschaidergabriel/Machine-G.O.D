https://github.com/user-attachments/assets/bc61dfde-d896-494f-9fa0-edd4c97b55b8

<div align="center">

<a href="https://github.com/gschaidergabriel/Machine-G.O.D/releases/latest"><img src="docs/media/banner.webp" width="100%" alt="Machine G.O.D. trailer"></a>

# MACHINE G.O.D.

**A sealed VM with a mind inside, and a short list of doors to the outside.**

EntityOS guest on QEMU/KVM, the Machine God harness, a global-workspace cognition layer and persistent memory.
All model calls go through one host port. No keys, no DNS and no internet inside.

[**▶ Watch the film**](https://github.com/gschaidergabriel/Machine-G.O.D/releases/latest) ·
[**Install**](#install) ·
[**Step-by-step guide**](INSTALL.md) ·
[**Source code (`source` branch)**](https://github.com/gschaidergabriel/Machine-G.O.D/tree/source)

</div>

## Install

Linux x86_64 with KVM. About 600 MB download, 6 GB disk, 4 GB free RAM. The model calls are free: you bring one or more free API keys (NVIDIA, Groq, OpenRouter, Gemini, ...), the wizard tells you where to get them.

| Way | Best for | How |
|---|---|---|
| **One line** | everyone with a terminal | `curl -fsSL https://raw.githubusercontent.com/gschaidergabriel/Machine-G.O.D/main/install.sh \| bash` |
| **.deb, a few clicks** | Ubuntu / Debian desktop | download `machine-god-setup_*_all.deb` from [Releases](https://github.com/gschaidergabriel/Machine-G.O.D/releases/latest), double-click, *Install*, then open **Machine God Setup** from the app menu |
| **Setup file** | any distribution | download `MachineGod-Setup-x86_64.run` from [Releases](https://github.com/gschaidergabriel/Machine-G.O.D/releases/latest), then `chmod +x MachineGod-Setup-x86_64.run && ./MachineGod-Setup-x86_64.run` |
| **Docker** | servers, tidy hosts | `git clone https://github.com/gschaidergabriel/Machine-G.O.D && cd Machine-G.O.D && cp docker/keys.env.example docker/keys.env` (add a key), then `docker compose -f docker/compose.yaml up -d` |
| **From source** | enthusiasts | `git clone -b source https://github.com/gschaidergabriel/Machine-G.O.D`, see [INSTALL.md](INSTALL.md#f-from-source-enthusiasts) |

Every way installs the newest release: the desk UI, the files bridge, the pool brain and the full harness. After the install, **approve `machine_god` once** in the pool brain at <http://127.0.0.1:8799/#connect> (it asks before any app may use your keys), then start Machine God from the app menu or with `mgd open`.

The details, every option, updates, uninstall and troubleshooting are in **[INSTALL.md](INSTALL.md)**.

## 1 · The system

![System: host, QEMU wall, VM](docs/img/arch-1-system.svg)

The VM runs with QEMU user-net `restrict=on`. The only way out is five forwarded ports to services on the host, each of which audits what passes: the omnipool (8799), the browser bridge (8865), mail (8866), the arXiv gate (8867) and the files bridge (8868). You open the GUI at `http://127.0.0.1:8861`, the desk UI at `http://127.0.0.1:8874`.

## 2 · Inside the VM

![Four layers inside the VM](docs/img/arch-2-inside-the-vm.svg)

Interface on top, the harness that talks to the model, a cognition layer (global workspace, router, immune and bio layers, self-model) and persistent memory below. The GUI is the only door for you.

## 3 · Who may do what

![Trust boundaries and the human gate](docs/img/arch-3-trust-and-gates.svg)

The VM can only ask. The host bridge decides, runs one job at a time and writes an audit line. Moving your browser logins needs a human Yes in a native desktop dialog on the host; without it nothing is copied. Cookie values are never read, only copied encrypted by SQL.

## 4 · The repository

![Repository layout and branches](docs/img/arch-4-repository.svg)

| Branch | What |
|---|---|
| `main` | this page, the installer, the `.deb` builder and Docker files |
| `source` | the complete source code of the release (host app, guest, desk UI, pool brain, image builder, tests) |
| `feat/*`, `fix/*`, `integrate/*` | work in progress, not part of a release |

## What gets downloaded

- `machine-god-app-*.tar.gz`: the code of the `source` branch at the release tag.
- `machine-god-assets-*.tar.zst`: the EntityOS guest base image (Debian 13, kernel, initrd), the Machine God harness 0.1.3 (Apache-2.0) and the DB-Pulse binary.
- The Claude Agent SDK is **not** redistributed here: the installer fetches `@anthropic-ai/claude-agent-sdk` from the npm registry and checks its pinned sha512.
- Every release file is listed with its sha256 in `SHA256SUMS`; the installer refuses anything that does not match.

## License

Machine G.O.D. is licensed under the [Apache License 2.0](LICENSE).
The Claude Agent SDK, which the installer downloads from npm at install time, is not part of this repository and stays under Anthropic's own terms.
