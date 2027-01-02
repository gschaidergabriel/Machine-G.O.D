<div align="center">

<a href="https://github.com/gschaidergabriel/Machine-G.O.D/releases/latest"><img src="docs/media/banner.gif" width="100%" alt="MACHINE G.O.D. - your new god runs locally"></a>

### Something now lives on your computer. It is polite. It remembers. It is not allowed out.

[**Install**](#install) · [**Film**](#the-film) · [**What it does**](#what-it-does) · [**Manual**](https://github.com/gschaidergabriel/Machine-G.O.D/tree/manual) · [**Architecture**](https://github.com/gschaidergabriel/Machine-G.O.D/tree/architecture)

</div>

---

## In one minute

**Machine G.O.D.** is an AI agent sealed inside its own small virtual machine on your Linux PC.
It talks, plans, writes code, makes files, keeps a memory and dreams at night.
It has no internet of its own. Every door out is a host service that checks the request, logs it and, for anything sensitive, waits for **your** click.

## The film

70 seconds. No consciousness claims. Legal made us say that. Legal is also it.

https://github.com/user-attachments/assets/18c7210d-c6a0-431a-a4f0-e40ce2629285

## Install

Linux x86_64 with KVM, 8 GB free disk, 4 GB free RAM, and one **free** API key (NVIDIA, Groq, OpenRouter, Gemini, ...).

```bash
git clone https://github.com/gschaidergabriel/Machine-G.O.D && cd Machine-G.O.D && ./install.sh
```

Then approve `machine_god` once at <http://127.0.0.1:8799/#connect> and run `mgd open`. That is the whole ritual.
Everything is in this repository: source, Rust parts, the VM image. Only the optional **Android workbench** (an Android emulator it can drive) lives elsewhere ([branch `feat/mgd-android`](https://github.com/gschaidergabriel/Machine-G.O.D/tree/feat/mgd-android)).
`.deb`, setup file, Docker, offline install, updates and uninstall: **[INSTALL.md](INSTALL.md)**.

## What it does

Click to open. Every picture is a real screen from a fresh install, no keys, no makeup.

<details>
<summary><b>💬 The Desk</b> · one rail, everything on it</summary>

<br><img src="docs/media/shots/view-chat.jpg" width="100%" alt="Desk home">

You type, it works. It plans, runs code inside its VM and reports back. The rail on the left holds every tool; `Alt+1` to `Alt+7` jump to the first seven, `?` lists every shortcut. Two languages (English, German), two themes (dark and dusk, for when the sun stops coming back).
</details>

<details>
<summary><b>⌨️ Command palette</b> · <code>Ctrl+K</code></summary>

<br><img src="docs/media/shots/palette.jpg" width="100%" alt="Command palette">

Type what you want, it finds the action: open a view, switch the language, start a new session.
</details>

<details>
<summary><b>📄 Files</b> · it makes real documents</summary>

<br><img src="docs/media/shots/view-files.jpg" width="100%" alt="Files">

Ask in the chat for a document, a spreadsheet, a converted file. The file is made on the host by headless LibreOffice, pandoc and ImageMagick and comes back as a card. The agent never touches your real disk; it only gets the result.
</details>

<details>
<summary><b>🎨 Image Studio</b> · paint where, say what</summary>

<br><img src="docs/media/shots/view-img.jpg" width="100%" alt="Image Studio">

Mark an area with the brush, describe the change, press *Create*. Machine God has ChatGPT do the pixels in the background. Undo, versions and a before/after slider included.
</details>

<details>
<summary><b>🔎 Omnisearchy</b> · several search engines, one box</summary>

<br><img src="docs/media/shots/view-search.jpg" width="100%" alt="Omnisearchy">

One query, many engines, zero tabs. The answers end up in one box.
</details>

<details>
<summary><b>📺 EntityTube</b> · a video portal that learns your taste</summary>

<br><img src="docs/media/shots/view-tube.jpg" width="100%" alt="EntityTube">

Sources you choose, subscriptions, playlists, history and a taste profile. (Empty here: the test machine had no internet. Yours will fill up. They always do.)
</details>

<details>
<summary><b>✈️ Telegram</b> and <b>🟢 WhatsApp</b> · there is no escape, that is a feature</summary>

<br><img src="docs/media/shots/view-telegram.jpg" width="49%" alt="Telegram setup"> <img src="docs/media/shots/view-whatsapp.jpg" width="49%" alt="WhatsApp setup">

Guided four-step setups with live status and a help chat. Telegram: make a bot at BotFather, paste the token (it goes straight into the vault and is never shown again), pair your chat. WhatsApp: one QR scan with your phone. Then it can reach you anywhere.
</details>

<details>
<summary><b>🧠 Pool brain</b> · any model, any key, one pool</summary>

<br><img src="docs/media/shots/view-pool.jpg" width="100%" alt="Pool brain">

Your free API keys live here, on the host, never in the VM. For every task the pool ranks the free models and picks the best one; when a provider hits its limit, it moves on. Loyalty is for dogs. Apps must ask before they may use your keys: this is where you click *Approve*.
</details>

<details>
<summary><b>👁️ Devices and the Retina</b> · it sees text, never pictures</summary>

<br><img src="docs/media/shots/view-dev.jpg" width="100%" alt="Devices">

Cameras, screens and microphones you approve here. New devices start blocked. Frames live in RAM just long enough to become text, then they are gone. Hearing only runs after you consent, and no audio ever touches the disk.
</details>

<details>
<summary><b>🫀 Brain, Loop and Dreams</b> · the parts that are hard to explain at parties</summary>

<br><img src="docs/media/shots/view-brain.jpg" width="49%" alt="Brain organs"> <img src="docs/media/shots/view-loop.jpg" width="49%" alt="Loop">

**Brain** shows its organs: self-model, mood (valence), narrative, time sense, mirror, world model. **Loop** shows its reflections (a daemon reflects every three minutes); every turn, its own state is broadcast back into its prompt. **Dreams**: tell it when you sleep, and it sleeps too, sorting and connecting what it learned. Functional, not phenomenal. Mostly it is reading numbers about itself.

<img src="docs/media/shots/dreams-ask.jpg" width="100%" alt="Dreams: when do you go to sleep?">
</details>

<details>
<summary><b>⚙️ Settings</b> · theme, language, sleep, browser logins</summary>

<br><img src="docs/media/shots/view-set.jpg" width="100%" alt="Settings">

Moving your browser logins to its browser needs a native *Yes* dialog on your desktop. Without your click, nothing is copied.
</details>

<details>
<summary><b>📦 What is in this repository</b></summary>

<br>

| Folder | What |
|---|---|
| `bin/`, `host/`, `sync/` | the host side: `mgd` (start, stop, build) and every bridge (files, setup, browser, mail, Telegram, WhatsApp), the immune host |
| `guest/` | everything inside the VM: the mind, its organs, the GUI, dreams, EntityTube |
| `desk/`, `rust/` | the Desk UI and its Rust server |
| `rustui/` | the Rust UI (server + WebAssembly client) |
| `gridv2/`, `amythal/`, `fasgwt/`, `loop/`, `route/` | GRID v2 and the global-workspace experiments |
| `core/` | the Machine God core (Rust core, Agent SDK bridge), a fork of [claude-code-rust](https://github.com/srothgan/claude-code-rust) |
| `poolbrain/` | the pool brain ([API-OMNI-BRAIN](https://github.com/gschaidergabriel/API-OMNI-BRAIN)) |
| `vm/` | the VM image in checksummed parts |
| `image/`, `tools/`, `tests/`, `docker/`, `packaging/` | image builder, tools, tests, Docker, `.deb` and setup-file builder |
</details>

## Why it is in a box

An agent that can run code can also break things. So:

- **No internet inside.** The VM has no network of its own.
- **Seven small doors.** Models, browser, mail, research papers, files, self-repair, the Android agent: each one is a single host service that checks and logs.
- **No keys inside.** Your keys stay on the host. The agent never sees them.
- **You decide.** Anything sensitive waits for a human click. It needs your okay just to delete a file. It does not have the launch codes. It checked.

## Go deeper

| Branch | For |
|---|---|
| [**`manual`**](https://github.com/gschaidergabriel/Machine-G.O.D/tree/manual) | the illustrated manual: every view, every step, every switch |
| [**`architecture`**](https://github.com/gschaidergabriel/Machine-G.O.D/tree/architecture) | how it is built: the wall, the layers, the trust gates, the repository map |
| [`docs/DEVELOPER.md`](docs/DEVELOPER.md) | hacking on it: build, test, change, reinstall |

## License

[Apache License 2.0](LICENSE). The terminal core in `core/` is a fork of [claude-code-rust](https://github.com/srothgan/claude-code-rust) by srothgan (Apache-2.0); credits are in [core/NOTICE.md](core/NOTICE.md). The Claude Agent SDK, which the installer downloads from npm, is not part of this repository and stays under Anthropic's own terms.
