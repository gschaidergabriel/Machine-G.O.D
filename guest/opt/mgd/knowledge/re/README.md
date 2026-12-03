# Awesome REA: Reverse Engineer Anything with AI [![Awesome](https://awesome.re/badge.svg)](https://awesome.re)

**English** · [简体中文](README.zh-CN.md)

<p align="center">
  <img src="assets/readme/hero.svg" width="100%" alt="Awesome REA: what AI agents reverse-engineered and rebuilt, and which ones really used REA. Example rows: DX-Ball tagged REA, Universal Modder tagged AI-RE, PhotoCraft tagged Rebuild, Apple TV remote on Linux tagged Claim?">
</p>

<p align="center">
  <a href="https://github.com/AIshihzong/awesome-reverse-engineer-anything/releases"><img src="https://img.shields.io/github/v/release/AIshihzong/awesome-reverse-engineer-anything?label=weekly%20digest&color=3fb950" alt="Latest weekly digest"></a>
  <a href="https://github.com/AIshihzong/awesome-reverse-engineer-anything"><img src="https://img.shields.io/github/stars/AIshihzong/awesome-reverse-engineer-anything?style=flat&color=f0b429" alt="GitHub stars"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-CC0--1.0-lightgrey" alt="License: CC0-1.0"></a>
</p>

**What AI agents reverse-engineered and rebuilt, and which ones really used REA.**

> Unofficial. Not affiliated with morluto/rea.

