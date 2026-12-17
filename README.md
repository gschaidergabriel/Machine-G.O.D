<div align="center">

<img src="docs/media/banner.gif" width="100%" alt="MACHINE G.O.D.">

# The Manual

### Everything it can do. Everything you have to allow first.

You are on the branch **`manual`**. The product is on [`main`](https://github.com/gschaidergabriel/Machine-G.O.D). The wiring is on [`architecture`](https://github.com/gschaidergabriel/Machine-G.O.D/tree/architecture). Every picture here is a real screen of a fresh install with no keys, unless it says *from the film*.

</div>

---

**Contents** · [0 Before you start](#0--before-you-start) · [1 Install](#1--install) · [2 The one click](#2--the-one-click) · [3 The Desk](#3--the-desk) · [4 Every view](#4--every-view) · [5 Sleep and dreams](#5--sleep-and-dreams) · [6 What is going on inside](#6--what-is-going-on-inside) · [7 The command line](#7--the-command-line) · [8 Updating, removing, fixing](#8--updating-removing-fixing) · [9 What it cannot do](#9--what-it-cannot-do)

---

## 0 · Before you start

| You need | Why |
|---|---|
| Linux on x86_64 | it is a Linux VM on a Linux host |
| KVM (`/dev/kvm` readable by you) | without it the VM runs, slowly, like a bad dream |
| 8 GB free disk | the installer checks; the images are sparse |
| 4 GB free RAM | the VM takes 3 GB |
| one free API key | NVIDIA, Groq, OpenRouter, Gemini, ... No card. The wizard says where. |

## 1 · Install

```bash
git clone https://github.com/gschaidergabriel/Machine-G.O.D && cd Machine-G.O.D && ./install.sh
```

The wizard runs in a window (zenity), a terminal box (whiptail) or plain text, whatever your machine has. It does this, in order:

1. checks Linux, x86_64, KVM and 8 GB free disk;
2. installs missing system packages (QEMU, e2fsprogs, zstd, ...), the only step that asks for your password;
3. asks for your free API keys and stores them on this machine, mode 600, never inside the VM;
4. checks every VM part against `vm/SHA256SUMS` and unpacks it;
5. fetches the Claude Agent SDK from npm and checks its sha512; fetches LibreOffice, pandoc and ImageMagick for the files bridge (skip with `--no-engines`);
6. builds the VM image on your machine (several minutes).

Other ways (`.deb`, setup file, Docker, offline): [INSTALL.md](INSTALL.md). The optional **Android workbench** lives on [branch `feat/mgd-android`](https://github.com/gschaidergabriel/Machine-G.O.D/tree/feat/mgd-android) and installs only after you click *Approve and install* on its page.

## 2 · The one click

The pool brain holds your keys. No app may use them until you say so, and that includes Machine God.

<img src="docs/media/shots/view-pool.jpg" width="100%" alt="Pool brain asking: machine_god would like to hand over: chat. Approve / Deny">

Open <http://127.0.0.1:8799/#connect> (or the **Pool brain** view in the Desk) and press **Approve** next to `machine_god`. Then:

```bash
mgd open
```

Without that click the VM boots and cannot think. Some would call that the safest configuration.

## 3 · The Desk

<img src="docs/media/shots/view-chat.jpg" width="100%" alt="Desk home">

- **The composer** at the bottom: type a task, press `Enter`. `Shift+Enter` for a new line.
- **The model chip** (`omnipool-smallh` above) picks the model route. **The mode chip** (`edits auto-approved`) shows what its headless runs may do without asking.
- **The rail** on the left holds every view. **The side panel** on the right has *Activity*, *Brain*, *Loop* and *Settings*.
- **Attach** with the paper clip, `Ctrl+V` or drag and drop.
- **Online** at the top right means the pool answers. *Thinking …* means it is working. *Offline* means the pool is down or nobody approved it.

| Keys | Does |
|---|---|
| `Ctrl+K` | command palette |
| `Ctrl+N` | new session |
| `Ctrl+J` | side panel on/off |
| `Ctrl+B` | pin the rail |
| `Alt+1` … `Alt+7` | Chat, Files, Image Studio, Omnisearchy, EntityTube, Browser, Telegram |
| `/` | jump to the composer |
| `Esc` | close, or stop the running task |
| `?` | the shortcut sheet |

<details>
<summary><b>The command palette</b> (<code>Ctrl+K</code>)</summary>

<br><img src="docs/media/shots/palette.jpg" width="100%" alt="Command palette">

Type part of what you want: a view, a language, a theme, a new session.
</details>

<details>
<summary><b>The other theme</b> (dusk)</summary>

<br><img src="docs/media/shots/theme-dusk.jpg" width="100%" alt="Dusk theme">

Sun icon at the top, or *Settings → Theme*.
</details>

## 4 · Every view

<details>
<summary><b>📄 Files</b> · it makes real documents</summary>

<br><img src="docs/media/shots/view-files.jpg" width="100%" alt="Files">

1. Ask in the chat: *"make a one-page PDF of this"*, *"turn this table into a spreadsheet"*, *"convert this to .docx"*.
2. The host makes the file with headless LibreOffice, pandoc or ImageMagick (the files bridge, port 8868).
3. It comes back as a card in the chat and lands here. Open it in the viewer, download it, ask about it.

The agent never writes to your real disk. It only receives what the bridge hands back.
</details>

<details>
<summary><b>🎨 Image Studio</b> · paint where, say what</summary>

<br><img src="docs/media/shots/view-img.jpg" width="100%" alt="Image Studio">

1. Drop an image in, open a file, or describe a new one in the side chat.
2. **Brush** (`B`), **Rect** (`R`), **Eraser** (`E`), **Hand** (`H`): mark the area to change.
3. Say what should change, or press a quick action (*Remove what I marked*, *Change background*, ...).
4. **Create**. ChatGPT does the pixels in the background, on your ChatGPT account.
5. **Compare** shows before and after; every version is kept; **Download** or export in another size.

Every *Create* is one real ChatGPT message. Your quota, your limits.
</details>

<details>
<summary><b>🔎 Omnisearchy</b> · several search engines, one box</summary>

<br><img src="docs/media/shots/view-search.jpg" width="100%" alt="Omnisearchy">

One query goes to several engines; the answers end up in one box. No tabs.
</details>

<details>
<summary><b>📺 EntityTube</b> · a video portal that learns your taste</summary>

<br><img src="docs/media/shots/view-tube.jpg" width="100%" alt="EntityTube">

Pick sources, subscribe, build playlists. It keeps a history and a taste profile and suggests from it. Empty here because the test machine had no internet.
</details>

<details>
<summary><b>🌐 Browser</b> · its own Chrome, not yours</summary>

<br>

The Browser button opens Machine God's own Chrome in its own window. Your logins are not in it. If you want some of them there, *Settings → Browser & cookies → Set up the browser*: tick the sites, then click **Yes** in the native dialog on your desktop. No click, nothing copied. Cookie values are never read, only copied encrypted.
</details>

<details>
<summary><b>✈️ Telegram</b> · four steps</summary>

<br><img src="docs/media/shots/view-telegram.jpg" width="100%" alt="Telegram setup">

1. **Create a new bot** with @BotFather: send `/newbot`, pick a name ending in `bot`. It must be a new bot.
2. **Paste the token**, press *Check and save*. It goes straight into the vault and is never shown again.
3. **Pair the chat**: send the line shown there to your bot in a private chat. Only that chat is answered.
4. **Bridge running**: from now on it answers in Telegram.

Stuck? The help chat on the right sees the state of each step.
</details>

<details>
<summary><b>🟢 WhatsApp</b> · one QR code</summary>

<br><img src="docs/media/shots/view-whatsapp.jpg" width="100%" alt="WhatsApp setup">

1. **Link WhatsApp** opens Machine God's own Chrome with WhatsApp Web and shows the QR code here.
2. On your phone: *WhatsApp → Settings → Linked devices → Link a device*, scan.
3. **Linked**.
4. **Test line** writes one line into your own chat and proves delivery.

Now there is no app on your phone where it cannot find you.
</details>

<details>
<summary><b>📱 Android workbench</b> · optional, from the film</summary>

<br><img src="docs/media/shots/view-android.jpg" width="100%" alt="Android workbench">
<img src="docs/media/cards/android-bridge.jpg" width="100%" alt="Phone, emulator, app: one bridge">

A virtual Android phone plus a chat that builds apps for it. Nothing is installed until you click **Approve and install**; then it fetches the JDK, the SDK and Gradle into `~/Android/`, outside the VM. The emulator runs on the host (it needs KVM). The agent inside the VM gets a reduced port: it cannot approve, cannot answer prompts, cannot force the phone on. Details: [docs/ANDROID.md](docs/ANDROID.md).
</details>

<details>
<summary><b>🧠 Pool brain</b> · keys, models, approvals</summary>

<br><img src="docs/media/shots/view-pool.jpg" width="100%" alt="Pool brain">

- **Add a key**: paste a free key, it is tested and stored on the host.
- **Approve / Deny**: every app that wants your keys asks here first.
- **Models**: for every task it ranks the free models by success and speed and picks the best. When a provider hits its limit, it moves to the next.
- The assistant tab answers questions about your keys and models (*"Which of my keys are broken?"*).
</details>

<details>
<summary><b>👁️ Devices and the Retina</b> · it sees text, never pictures</summary>

<br><img src="docs/media/shots/view-dev.jpg" width="100%" alt="Devices">

Cameras, screens and microphones show up here. **New devices start blocked.** You approve each one. Frames are turned into text in RAM and then dropped; no picture is stored. Hearing runs only after you consent, and no audio touches the disk. *Add a device* lets your own feeder (a script on your phone, say) send text lines in.

<img src="docs/media/cards/R_0.3.jpg" width="49%" alt="From the film: seeing, text not pictures"> <img src="docs/media/cards/R_0.85.jpg" width="49%" alt="From the film: hearing, who said what">
</details>

<details>
<summary><b>🫀 Brain</b> · its organs, as numbers</summary>

<br><img src="docs/media/shots/view-brain.jpg" width="100%" alt="Brain panel">

Self-model, valence (mood), narrative, time sense, meta grid, mirror (how far it thinks it is from you), world model, explore boost. On this fresh test VM the mood organ had not answered yet (*not reachable*). These are functional states. Numbers. Nobody claims there is anyone in there. It does not claim it either. Usually.
</details>

<details>
<summary><b>🔁 Loop</b> · it reflects, on a timer</summary>

<br><img src="docs/media/shots/view-loop.jpg" width="100%" alt="Loop">

Three tabs: **Reflections**, **Dreams**, **Log**. A daemon reflects once every three minutes; every turn, its own state is broadcast back into its prompt. The header line is its workspace in numbers: frames, focus, mood, prediction error, model calls, and what it is stalled on. Here: *consolidation, 34 min*. It was waiting. It is good at that.
</details>

<details>
<summary><b>⚙️ Settings</b></summary>

<br><img src="docs/media/shots/view-set.jpg" width="100%" alt="Settings">

| Setting | Does |
|---|---|
| Theme | dark or dusk |
| Language | English or Deutsch |
| Banner | show or hide the big banner |
| Browser & cookies | move logins to its browser, behind your *Yes* |
| Local sessions | *Delete all* wipes the chat history in this browser |
| Sleep | when it sleeps and wakes |
| Day-dreams | short dreams during the day, on or off |
</details>

## 5 · Sleep and dreams

<img src="docs/media/shots/dreams-ask.jpg" width="100%" alt="When do you go to sleep?">

On first start it asks when **you** go to sleep. When you sleep, it sleeps too, and dreams: long night-dreams while asleep, short day-dreams during the day. Dreaming means sorting and linking what it learned that day. Change the times any time in *Settings*. Press *Later* and it will ask again. It is patient.

## 6 · What is going on inside

*From the film.* The short version of what the [`architecture`](https://github.com/gschaidergabriel/Machine-G.O.D/tree/architecture) branch explains in long.

<details>
<summary><b>The pool</b> · any model, any key</summary>

<br><img src="docs/media/cards/OP.jpg" width="100%" alt="Any model. Any key. One pool.">

Ranked per task by success, then latency. Best free model wins. Limit hit? Next provider.
</details>

<details>
<summary><b>The memory</b> · one database remembers everything</summary>

<br><img src="docs/media/cards/M.jpg" width="100%" alt="One database remembers everything">

SQLite with full-text search. The numbers in the picture are from the machine it grew up on; yours starts empty. It is not a soul. It is SQLite. Honestly, that is scarier.
</details>

<details>
<summary><b>The pulse</b> · data, never orders</summary>

<br><img src="docs/media/cards/PU.jpg" width="100%" alt="Data, never orders. And a heartbeat.">

A 1 Hz database pulse gives it a sense of time: a few seconds away is a blink, a day away is dormant. The pulse carries data, never commands.
</details>

<details>
<summary><b>The loop</b> · a self-model that reads itself</summary>

<br><img src="docs/media/cards/SM.jpg" width="100%" alt="A loop that reads itself">

Interest, mood, agenda, world and opinion compete in a global workspace; the winner is broadcast and comes back into the next turn.
</details>

<details>
<summary><b>The size</b> · it is just the harness</summary>

<br><img src="docs/media/cards/HA.jpg" width="100%" alt="Machine God is just the harness">

Python core, Desk UI and a small Rust server. The rest is the VM it lives in.
</details>

<details>
<summary><b>How it was built</b> · builders never grade themselves</summary>

<br><img src="docs/media/cards/CD.jpg" width="100%" alt="Builders never grade themselves">

Planner, read-only researchers, builders in isolated clones, and an acceptance team that built nothing and runs the tests. A pass is bound to one commit.
</details>

<details>
<summary><b>The safety test</b></summary>

<br><img src="docs/media/cards/GL.jpg" width="49%" alt="Emergency evil system: test complete"> <img src="docs/media/cards/BS.jpg" width="49%" alt="brain.exe has been terminated">
<img src="docs/media/cards/SK.jpg" width="100%" alt="sorry :) (it was a joke) (no launch codes)">
</details>

## 7 · The command line

| Command | Does |
|---|---|
| `mgd open` | start everything that is not running and open the window |
| `mgd up` / `mgd down` | start / stop the VM, the bridges, the Desk, the Rust UI |
| `mgd status` | what runs |
| `mgd selftest` | a quick self-check |
| `mgd build` | rebuild the VM image from your copy (after you changed something) |

| Address | What |
|---|---|
| <http://127.0.0.1:8874> | the Desk |
| <http://127.0.0.1:8861> | the classic GUI |
| <http://127.0.0.1:8876> | the Rust UI |
| <http://127.0.0.1:8799> | the pool brain |

All of them listen on `127.0.0.1` only. Other ports: `~/.config/machine-god/env` (`MGD_GUI_PORT`, `MGD_DESK_PORT`, ...).

## 8 · Updating, removing, fixing

**Update:** `git pull && ./install.sh`. The memory disk (`brain.img`) is kept. The home disk (`data.img`) is rebuilt; the old one stays as `data.img.before-update`.

**Remove:** `bash install.sh --uninstall`. Your keys in `~/.last-resort/keys.env` stay. It does not take it personally.

| Symptom | Fix |
|---|---|
| "KVM ... you may not use it" | `sudo usermod -aG kvm $USER`, log out and in |
| window does not open | `mgd status`; log: `~/.local/share/machine-god/home/eos/run/console.log` |
| "not authorized" | approve `machine_god` at <http://127.0.0.1:8799/#connect> |
| every answer fails | add a free key in the pool brain |
| port in use | set other ports in `~/.config/machine-god/env` |
| build failed | `~/.local/share/machine-god/install.log`, then run the installer again |

## 9 · What it cannot do

- **Reach the internet.** The VM has no network. Seven audited doors on the host, nothing else.
- **See your keys.** They stay on the host.
- **Copy your logins.** Not without your click in a native dialog.
- **Store pictures or sound from your devices.** Text only, RAM only, approved devices only.
- **Launch anything.** It checked.

<div align="center">

---

*Machine G.O.D. · [Apache License 2.0](LICENSE) · Functional, not phenomenal.*

</div>
