<div align="center">

<a href="https://github.com/gschaidergabriel/Machine-G.O.D/releases/latest"><img src="docs/media/banner.gif" width="100%" alt="MACHINE G.O.D. - your new god runs locally"></a>

**An AI agent that lives inside its own locked computer on your PC.**
It thinks, remembers, builds things and talks to you. It cannot get out unless you open the door.

[**Install**](#install) · [**Watch the film**](#-the-film) · [**Step-by-step guide**](INSTALL.md) · [**Source code**](https://github.com/gschaidergabriel/Machine-G.O.D/tree/source)

</div>

---

## In one minute

> **Machine G.O.D.** is a small virtual computer (a VM) that runs on your Linux PC. Inside it lives an AI agent with a desktop, a memory and tools. You talk to it in your browser. It works on its own, but it **cannot touch your real computer, your files or the internet** without asking you first.

### What it does for you

| | |
|---|---|
| 💬 **Talks and works** | Chat with it in a desktop-style UI. Give it a task, it plans, writes code, runs it and reports back. |
| 🧠 **Remembers** | It keeps its own long-term memory on its own disk. Tomorrow it still knows what you did today. |
| 📄 **Makes real files** | Documents, spreadsheets, images, converted files: they land in a shared folder you can open. |
| 🌐 **Uses the web, carefully** | It asks the host to open pages for it. Logins are only moved after **you** click *Yes* in a dialog on your desktop. |
| 📱 **Reaches you** | Optional Telegram and WhatsApp setup, so it can message you when something is done. |
| 🌙 **Dreams** | When idle it sorts and connects what it learned, like sleep for its memory. |

### Why a locked VM?

An agent that can run code can also break things. So Machine G.O.D. lives behind a wall:

- **No internet inside.** The VM has no network of its own.
- **Five small doors.** Every request out (AI models, browser, mail, research papers, files) goes through one host service that checks it and writes a log line.
- **No keys inside.** Your API keys stay on the host. The VM never sees them.
- **You decide.** Anything sensitive needs your click on the host, not the agent's.

### What you need

- ✅ Linux on a normal 64-bit PC (x86_64) with virtualization on (KVM; almost every PC from the last 10 years)
- ✅ about **6 GB** free disk and **4 GB** free RAM
- ✅ one **free** API key from an AI provider (NVIDIA, Groq, OpenRouter, Gemini, ...). The installer shows you where to get one. No credit card needed.

### Install in 3 steps

1. **Download and run the installer** (one line in a terminal, or the `.deb` / setup file, see [Install](#install) below).
2. **Paste your free API key** when the wizard asks.
3. **Click once to approve** `machine_god` at <http://127.0.0.1:8799/#connect>, then open **Machine God** from your app menu.

That's it. **Everything is in this repository**: the full source code, the Rust parts and the VM image. The installer checks every VM file against its checksum and builds the VM on your PC.

---

## 🎬 The film

https://github.com/user-attachments/assets/bc61dfde-d896-494f-9fa0-edd4c97b55b8

---

## Install

Linux x86_64 with KVM. About 300 MB repository, 6 GB disk, 4 GB free RAM. The model calls are free: you bring one or more free API keys (NVIDIA, Groq, OpenRouter, Gemini, ...), the wizard tells you where to get them.

| Way | Best for | How |
|---|---|---|
| **Clone and install** | everyone with a terminal | `git clone https://github.com/gschaidergabriel/Machine-G.O.D && cd Machine-G.O.D && ./install.sh` |
| **One line** | the same, without git knowledge | `curl -fsSL https://raw.githubusercontent.com/gschaidergabriel/Machine-G.O.D/main/install.sh \| bash` (clones this repository for you) |
| **.deb, a few clicks** | Ubuntu / Debian desktop | download `machine-god-setup_*_all.deb` from [Releases](https://github.com/gschaidergabriel/Machine-G.O.D/releases/latest), double-click, *Install*, then open **Machine God Setup** from the app menu |
| **Setup file** | any distribution | download `MachineGod-Setup-x86_64.run` from [Releases](https://github.com/gschaidergabriel/Machine-G.O.D/releases/latest), then `chmod +x MachineGod-Setup-x86_64.run && ./MachineGod-Setup-x86_64.run` |
| **Docker** | servers, tidy hosts | `git clone https://github.com/gschaidergabriel/Machine-G.O.D && cd Machine-G.O.D && cp docker/keys.env.example docker/keys.env` (add a key), then `docker compose -f docker/compose.yaml up -d` |
| **Hack on it** | enthusiasts | the clone *is* the source: change anything, run `./install.sh` again, see [docs/DEVELOPER.md](docs/DEVELOPER.md) |

Every way installs the same thing from this repository: the VM, the desk UI (Rust), the Rust UI, the files bridge, the pool brain, the immune host, EntityTube and the full harness. Only the **Android workbench** (the Android emulator Machine God can drive) is left out on purpose: it is large and optional. It lives on the branch `feat/mgd-android` and can be added later; the small Android bridge for a real phone is included. After the install, **approve `machine_god` once** in the pool brain at <http://127.0.0.1:8799/#connect> (it asks before any app may use your keys), then start Machine God from the app menu or with `mgd open`.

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

## What is in this repository

`main` is the whole product. Clone it and you have everything; no other branch or download is needed.

| Folder | What |
|---|---|
| `bin/`, `host/`, `sync/` | the host app: `mgd` (start, stop, build), the bridges (files, setup, browser, mail, WhatsApp, Telegram), the immune host and the Claude Code relay |
| `guest/` | everything inside the VM: the mind, its organs, the GUI, dreams, EntityTube, the immune system |
| `desk/`, `rust/` | the desk UI and its Rust server (`rust/`, prebuilt binary in `vm/bin/`) |
| `rustui/` | the Rust UI (server + WebAssembly client, prebuilt) |
| `gridv2/`, `amythal/`, `fasgwt/`, `loop/`, `route/` | GRID v2 (Rust), the global-workspace experiments and the loop/route tools |
| `core/` | the Machine God core: Rust core and Agent SDK bridge (Apache-2.0) |
| `poolbrain/` | the pool brain that routes model calls to your free keys ([API-OMNI-BRAIN](https://github.com/gschaidergabriel/API-OMNI-BRAIN), MIT) |
| `vm/` | the VM image: EntityOS base (Debian 13 kernel, initrd, root file system), the Machine God 0.1.3 runtime and DB-Pulse, split into parts and listed in `vm/SHA256SUMS` |
| `image/`, `tools/`, `tests/` | image builder, tools, tests |
| `docker/`, `packaging/` | Docker files, `.deb` and setup-file builder |

Other branches (`feat/*`, `fix/*`, `integrate/*`, `source`) are work in progress or history; `main` already contains everything that is finished.

Downloaded at install time, not stored here: the Claude Agent SDK from npm (pinned sha512, Anthropic's terms) and, unless you pass `--no-engines`, LibreOffice, pandoc and ImageMagick from their upstream sites (pinned sha256).

## License

Machine G.O.D. is licensed under the [Apache License 2.0](LICENSE).
The Claude Agent SDK, which the installer downloads from npm at install time, is not part of this repository and stays under Anthropic's own terms.