**The short answer:** of the six [most-shared cases](#most-shared), only one, DX-Ball, says in its own repo that it used REA. Two more say so only in the author's post, and the other three used other tools or are unverified. [See every check](docs/is-it-rea.md).

**[What is REA? FAQ](docs/what-is-rea.md)** · **[Find a project by the app it replaces](docs/by-app.md)** · **[Did it really use REA?](docs/is-it-rea.md)** · **[Does REA help? The evidence](#does-rea-help-the-evidence)** · **[New this week](docs/new-this-week.md)** · **[Submit a case](https://github.com/AIshihzong/awesome-reverse-engineer-anything/issues/new?template=case.yml)**

> ⭐ **[Star this repo](https://github.com/AIshihzong/awesome-reverse-engineer-anything)** to save it and keep it in your GitHub feed (no need to fork unless you are sending a pull request), or **Watch → Custom → Releases** to get one [weekly digest](https://github.com/AIshihzong/awesome-reverse-engineer-anything/releases) a week of what AI agents took apart.

"REA" started as [morluto/rea](https://github.com/morluto/rea) (Reverse Engineer Anything, 417k+ stars as of 2026-11-01), an open-source MCP server and CLI (npm `rea-agents`) that lets coding agents inspect native binaries, Electron apps, .NET assemblies, APKs, firmware and websites without their source code, explain how a feature works with evidence, and rebuild it. REA itself does not decompile; it orchestrates Hopper, Ghidra, IDA and JADX for the agent.

"REA" now also names the whole wave of AI agents reverse-engineering and rebuilding closed software, whether they use REA, or Claude Code and Codex with Ghidra or IDA MCP. This list covers that wave and says what each case actually used.

**Tags**

- `REA`: the project README, the author's post or the official showcase says morluto/rea was used.
- `AI-RE`: AI reverse engineering with other tools, or with no tool named.
- `Rebuild`: clean-room rewrite with no reverse-engineering evidence.
- `Claim?`: not yet verified.

How each tag is checked: [How this list stays accurate](#how-this-list-stays-accurate).

> Figures and links in this list were checked on 2026-10-21, with REA's star count refreshed on 2026-11-01, and the entries added since refreshed on 2026-12-03. REA and the projects around it move weekly, so read the date next to a number before relying on it.

> ⚠️ Reverse engineering is governed by local law, software licenses and terms of service. This list covers only public information, for learning, research, interoperability and preservation. Make sure you are allowed to analyse the target. See [Legal and controversy](#legal-and-controversy).

## Use it today

Open-source projects you can run now, listed by the app they replace or work with. The [full index](docs/by-app.md) has 38 rows with license and status for each.

| Instead of, or works with | Project                                                                   | Tag                    | Note                                                              |
| ------------------------- | ------------------------------------------------------------------------- | ---------------------- | ----------------------------------------------------------------- |
| OBS Studio                | [rec-rs](https://github.com/michaelshimeles/rec-rs)                       | `REA`                  | Rust screen recorder for macOS; build from source                 |
| Logitech G HUB            | [OpenGHub](https://github.com/Slyvan25/OpenGHub)                          | `Manual RE`            | Native Linux replacement over HID++ 2.0                           |
| Plex on LG TVs            | [plx-native](https://github.com/GLinnik21/plx-native)                     | `AI-RE`                | Faster startup and selection screens than the stock app           |
| PowerToys Color Picker    | [hexgrab](https://github.com/iammukeshm/hexgrab)                          | `REA`                  | .NET 10 colour picker                                             |
| Axure RP `.rp` files      | [zee-rp](https://github.com/LilZeeCN/zee-rp)                              | `REA` (author's reply) | CLI and MCP to read and write prototypes; validated on macOS only |
| Paper (design canvas)     | [paper-rs](https://github.com/michaelshimeles/paper-rs)                   | `REA`                  | Infinite-canvas design tool in Rust                               |
| Blender                   | [blender-agent-sdk](https://github.com/yazzang-homelab/blender-agent-sdk) | `REA`                  | Python SDK for Blender; needs Blender                             |
| Touhou Project games      | [th08](https://github.com/N0zoM1z0/th08) and others                       | `AI-RE`                | Needs your original game data                                     |

## Most shared

| Case                                                                                            | What they did                                                                                                    | Reach                             | Tag                   |
| ----------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------- | --------------------------------- | --------------------- |
| [Universal Modder](https://github.com/rehan-remade/universal-modder) by @rehan_shei             | Minecraft content inside GTA V and other games you own                                                           | 14k likes                         | `AI-RE`               |
| [Steam game to Unity in 30 min](https://x.com/AIWarper/status/2109060856466264566) by @AIWarper | Decompiled a game he owns to C#, using Opus 5.5                                                                  | 467k views                        | `REA` (author's post) |
| [Claude Slides editor](https://x.com/dotey/status/2109151666020794711) by @dotey                | Deobfuscated the web front end, then rewrote it as [baocut](https://github.com/JimLiu/baocut) (source-available) | 686 likes, 81k views (2026-10-12) | `REA` (author's post) |
| [Native Plex client for LG TVs](https://github.com/GLinnik21/plx-native) by GLinnik21           | Startup and selection screen faster on an LG TV                                                                  | 7.3k likes (repost)               | `AI-RE`               |
| [Apple TV remote on Linux](https://github.com/a-funk/open-appleremote) by @alexzfunk            | Bluetooth protocol of the first-gen remote, open source                                                          | 5.4k likes                        | `Claim?`              |
| [DX-Ball](https://github.com/N0zoM1z0/dx-ball) by N0zoM1z0                                      | Byte-exact reconstruction of one sound-pan function, checked against 3,205 original x86 cases                    | official showcase                 | `REA`                 |

Snapshot dates: likes from [songshikang0111/awesome-REA-cases](https://github.com/songshikang0111/awesome-REA-cases) on 2026-10-12; views as noted.

## Does REA help? The evidence

The controlled tests of REA we know of, both by third parties:

- [rea-lab](https://github.com/pablodiazjorge/rea-lab): five preregistered studies, 482 runs with Claude Code. None found a significant gain in solve rate with REA, and REA runs took about twice the time and cost. Details under [Guides and research](#guides-and-research).
- [leanrea](https://github.com/aicodeking/leanrea): 36 runs against REA 6.5.0. A plain-CLI skill came close to REA's accuracy (74/75 against 75/75) with 38 % less wall time and 35 % less cost. Three reps per cell, one model, one machine.

Ran your own comparison? [Submit it](https://github.com/AIshihzong/awesome-reverse-engineer-anything/issues/new?template=case.yml).

## Contents

- [Official resources](#official-resources)
- [Official showcases](#official-showcases)
- [Community cases built with REA](#community-cases-built-with-rea)
- [The wider wave: without confirmed REA](#the-wider-wave-without-confirmed-rea)
- [Static recompilation: games rebuilt as native code](#static-recompilation-games-rebuilt-as-native-code)
- [Behaviour-checked rewrites](#behaviour-checked-rewrites)
- [Plugins and integrations](#plugins-and-integrations)
- [Guides and research](#guides-and-research)
- [Related MCP reverse-engineering tools](#related-mcp-reverse-engineering-tools)
- [Other lists](#other-lists)
- [Discussion and press](#discussion-and-press)
- [Legal and controversy](#legal-and-controversy)

The pages in this list: [What is REA? FAQ](docs/what-is-rea.md), [Find projects by the app they replace](docs/by-app.md), [Did it really use REA?](docs/is-it-rea.md) for a claim check on each case, [New this week](docs/new-this-week.md), [Posts from X](docs/x-posts.md) for the intro posts, the roundups, the official accounts, the controversy and the case-by-case accounts from users, [Press and posts about REA](docs/press-and-posts.md), and the [case submission form](.github/ISSUE_TEMPLATE/case.yml). The [Contributing](#contributing) section has the rules for a new entry.

## Official resources

- [morluto/rea](https://github.com/morluto/rea) - The REA repository, MIT licensed. `npx rea-agents setup` registers it with your agent.
- [rea.tools](https://rea.tools/) - The website, with [illustrated guides](https://rea.tools/guides/), [case studies](https://rea.tools/showcase/) and a blog.
- [rea-agents on npm](https://www.npmjs.com/package/rea-agents) - The published CLI and MCP server.
- [The REA skill on skills.sh](https://skills.sh/morluto/rea/reverse-engineer-anything) - An agent skill with the investigation workflow instructions only.
- [The Chinese README](https://github.com/morluto/rea/blob/main/docs/readme/README_zh.md) - The official Simplified Chinese documentation.
- [How the MCP tool catalog is generated](https://github.com/morluto/rea/blob/main/docs/reference/mcp-contracts.md#generated-catalog) - How the full list of tools, providers and CLI commands is produced. The generated output is not committed.
- [morluto/awesome-reverse-engineering](https://github.com/morluto/awesome-reverse-engineering) - A general reverse-engineering tools and learning list, maintained by REA's own author. CC0-1.0.
- [The Discord community](https://discord.gg/GkcryMnJDM) - Official Q&A and Show and Tell.

## Official showcases

These are on [rea.tools](https://rea.tools/showcase/) and are tagged `REA`, except where noted.

- [DX-Ball: sound-pan function](https://rea.tools/showcase/dx-ball/) - `REA` One helper that maps sound position to left/right channels, rebuilt as C. It matches 3,205 original x86 test cases, and 63 bytes match after recompilation. This is one function, not the whole game.
- [Notion: Electron clipboard bridge](https://rea.tools/showcase/notion/) - `REA` Traces a copy from the page API through preload and IPC to the main process.
- [TH04: DOS bullet-ring maths](https://rea.tools/showcase/th04/) - `REA` 16-bit angle helpers from *Touhou 4* on PC-98. REA made a fresh inspection for the page; the reconstruction comes from the TH04 project.
- [Aegis: login-code generation](https://rea.tools/showcase/aegis/) - `REA` Traces TOTP code generation in the Aegis 3.4.3 Android app.
- [CTF: flag checker](https://rea.tools/showcase/ctf/) - `REA` A DownUnderCTF 2023 reverse-engineering challenge.
- [Blog: the industrial revolution in reverse engineering](https://rea.tools/blog/touhou-reconstruction) - Written by N0zoM1z0, who also co-builds REA. Most of the work was done by agents with IDA / Ghidra; REA supplied only part of the evidence. Tagged `AI-RE`.
- [Blog: does reverse engineering need a bigger model?](https://rea.tools/blog/reverse-engineering-models) - Discusses model capability using Touhou examples and proposes a comparison, but reports no measured results. Tagged `AI-RE`.

## Community cases built with REA

Tags show the evidence source. Repo stars change daily, so they are not listed here.

### Games and reconstructions

- [N0zoM1z0/dx-ball](https://github.com/N0zoM1z0/dx-ball) - `REA` Reconstruction of English DX-Ball 1.07 in C/C++, which the README says used REA. Alpha, MIT. The author is also a contributor to REA, so this is a first-party case.
- [N0zoM1z0/th04](https://github.com/N0zoM1z0/th04) - `REA (showcase)` Source reconstruction of *Touhou 4* (PC-98), built on ReC98 and checked against Turbo C++ 4.0J. The README does not mention REA; see the showcase above. MIT.
- [N0zoM1z0's Touhou series](https://github.com/N0zoM1z0?tab=repositories): [th08](https://github.com/N0zoM1z0/th08), [th105](https://github.com/N0zoM1z0/th105), [th095](https://github.com/N0zoM1z0/th095), [th09](https://github.com/N0zoM1z0/th09), [th10](https://github.com/N0zoM1z0/th10), [th08-web](https://github.com/N0zoM1z0/th08-web), and [touhou-reconstruction-factory](https://github.com/N0zoM1z0/touhou-reconstruction-factory) - `AI-RE` Agent-driven reconstructions using Codex or GPT-web with IDA MCP or Ghidra. None of these READMEs mentions REA.
- [ucodia/desktop-games-nostalgia](https://github.com/ucodia/desktop-games-nostalgia) - `REA` Port of the 2000 Gemtree *Desktop Games* to macOS and the browser, built with Claude Code, REA and Ghidra. No license file.
- [tuunanet/rea-ski-or-die-reconstruction](https://github.com/tuunanet/rea-ski-or-die-reconstruction) - `REA` Rust + SDL2 rewrite of the 1990 DOS game *Ski or Die*. Assets come from your own copy. MIT OR Apache-2.0.
- [Moxnatiy/OpenBattlefield2](https://github.com/Moxnatiy/OpenBattlefield2) - `REA` C++20 clean-room reimplementation of the Battlefield 2 Refractor 2 engine. REA is documented in CLAUDE.md and `tools/rea.sh`, not the README. Needs the original game. MIT.
- [OpenRsG/GunZRs](https://github.com/OpenRsG/GunZRs) - `REA` Rust + Bevy rewrite of *GunZ: The Duel*, reading the Steam install. The executable is packed, so REA's role in the port is limited. Apache-2.0.
- [a-barzanti/ai-rebuilds](https://github.com/a-barzanti/ai-rebuilds) - `REA` Community collection of abandoned games rebuilt for the browser. Contributors use REA to write specs, then build from those specs. Ground rules forbid committing original game files. MIT.
- [mesflit/scp-cb-remaster-godot-android](https://github.com/mesflit/scp-cb-remaster-godot-android) - `REA` Native Android port of the free fan game *SCP: Containment Breach Remaster* 0.5.0 to Godot 4.6, rebuilt after REA 6.10.1 analysed `CB-Remaster.exe` and its .NET assemblies; the REA evidence JSON is in `analysis/`. Covers three zones and four SCPs so far. Ships downscaled game assets. CC BY-SA 3.0, the same licence as the original.

### Apps and tools

- [michaelshimeles/paper-rs](https://github.com/michaelshimeles/paper-rs) - `REA` Infinite-canvas design app in Rust (wgpu + egui), built after studying Paper's behaviour with REA and Claude Code. MIT or Apache-2.0.
- [michaelshimeles/rec-rs](https://github.com/michaelshimeles/rec-rs) - `REA` Rust screen recorder for macOS, after studying OBS Studio's architecture (OBS is GPL-2.0).
- [michaelshimeles/terminal-rs](https://github.com/michaelshimeles/terminal-rs) - `REA` Bloomberg-style trading terminal in Rust. Chart behaviour was studied from public TradingView pages. No license file.
- [az9713/wispr-flow-rea-teardown](https://github.com/az9713/wispr-flow-rea-teardown) - `REA` Teardown of Wispr Flow's voice pipeline. Each claim is marked proven, inferred or hidden, plus a 64-line local rebuild. The README does not link morluto/rea; it follows a tutorial video. No license file.
- [iammukeshm/hexgrab](https://github.com/iammukeshm/hexgrab) - `REA` .NET 10 colour picker written from REA's findings on PowerToys' shipped binaries. MIT.
- [AdamLinCodes/AdamTerm](https://github.com/AdamLinCodes/AdamTerm) - `REA` Minimal macOS terminal (SwiftTerm) after studying Ghostty with REA. No license file.
- [jangtrinh/design-os-studio](https://github.com/jangtrinh/design-os-studio) - `REA` Independent desktop studio that reads and writes the Figma .fig format (fig-kiwi containers, writes version 106) and reimplements editor behaviour locally, with a bundled stdio MCP server (39 tools). The README does not mention REA; public specs document `rea` (morluto/rea 6.7.0), including [E1-4](https://github.com/jangtrinh/design-os-studio/blob/df14c593e86edcc039adc2c67067bf8db64e9e84/docs/specs/v0.6/E1-4-styles-hold-variable-aliases.md). Source-available, not open source (PolyForm Shield 1.0.0).
- [JimLiu/baocut](https://github.com/JimLiu/baocut) - `REA` (author's post) BaoCut app, whose slides editor is adapted from Claude Slides. The README does not name REA. **Source-available (BaoCut Community License 1.0), not open source.**
- [LilZeeCN/zee-rp](https://github.com/LilZeeCN/zee-rp) - `REA` (author's reply) CLI and MCP for reading and writing Axure RP `.rp` prototype files. Validated only on macOS with Axure RP 11. MIT.
- [wquguru/cameo](https://github.com/wquguru/cameo) - `Claim?` The linked repo is the author's original desktop-pet app, not REA output. The author's follow-up post describes an REA-based reconstruction, but its source was not published. Apache-2.0.
- [lxistired/ledger-reborn](https://github.com/lxistired/ledger-reborn) - `REA` Independent local accounting app, built after studying QuickBooks Desktop for Mac 2024 trial with REA. See [discussion #2198](https://github.com/morluto/rea/discussions/2198). Preview release. MIT.
- [KarlssonChristoffer/DiskLens](https://github.com/KarlssonChristoffer/DiskLens) - `REA` WinDirStat-style disk analyzer for Windows 11, written by Claude Code. The author used REA to study the shipped WinDirStat 2.5.0 binary first. The author says the code has not been reviewed, so treat it as experimental. GPL-3.0-or-later: `crates/core/src/treemap.rs` and `palette.rs` port WinDirStat 2.5.0 GPL-2.0-or-later code, so this is a GPL derivative rather than clean-room work, and the README says so.
- [yazzang-homelab/blender-agent-sdk](https://github.com/yazzang-homelab/blender-agent-sdk) - `REA` Plain Python SDK for driving Blender from AI agents, with no MCP. Its grounding work is a REA and Ghidra pass over the stripped 174 MB Blender 5.2.2 binary, 301,393 procedures in about 70 minutes, cross-checked against the v5.2.2 source. GPL-3.0-or-later.
- [E2-Veera/calendar-reconstruction](https://github.com/E2-Veera/calendar-reconstruction) - `REA` Proof-of-concept rebuild of macOS Calendar in Swift/SwiftUI: month, week, day and year views, events, multiple calendars and search. The behaviour comes from REA evidence (rea-agents 6.5.0) on Calendar.app, with summaries in `evidence/rea/`. The README says it contains no Apple code or assets and does not commit the extracted resources. No license file.
- [soyrochus/mucrab](https://github.com/soyrochus/mucrab) - `REA (partial)` Rust port of muCommander's file-manager workflows (local, ZIP and SFTP browsing, copy, search, viewer, tabs), reconstructed from its published Java binaries. A pinned REA 6.5.0 probe inventories the JARs and checks class fingerprints; method recovery uses CFR and `javap`, not REA. Experimental. GPL-3.0.
- [devtechedge/feature-heist](https://github.com/devtechedge/feature-heist) - `REA` CLI that turns REA output into clean-room TypeScript rebuilds of single features, each checked against the original: a Markdown toggle from an MIT Electron app, the WETH9 contract from its bytecode, an npm search client from a HAR capture, Humanizer number words from the .NET assembly, and a function from a native ELF via Ghidra. The REA evidence is stored and hash-pinned, and every rebuild has a differential test. MIT.

### Hardware, protocols and drivers

- [a-funk/open-appleremote](https://github.com/a-funk/open-appleremote) - `Claim?` Makes the first-gen Apple TV Siri Remote work over Bluetooth on Linux. Pure Python standard library, MIT. Neither README nor post says which tool was used.
- [grisuno/VSL-DSP](https://github.com/grisuno/VSL-DSP) - `REA (partial)` Linux kernel module for PreSonus AudioBox VSL sound cards. The repo predates REA; REA helped with some vendor-library findings only. GPL-3.0.
- [Slyvan25/OpenGHub](https://github.com/Slyvan25/OpenGHub) - `Manual RE` Linux-native Logitech G HUB replacement over HID++ 2.0. Reverse-engineered from captures and documented in `docs/lighting.md`. No AI or REA mention. MIT.
- [cudanexus/vd-streamer-linux](https://github.com/cudanexus/vd-streamer-linux) - `REA` Linux port of Virtual Desktop Streamer, built with Claude Code + REA. Not yet tested on a real headset. MIT.
- [bitwisecook/quicken-2002-dumper](https://github.com/bitwisecook/quicken-2002-dumper) - `REA` Python reader that exports Quicken 2002 QDF v3 databases, plus several companion files, to SQLite, so old ledgers can be read without Quicken. The README credits `reverse-engineer-anything` and AI assistance. Findings are checked with page checksums, record validation and cipher test vectors, but not yet against a trusted Quicken export. Public domain (Unlicense).
- [Shirozo/xid8300-linux](https://github.com/Shirozo/xid8300-linux) - `REA` Linux CUPS filter, network backend and PPDs for Matica XID8300 / XID8100 card printers. The README says Claude Code drove REA over the Windows driver to recover the TCP protocol, then wrote the driver; it has printed cards on an XID8100, many options untested. No vendor code. GPL-2.0-or-later.
- [nicolvus/a6000-fw-decomp](https://github.com/nicolvus/a6000-fw-decomp) - `REA (agent instructions)` 🇪🇸 Sony A6000 firmware 3.21 reverse-engineered for a fully electronic shutter. A 2-byte patch made the real camera shoot silently; a later build bricked it, and it was recovered over SWD. The README names no tool; the repo's AGENTS.md tells agents to use REA first and Ghidra as backup. Experimental, tested on one camera. MIT.

### Security and evaluations

- [NullLabTests/OpenBSD_netcat_REA](https://github.com/NullLabTests/OpenBSD_netcat_REA) - `REA` Static analysis of Ubuntu's netcat-openbsd 1.234-1 with REA and Ghidra. MIT.
- [az9713/REA-demo](https://github.com/az9713/REA-demo) - `REA` REA analysing its own installed package, with falsifiable predictions and a self-grade. No license file.
- [REA discussion #1406](https://github.com/morluto/rea/discussions/1406) - `REA` Outside-in leak check of a production Next.js + Stripe app. REA itself is MIT.
- [REA discussion #2254](https://github.com/morluto/rea/discussions/2254) - `REA` Stripped bzip2 analysed and checked against an unstripped build. REA itself is MIT.
- [UnknownHacker1/rea-groundtruth](https://github.com/UnknownHacker1/rea-groundtruth) - `REA` Compares REA's reports with the actual code and provides one-command repros. MIT.
- [dagoSte/rea-safe-agents](https://github.com/dagoSte/rea-safe-agents) - `REA` Skill that contains REA and the receiving agent in two separate restricted Docker containers: no network, read-only roots, no capabilities, no Docker socket, and zero host mounts for the agent. Exposes 27 of REA's 207 tools through an allowlist, and shares only frozen, hash-approved copies of selected inputs with REA. Pins REA 6.7.0, Ghidra 12.1.4 and JADX 0.7.1. Linux and macOS are verified; Windows is experimental. MIT.
- [lalbers/agent-sandbox](https://github.com/lalbers/agent-sandbox) - `REA` Runs Claude Code and REA in rootless Podman, or a libkrun microVM per command, for analysing untrusted binaries. The threat model assumes the sample compromises both the agent and REA, so they see no host paths you did not mount and have no network route of their own. Tested only on Fedora 44 with SELinux. MIT.
- [Junhan2/reaproof](https://github.com/Junhan2/reaproof) - `AI-RE` Rates how exposed a shipped app is to agents such as REA, and closes what it can close: source maps carrying your original source, server keys, `.env` values and `.git` folders that ended up in the build output. Rates the result on its own "rea risk" scale and cross-checks its counts against `aapt`, `dexdump`, `readelf`, `otool` and `@electron/fuses` on 22 framework test apps. MIT.
- [MockirDev/antirea](https://github.com/MockirDev/antirea) - `AI-RE` The defensive side: a skill that puts "stop" directives in the instruction files agents read first, plus terminal shims and build hardening. It only stops agents that respect those files, and the README makes no measured claims. MIT.
- [qybaihe/bla](https://github.com/qybaihe/bla) - `REA` Counter-REA hardening for your own builds: it plants decoys and pushes artifacts past REA's documented resource budgets while keeping runtime behaviour the same. The README separates results measured by running real REA (capacity or budget errors on ASAR, WASM, Go, EVM, PCAP, SQLite, model files and more) from its benchmark's token and cost figures, which are internal estimates. Ghidra-based paths were not tested. MIT.
- [i098/ReClarity](https://github.com/i098/ReClarity) - `REA` The counterpart to BLA: a skill and toolkit that keeps REA working on BLA-hardened builds by scanning for trap shapes, cleaning a duplicate of the build and checking by running it in a sandbox. In its recorded test, plain REA answered 0 of 3 questions and REA + ReClarity 3 of 3; the README says that was one run, one model and one BLA seed, and that auto-triggering does not work yet. MIT.
- [davepartner/anti-reverse-engineer-anything](https://github.com/davepartner/anti-reverse-engineer-anything) - `AI-RE` AREA, another defensive toolkit aimed at REA and the tools it drives (Ghidra, Frida, LLDB, DevTools and others): it strips what builds leak and closes debugging channels, with obfuscation and anti-debug steps. The README makes no measured claims. MIT.
- [KoNit-K/papertrade-research](https://github.com/KoNit-K/papertrade-research) - `REA` Independent research on Papertrade, a perpetual-futures protocol on HyperEVM: its frontend flows, contract bytecode, fees, liquidations and PAPER reward rules. REA cross-checks the client against the contracts, alongside the official docs and public code. Research preview, English and Chinese. Apache-2.0.

## The wider wave: without confirmed REA

These projects came up alongside REA. Their READMEs do not say REA was used, so they are listed as background.

- [storytold's Craft apps](https://github.com/storytold/photocraft) - `Rebuild` PhotoCraft (Photoshop-style, about 59k stars), [WordCraft](https://github.com/storytold/wordcraft), [GridCraft](https://github.com/storytold/gridcraft), [VectorCraft](https://github.com/storytold/vectorcraft), [FilmCraft](https://github.com/storytold/filmcraft), [LightCraft](https://github.com/storytold/lightcraft), [PdfCraft](https://github.com/storytold/pdfcraft), [DeckCraft](https://github.com/storytold/deckcraft), [CADCraft](https://github.com/storytold/cadcraft), [EffectCraft](https://github.com/storytold/effectcraft), [DesignCraft](https://github.com/storytold/designcraft), [SoundCraft](https://github.com/storytold/soundcraft) and [FigCraft](https://github.com/storytold/figcraft). Clean-room rewrites, mostly alpha. WordCraft's AGENTS.md forbids disassembling the Word program, so it is a black-box rewrite. Only FilmCraft says it was "largely built" by agents. Dual MIT or Apache-2.0. [ArtCraft](https://github.com/storytold/artcraft) is the pre-existing AI creation app in the same series, not a rewrite.
- [AsyncFinn/rook](https://github.com/AsyncFinn/rook) - `Rebuild` Rust reimplementation of the Roblox engine, tested against Studio recordings. Early development. Apache-2.0.
- [tallowmere/free-heroes4](https://github.com/tallowmere/free-heroes4) - `Rebuild` C++23 reimplementation of the Heroes of Might and Magic IV engine. Needs GOG game files. Unfinished. GPL-3.0.
- [designgears/wine-uwp](https://github.com/designgears/wine-uwp) - `AI-RE` Patches Wine to run Windows Store apps such as Shapr3D. Not clean-room: it uses Microsoft's own components. The AI claim comes from the author's X post. No license file.
- [Universal Modder](https://github.com/rehan-remade/universal-modder) - `AI-RE` Claude Code / Codex plugin that mods games you own (for example, Minecraft content inside GTA V). A modding toolkit, not a reimplementation. MIT.
- [Firefighter: DOS binary to Rust](https://x.com/esrtweet/status/2106983467141509385) - `AI-RE` Eric S. Raymond recovered the Pascal logic of an old DOS game from its binary and rewrote it in Rust. The work predates REA. No public code found.
- [Modern Warfare 2 decompilation](https://x.com/momo5502/status/2108886652391141721) - `AI-RE` Author reports 17 agents over three months, 83% of functions byte-matched. Code is not public.
- [ruguevara/zx-reaper](https://github.com/ruguevara/zx-reaper) - `AI-RE` Agent harness (Claude Code or Codex) that turns ZX Spectrum 48K games into annotated asm that rebuilds byte for byte, then ports it to Python step by step, each stage tested against the one before. Borrows REA's evidence discipline but does not use REA. No license file.
- [b-nnett/grok-bot-0.18-reconstructed](https://github.com/b-nnett/grok-bot-0.18-reconstructed) - `Manual RE` Readable TypeScript reconstruction of the Grok Bot 0.18.0 macOS app's runtime (Electron host, coordinator, protocol), rebuilt into a working app. It keeps the minified shipped renderer, adds a router for Cursor, Claude Code, Codex and OpenRouter, and an optional local Docker sandbox. The README names no AI tool for the reconstruction. No license file, and NOTICE.md says no upstream license is granted; the repo also keeps the original installers in Git LFS. Archived (read-only) by its author.
- [RongleCat/grok-bot-sdk](https://github.com/RongleCat/grok-bot-sdk) - `Manual RE` Unofficial Node.js SDK that reproduces the Grok Bot 0.78.1 desktop client's login, read, send and reply-stream calls. Not an xAI or Cursor product. MIT.
- [ArvinYin1/grokbot-animation-anatomy](https://github.com/ArvinYin1/grokbot-animation-anatomy) - `Manual RE` Interactive explainer of the Grok Bot avatar engine, from static analysis of the app's `app.asar`: a line-level port checked frame by frame against the original, plus extracted animation data (53 states). Study use only; extracted data stays with its owners. MIT.
- [jeremy-prt/bloub](https://github.com/jeremy-prt/bloub) - `Rebuild` SVG recreation of the x.ai bot avatar's 14 states, with every constant measured off a reference video rather than taken from the app. MIT for the code, not the design.
- [aliasfoxkde/FireCraft-CraftAnything-Experiment](https://github.com/aliasfoxkde/FireCraft-CraftAnything-Experiment) - `Rebuild` FireCraft, a clean-room Rust (egui) raster and vector editor modelled on Adobe Fireworks CS6, with an MCP server and builds for Windows, macOS, Linux and the web. The repo name says it was made with Craft Anything; the README names no tool. Contains no Adobe code. Early (v0.3.11). MIT.

## Static recompilation: games rebuilt as native code

Static recompilation translates a game's machine code into C or C++ ahead of time and compiles it into a native program, with no emulator at run time. Since late October 2026 a wave of these ports has been written largely by AI coding agents, which is why they are here. None of them ships game files: each one builds the game on your machine from your own legally dumped copy, and the result must not be shared. Platform holders have taken legal action against console emulation before, so read the [legal section](#legal-and-controversy). The AI evidence is the project's README or, where noted, its commit trailers. Star counts are from 2026-11-19. For 60 more Switch and Switch 2 ports, sorted by device, see the sister list awesome-switch-recomp under [Other lists](#other-lists).

- [seedds/nxnative](https://github.com/seedds/nxnative) - `AI-RE` Your own Switch and Switch 2 games running natively on Apple silicon Macs, iPhone and iPad: an NSO rewriter, a Horizon HLE host and NVN rebuilt on Metal, with one script that packs a game into a Mac app or an unsigned IPA. The repo has an AGENTS.md and an agent bring-up guide, and some commits are co-authored by Claude. About 16k stars. MIT.
- [jhaizhou-ops/S2Arm](https://github.com/jhaizhou-ops/S2Arm) - `AI-RE` Switch games rewritten to native ARM64 for iPhone, iPad and Mac, graphics straight to Metal, one app for the whole library, with graphical launchers for Mac and Windows that an AI assistant can drive. Builds on nxnative and Ryujinx. More than 3,000 of its about 7,300 commits are co-authored by Claude, and it has an [LLM policy](https://github.com/jhaizhou-ops/S2Arm/blob/main/LLM_POLICY.md). Bring your own games and keys. About 3.7k stars. Apache-2.0.
- [valentderah/totk-pc-recomp](https://github.com/valentderah/totk-pc-recomp) - `AI-RE` *The Legend of Zelda: Tears of the Kingdom* recompiled to native Windows and Linux x86-64 with a Vulkan renderer. The README says most of the code and documentation is written by Claude Code under the maintainer's direction. Its AArch64-to-C lifter is the base of several later ports. About 7.7k stars. MIT.
- [adriadam10/mkw-recomp](https://github.com/adriadam10/mkw-recomp) - `AI-RE` *Mario Kart World* (Switch 2) recompiled to native Linux and Windows: AArch64 translated to C ahead of time, NVN2 reimplemented on Vulkan, SM86 shaders translated to SPIR-V. The README's "How it was made" says Claude did most of the typing over about ten days, with every change measured or tested. Early: some menus still need work and there is no online play. About 1.5k stars. MIT.
- [sostenesfreitas/ocarina-recomp](https://github.com/sostenesfreitas/ocarina-recomp) - `AI-RE` 🇧🇷 *Ocarina of Time* (the Switch 2 remake) running natively on Windows, built from your own copy. The repo has a CLAUDE.md, and more than half of its commits are co-authored by Claude. Experimental and tested on one PC; since November 2026 the authors recommend the Hookshot port for playing and keep this repo as a Portuguese help point. About 1.2k stars. GPL-3.0.
- [pixl27/ProjectReLink](https://github.com/pixl27/ProjectReLink) - `Manual RE` Another native Windows recompilation of the Switch 2 *Ocarina of Time* remake, for one exact game version, with an installer that builds the game on your PC in 10 to 45 minutes. The README names no AI tool. About 470 stars. GPL-3.0-or-later.
- [sp00nznet/ps3recomp](https://github.com/sp00nznet/ps3recomp) - `AI-RE` Runtime libraries, system stubs and analysis tools for statically recompiling PlayStation 3 games (PPU and SPU) into native PC programs. Hundreds of its commits are co-authored by Claude. About 700 stars. MIT.
- [bc160201983/GoW-Ascension-Recomp](https://github.com/bc160201983/GoW-Ascension-Recomp) - `AI-RE` *God of War: Ascension* (PS3, European disc 1.00) recompiled to native Windows on top of ps3recomp, with a Direct3D 12 renderer and community-run multiplayer servers. Almost every commit is co-authored by Claude. The author has said they cannot continue the project. About 190 stars. MIT for the port's own code; one launcher file is GPL-2.0.

## Behaviour-checked rewrites

A rewrite where every step is compared with recorded behaviour of the original program, so the agent cannot drift. The same idea appears in rook and zx-reaper under [The wider wave](#the-wider-wave-without-confirmed-rea), and in feature-heist under [Apps and tools](#apps-and-tools), which runs a differential test on every REA-based rebuild.

- [erkamyaman/rust-anything](https://github.com/erkamyaman/rust-anything) - `Rebuild` Rewrites an app in Rust one piece at a time: it records what the original Node.js, Python, C, Go, Ruby or Java program returns or throws, your coding agent writes the Rust, and every piece is replayed against the recording before it moves on, until the app is pure Rust. Its showcase is a Prettier port that matches 17,224 recorded runs byte for byte, about 19 times faster. Works with Claude Code, Codex, Cursor, Gemini CLI and OpenCode. You rewrite code you have the source for, so this is not reverse engineering. It can only catch what the recording covers. About 4.4k stars (2026-11-19). MIT.

## Plugins and integrations

- [zhaofeng130/dsh-rea](https://github.com/zhaofeng130/dsh-rea) - DeepSeek Harness adapter that registers the REA Skill and tools.
- [ya123-4/rea-dsh-plugin](https://github.com/ya123-4/rea-dsh-plugin) - DeepSeek Harness plugin that registers REA MCP tools.
- [sheilacraig/dsh-rea-mcp](https://github.com/sheilacraig/dsh-rea-mcp) - Config-only DeepSeek Harness bundle that mounts REA.
- [Fanqi89/dsh-rea](https://github.com/Fanqi89/dsh-rea) - Config-only DeepSeek Harness bundle that mounts REA's MCP server, with setup scripts for Windows, macOS, Linux and WSL and a per-version compatibility audit. MIT.
- [cognixws/picode-rea](https://github.com/cognixws/picode-rea) - PiCode extension enabling REA's static-analysis tools. Pins rea-agents 6.1.0; current is 6.7.0.
- [pablodiazjorge/rea-casebook](https://github.com/pablodiazjorge/rea-casebook) - Claude Code mod that logs REA evidence and requires conclusions to cite real `evidence_id`s.
- [laaielichter/reverseport](https://github.com/laaielichter/reverseport) - CLI + MCP for porting reverse-engineering results to Godot, Unity, Unreal and three.js. **Note:** its README says the analysis engine is "based on REA", and its notices say REA code is MIT-licensed. Treat it as a derivative of REA, not an independent tool.
- [Hubupup/REA-ReverseEngineerAndroid](https://github.com/Hubupup/REA-ReverseEngineerAndroid) - Android-only hard fork of REA 6.8.0 with 117 MCP tools for APKs, device state, runtime behaviour and native libraries. Built from its own source, not updated from the `rea-agents` npm package, though it keeps REA's identifiers. MIT.
- [Nowng/rea-mcp](https://github.com/Nowng/rea-mcp) - LM Studio plugin that wraps the original REA MCP server, for local models. It clones REA at runtime.
- [sickpyramid/ReaFuse](https://github.com/sickpyramid/ReaFuse) - Builds on REA to fuse two JS/TS source projects. v0.1, alpha.
- [dav1dngy/era-agent](https://github.com/dav1dngy/era-agent) - Evidence-driven reverse-engineering agent with a self-improvement lab. Experimental, v0.1.0.
- [alexmi256/rea-agent-docker](https://github.com/alexmi256/rea-agent-docker) - Docker images for REA. Four variants: Ghidra + Hopper, ghidra, hopper, and ida. The IDA image does not ship IDA itself. Linux/amd64 only.
- [psyb0t/docker-reverse-engineer-anything](https://github.com/psyb0t/docker-reverse-engineer-anything) - Unofficial Docker image of REA with JADX, Apktool and adb built in, Ghidra on demand, and a Streamable HTTP MCP endpoint, so agents can reach REA over the network. WTFPL.
- [voidvenom/oh-my-rea](https://github.com/voidvenom/oh-my-rea) - Terminal agent (`omr`) for reverse engineering, built on REA. Point it at an app, binary, firmware image or website and ask a question; answers cite the evidence it retained. Asks before installing `rea-agents`, and works with OpenAI, Anthropic or Gemini keys. MIT.
- [Artesiana/bridge-anything](https://github.com/Artesiana/bridge-anything) - Agent skill that uses REA to find where API-less desktop or back-office software keeps its data, then builds a small REST, MCP and CLI bridge your app talks to. Starts by checking that you hold the licence and have the right to do it, and writes only through paths the software itself uses. MIT.
- [utabk/marrow](https://github.com/utabk/marrow) - Desktop GUI for REA on macOS, Windows and Linux (formerly REA Studio). Native binaries open in a classic code browser with listing, decompiler, function graph and symbol tree, and every REA tool gets its own form. Everything shown comes from REA's own answers; it runs the REA you install. Independent, MIT.
- [JuanDiegoRuiz22/ReaAgents](https://github.com/JuanDiegoRuiz22/ReaAgents) - 🇪🇸 Isolated, hash-pinned install of `rea-agents` 6.8.0 for Claude Code on Windows: a portable Node, an isolated launcher, project-only MCP registration, restrictive Claude Code permissions, a network monitor and a security audit of the pinned version. Unofficial, MIT.
- [ahmedmetered/anyrea](https://github.com/ahmedmetered/anyrea) - Registers REA's MCP server with any agent that reads MCP configuration and installs its workflow skill into any agent that reads `SKILL.md`. On an unsupported Node version it warns instead of refusing. Early, MIT.
- [moonfruit/homebrew-tap](https://github.com/moonfruit/homebrew-tap/blob/main/Formula/rea-agents.rb) - One person's Homebrew tap. Not in homebrew-core.
- [czcdr/dsh-plugin-rea](https://github.com/czcdr/dsh-plugin-rea) - Third-party adapter that brings the morluto/rea MCP server into DeepSeek Harness as `mcp__rea__*` tools. Version 2.x installs the REA CLI, JDK and Ghidra for you.
- [ShadowSwaps/REA-Reconstruction-Companion](https://github.com/ShadowSwaps/REA-Reconstruction-Companion) - Agent Skill that turns REA findings into a specification, architecture, plan and validation steps for rebuilding an app, feature or format.
- [aicodeking/leanrea](https://github.com/aicodeking/leanrea) - `AI-RE` One 8 KB skill file that replaces the REA MCP layer and drives the same tools directly through the shell. Ships a 36-run benchmark: against REA 6.5.0 it used 38 % less wall time, 35 % less cost, 56 % fewer turns and 60 % fewer tokens at the same accuracy, while loading 34.5k tokens of context instead of 400.7k. Caveats: three reps per cell, one model, one machine, and Ghidra, Hopper and JADX absent from both arms. MIT.
- [nesaon03/XYREVERSE](https://github.com/nesaon03/XYREVERSE) - `AI-RE` Agent skill pack covering IDA, Ghidra, kernel drivers, .NET, IL2CPP, Unreal, Frida, x64dbg and REA. MIT.
- [kandada/rea-python](https://github.com/kandada/rea-python) - `AI-RE` Unofficial Python port of REA, written because the author's Python-based agent products needed native integration. Not endorsed by the upstream authors. MIT.
- [Fractal-Tess/rea-flake](https://github.com/Fractal-Tess/rea-flake) - `AI-RE` REA packaged for Nix. MIT.
- [conda-forge/rea-agents-feedstock](https://github.com/conda-forge/rea-agents-feedstock) - conda-forge package for REA (`rea-agents`). It does not install Hopper, Ghidra or IDA. Package MIT, recipe BSD-3-Clause.
- [cranebeaker/coop-anything](https://github.com/cranebeaker/coop-anything) - `AI-RE` MCP server, playbook and agent skills that have a coding agent add co-op to a single-player game: look for existing co-op mods, reverse-engineer the game if needed, test with bots, and package it for Steam. Suggests pairing it with a reverse-engineering MCP such as REA, GhidraMCP or ida-pro-mcp. Every player needs their own copy, and it does not touch anti-cheat or online services. MIT.

## Guides and research

- [AlicanAkyol/blindsight](https://github.com/AlicanAkyol/blindsight) - `AI-RE` GhidraMCP/Ollama regression harness for triage findings, delivered-code coverage and tool writes. A pilot with two synthetic ELF fixtures and one model; no REA integration. Apache-2.0.
- [REA or Craft Anything?](docs/rea-vs-craft-anything.md) - This list's side-by-side of the two tools from their own READMEs: REA returns evidence for your agent to act on, Craft Anything runs a study, build and compare loop and defaults to clean room.
- [ringozzt/rea-research](https://github.com/ringozzt/rea-research) - 🇨🇳 Chinese technical research: architecture, evidence model, what DX-Ball's numbers mean, trust model, and the gap between stars and installs. Unlicensed, data from 10-11. Read this first.
- [pablodiazjorge/rea-lab](https://github.com/pablodiazjorge/rea-lab) - 🇪🇸 Setup, exercises and tool evaluation on Windows with Ghidra. Five preregistered studies, 482 runs, and the most decision-relevant evidence in this list. Study 1: Claude Code solved 28 of 30 crackmes with and without REA, but REA runs took about twice as long and cost more. Study 2: on harder binaries, 11 of 24 runs solved without REA against 4 of 24 with it, again at about twice the time and cost; the author labels the difference not significant (exact McNemar, p = 0.092). Studies 3 and 4 found no significant difference either. Study 5: REA's official skill changed nothing measurable against no skill, and the author's improved version made runs 14 % more expensive than the official one. Use REA for targeted questions on a known surface, not open-ended exploration.
- [jinshi666888/rea-playbook](https://github.com/jinshi666888/rea-playbook) - 🇨🇳 Hands-on lab: a minimal Electron target, evidence extraction with `file:line` references, and an MCP probe.
- [valorisa/Reverse-Engineer-Anything](https://github.com/valorisa/Reverse-Engineer-Anything) - 🇫🇷 Unofficial French guide, including the legal framework.
- [REA: Reverse Engineer Anything with AI Agents & MCP (HoangYell)](https://hoangyell.com/rea-explained/) - Introduction.
- [Reverse Engineer Anything: What the Viral REA MCP Actually Does (MindStudio)](https://www.mindstudio.ai/blog/reverse-engineer-anything-mcp) - What REA does, without the hype.
- [Agentic Reverse Engineering: What REA Is and How to Start (El Solitario)](https://elsolitario.org/en/2026/10/10/rea-reverse-engineering-for-coding-agents/) - Getting started.
- [How To Use REA To Clone Any Software In Minutes (Eric Tech, YouTube)](https://www.youtube.com/watch?v=FnB9tHKBJXQ) - Video tutorial.
- [inematds/rea-engenharia-reversa](https://github.com/inematds/rea-engenharia-reversa) - 🇧🇷 Guide to REA in Portuguese, English and Spanish, with links, cases, an honest assessment and a test run.
- [ZooHero500/reatool](https://github.com/ZooHero500/reatool) - Unofficial REA tutorials and comparisons for installing and using it with coding agents. Not affiliated with morluto.
- [JoasASantos/REA-Prompts](https://github.com/JoasASantos/REA-Prompts) - Prompt collection for REA, covering native binaries, firmware, games, Android, Electron and websites. Its cloning prompts are framed as clean-room work, and its licensing and cracking-research prompts ask for documentation only, not bypasses. MIT.

## Related MCP reverse-engineering tools

Tools that REA drives, or tools in the same category.

- [mrexodia/ida-pro-mcp](https://github.com/mrexodia/ida-pro-mcp) - MCP server for IDA Pro, used by REA's IDA Pro profile. Its author now recommends the official [HexRaysSA/ida-mcp](https://github.com/HexRaysSA/ida-mcp).
- [0xshlomil/ida-free-mcp](https://github.com/0xshlomil/ida-free-mcp) - Native bridge for IDA Free, used by REA (see `docs/ida-provider.md`).
- [LaurieWired/GhidraMCP](https://github.com/LaurieWired/GhidraMCP) - MCP server for Ghidra. REA calls Ghidra's `analyzeHeadless` directly, so this is a peer tool, not a dependency.
- [storytold/craft-anything](https://github.com/storytold/craft-anything) - `AI-RE` Craft Anything, from the ArtCraft team behind the Craft apps: a pure-Rust engine with about 320 inspection tools (native, .NET, Java, Android, Electron, websites, firmware, game files), each a CLI command and an MCP tool. It goes one step past analysis: Study, then a coding agent (Claude Code first) builds a new project, Check compares the build with the original, then Ready. Clean room mode is the default and reads only what a visitor can see; Deep mode reads code and files, with Ghidra if installed. The README does not mention REA; see [REA or Craft Anything?](docs/rea-vs-craft-anything.md). Early alpha, created 2026-10-31. MIT or Apache-2.0.
- [Fanqi89/dsh-craft-anything](https://github.com/Fanqi89/dsh-craft-anything) - DeepSeek Harness plugin that bridges the local Craft Anything CLI as `mcp__craft__*` tools, with a clean-room / deep mode switch. Same author as the REA bundle Fanqi89/dsh-rea. MIT.
- [JuneYaooo/rea-video](https://github.com/JuneYaooo/rea-video) - `AI-RE` Agent skill and CLI (Claude Code, Codex) that reverse-engineers a video shot by shot: whether each shot was filmed, AI-generated or coded, the likely prompts, and a remake plan. **Not related to morluto/rea** despite the name; it analyses videos, not software. Apache-2.0.
- [N0zoM1z0/touhou-reverse-engineering](https://github.com/N0zoM1z0/touhou-reverse-engineering) - `AI-RE` Evidence-first IDA + Codex notes, including runtime patch experiments. No REA mention.
- [emirmrkaljevic/usb-rea](https://github.com/emirmrkaljevic/usb-rea) - `AI-RE` MCP server and CLI for USB protocol reverse engineering: capture traffic (pcap/pcapng) while you use a device's Windows vendor app, it decodes the transfers, infers the command structure and generates a Linux userspace driver. **Not related to morluto/rea** despite the name. MIT.
- [isneoz1/revelix](https://github.com/isneoz1/revelix) - Open reverse-engineering platform served as an MCP server (131 tools), a CLI and a local web UI. It bundles the Ghidra decompiler compiled to WebAssembly alongside decompilers for .NET, Java, Python, Rust and others, so it needs no Java or Python. Samples are never executed, and network access and writes are off by default. A peer of REA, not built on it. MIT.
- [planners1490/area](https://github.com/planners1490/area) - `AI-RE` Anti-Reverse Engineering Anything: a defensive agent skill and offline Python CLI that audits your own Mach-O, ELF and PE builds for leaked symbols and toolchain paths, obfuscation that the compiler folded away, signing and portability problems, and README claims the binary does not back up. Does not use REA. MIT.

## Other lists

- [AIshihzong/awesome-tv-debloat](https://github.com/AIshihzong/awesome-tv-debloat) - Sister list from the same maintainer: 80+ projects where coding agents and other tools strip ads and bloat from smart TVs (CleanYourTV and the wave after it), sorted by TV, each checked for root and undo. Bilingual. CC0-1.0.
- [AIshihzong/awesome-switch-recomp](https://github.com/AIshihzong/awesome-switch-recomp) - Sister list from the same maintainer: 60 Switch and Switch 2 static recompilations and native ports, many written with AI coding agents, sorted by device (iPhone, Mac, PC, Steam Deck, Android) with the game version each needs. Own-copy only. Bilingual. CC0-1.0.
- [sqwu/rea-gems](https://github.com/sqwu/rea-gems) - Daily-updated gallery of REA cases, built from official pages, GitHub, HN and Reddit. Includes some mirror clones; check before use.
- [git-sanbu/awesome-rea](https://github.com/git-sanbu/awesome-rea) - REA case collection in 13 languages (49 cases as of 2026-12-03). Each case gets its own write-up of what REA contributed and what is still unverified, plus a searchable site.
- [miles990/rea-case-rankings](https://github.com/miles990/rea-case-rankings) - Daily scored ranking of REA cases with JSON, RSS and llms.txt (formerly `rea-awesome`).
- [kaixinbaba/awesome-rea](https://github.com/kaixinbaba/awesome-rea) - Catalog of reverse-engineering, reimplementation and compatible alternatives ([awesomerea.com](https://awesomerea.com)). REA is not required.
- [zhuyansen/awesome-ai-reverse-engineering](https://github.com/zhuyansen/awesome-ai-reverse-engineering) - AI reverse-engineering tools, each with a security rating. Bilingual.
- [DiscoverBox/awesome-ai-reverse](https://github.com/DiscoverBox/awesome-ai-reverse) - 🇨🇳 AI-assisted reverse-engineering tools across MCP, Skills, plugins and agents.
- [songshikang0111/awesome-REA-cases](https://github.com/songshikang0111/awesome-REA-cases) - Tracks REA and AI reverse-engineering cases several times a day. 627 cases as of 2026-10-20, each marked as confirmed-REA or not, with categories and a search index. English by default, with a Chinese edition.
- [Asymmetrical-1024/awsome-REA](https://github.com/Asymmetrical-1024/awsome-REA) - 🇨🇳 REA case collection with post screenshots, evidence excerpts and verification limits.
- [yibie/awesome-rea](https://github.com/yibie/awesome-rea) - Only includes AI decompilation and porting cases with stated acceptance tests.
- [heaven-hm/awesome-reverse-engineered-games](https://github.com/heaven-hm/awesome-reverse-engineered-games) - AI-rebuilt games.
- [SubmitGame/awesome-decomp-games](https://github.com/SubmitGame/awesome-decomp-games) - Decompiled games, many playable in the browser. CC0-1.0.
- [morluto/awesome-reverse-engineering](https://github.com/morluto/awesome-reverse-engineering) - Curated general reverse-engineering tools and learning resources for binaries, applications, firmware, file formats and protocols, maintained by REA's own author. Organised by the task you want to do rather than by tool. It already runs its own weekly link check in CI. CC0-1.0.
- [reacher-z/Awesome-REA](https://github.com/reacher-z/Awesome-REA) - Bilingual catalogue of reverse-engineering tools, reconstruction projects, case studies and research papers across websites, games, apps, binaries, firmware and protocols, with a searchable site and a separately labelled automated repository index. MIT.
- [EnzoVezzaro/rea-faang](https://github.com/EnzoVezzaro/rea-faang) - Product catalog for agent-led clean-room rebuilding: 193 product dossiers, candidate open-source alternatives, and portable build skills. MIT.
- [Reversed with AI](https://reversedwithai.com) - Directory of AI-assisted reverse-engineering projects (games, firmware, protocols, apps), over 800 so far, each with the model used, the outcome, the author's reported time and cost, and a link to its source. Has setup guides, a news feed, a free keyless JSON/CSV API and a list of playable AI-decompiled games. Anyone can submit. Data under CC BY 4.0. Sells sponsored placements. REA is not required.

## Discussion and press

- [Hacker News: Reverse engineer anything with agents, from app behavior down to native binaries](https://news.ycombinator.com/item?id=50058850)
- [GitHub discussion: reducing token waste in REA workflows](https://github.com/morluto/rea/discussions/1958)
- [GitHub discussion: install notes and pitfalls on Fedora-family Linux](https://github.com/morluto/rea/discussions/1435)
- [GitHub discussion: Linux benchmarks (Node 22/24/26 startup and five local models)](https://github.com/morluto/rea/discussions/1998)
- [Startup Fortune](https://startupfortune.com/an-ai-agent-that-reverse-engineers-any-software-just-hit-number-one-on-github/)
- [Cybersecurity News](https://cybersecuritynews.com/reverse-engineer-anything-tool/)
- [CyberPress](https://cyberpress.org/new-open-source-rea-tool/)
- [RuntimeWire](https://runtimewire.com/article/matthew-berman-rea-ai-reverse-engineering)
- [MayhemCode](https://www.mayhemcode.com/2026/10/rea-reverse-engineering-tool-can-ai.html)

The [by-app index](docs/by-app.md) lists alternatives by the app they replace.

More posts, roundups, critics and press are in [Press and posts about REA](docs/press-and-posts.md).

## Legal and controversy

REA's rise has also brought controversy. Keep these in mind when you use or share a case:

- **Clean-room claims:** critics note that one agent doing both analysis and rebuilding does not meet the personnel separation of traditional clean-room development.
- **Scope:** the official project does not claim to recover original source code or clone a whole application. DX-Ball's 3,205 / 63 figures apply to one function (see [rea-research](https://github.com/ringozzt/rea-research)).
- **Privacy and trust:** analysis runs locally, but tool results pass through the agent to the model provider. SECURITY.md says REA is not a sandbox.
- **Commercial tools:** IDA Pro, Hopper and JEB must be legally licensed. REA provides no licenses.
- **Service terms:** Anthropic's and OpenAI's terms prohibit reverse-engineering their own services. They do not cover other software, but cases that target Claude Slides, Claude Code, Claude Chrome or Codex's browser feature should be checked against the terms yourself.
- **Official position:** DISCLAIMER.md lists permitted uses: learning, research, interoperability, preservation, security research, vulnerability disclosure, and CTFs. It excludes copying proprietary software or reproducing its protected code and assets. See [DISCLAIMER.md](https://github.com/morluto/rea/blob/main/DISCLAIMER.md).

This list does not accept projects whose main purpose is bypassing licensing, copying paid features, or distributing copyrighted assets.

**Beware of fake downloads:** GitHub has repositories that claim to offer an "official free download" of REA as zip files. The official channels are [morluto/rea](https://github.com/morluto/rea), [rea.tools](https://rea.tools/) and the npm package `rea-agents` (`npx rea-agents setup`). Do not run archives or executables from anywhere else.

## Contributing

Suggestions are welcome as issues or pull requests. Inclusion rules:

1. Prefer **open-source** projects with a source link. Cases without code belong on the [X page](docs/x-posts.md).
2. A community case needs evidence that REA was used (the README, the author's post or an official showcase). Otherwise it goes in "The wider wave".
3. One line per entry: `- [Name](link) - what it does, and its tag.`
4. No mirrors, pure forks, or projects whose main purpose is infringement or bypassing licensing.
5. Takedown requests: open an issue with the project name and reason. We will remove the entry and keep the evidence archived.

### How this list stays accurate

- Every `REA` tag needs a source: the project README, the author's post or the official showcase. Each one has an evidence row in [Did it really use REA?](docs/is-it-rea.md).
- [`scripts/validate_list.py`](scripts/validate_list.py) runs on every pull request. It checks tags, licenses, that the English and Chinese lists match, anchors, the table of contents and known mirrors.
- A link check runs on every pull request and on a schedule ([`links.yml`](.github/workflows/links.yml)).
- A daily search collects candidate repos into one issue. Nothing is added automatically: a maintainer reads each source and tags it by hand.
- Numbers carry the date they were checked, and every change ships in the [weekly digest](https://github.com/AIshihzong/awesome-reverse-engineer-anything/releases).

### Contributors

Thanks to [@Rakesh-7989](https://github.com/Rakesh-7989) for the CI, the validator rules and the English X page, [@AlicanAkyol](https://github.com/AlicanAkyol) for blindsight, and everyone who submitted a case through the [issue form](https://github.com/AIshihzong/awesome-reverse-engineer-anything/issues/new?template=case.yml).

---

If this list saved you a search, a [⭐](https://github.com/AIshihzong/awesome-reverse-engineer-anything) helps the next person find it. New cases arrive every week in the [weekly digest](https://github.com/AIshihzong/awesome-reverse-engineer-anything/releases).
