# MGD: Machine God Desktop (EntityOS VM on this laptop)

Goal (Immortal, 2026-11-30): a desktop app. Opening it boots the EntityOS VM; inside the VM runs the already built
Machine God harness (v0.1.3: `machine-god-core` TUI + the bundled `claude` agent CLI), rebuilt so it equals the
Claude Code configuration of this laptop (hooks, skills, CLAUDE.md, memory, MCP/organs). Everything runs INSIDE the VM,
except API-OMNI-BRAIN (omnipool), which is a separate application on the host and is only CONNECTED to the VM.
NO local models anywhere (no llama/gguf/ollama/whisper/embedding servers, no 0.8B organ, no "herz"/Titan model calls).
All language-model calls go to the omnipool.

## Fixed facts (measured 2026-11-30, do not re-derive)
- Host: Ubuntu 26.04, x86_64, KVM works (`/dev/kvm` rw for the user), qemu-system-x86_64 + qemu-img + virtiofsd installed,
  `debugfs`, `mke2fs`, `resize2fs`, `e2fsck`, `fakeroot`, `bwrap`, `zstd` installed, no root/sudo. Never use sudo.
- Assets (read-only inputs, copied from the machine-god server, do not modify): `$MGD_ASSETS` (default `~/mgd-stage/from-vps`):
  - `eos/vmlinuz`, `eos/initrd.img`, `eos/rootfs.raw` (1 GiB ext4 label eosroot, Debian 13 cloud kernel 6.12.117, python3.13 with sqlite3/ssl/ctypes,
    systemd, bash, awk, sed, perl; NO ip, curl, git, jq, sqlite3 CLI; virtio_net/virtio_blk are modules, virtiofs/fuse built in, 9p absent)
  - `machine-god/0.1.3/` (Apache-2.0): `machine-god-core` (Rust TUI, glibc only), `machine-god-bridge-bun`, `grid/`, `reflect/`, `fusion/`, `bridge/`,
    `node_modules/@anthropic-ai/claude-agent-sdk-linux-x64/claude` (the native agent CLI, 362 MB)
  - `mg-vm/` run-vm.sh and README (original isolation design: no network; we deliberately deviate, see below)
  - Reference of how the server starts the harness: env `ANTHROPIC_BASE_URL=<omnipool>`, `ANTHROPIC_API_KEY=<pool key>`, `MACHINE_GOD_OMNIPOOL=0`,
    `DISABLE_TELEMETRY=1 DISABLE_AUTOUPDATER=1 CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`, then `machine-god-core` (TUI) or `claude -p ...`.
- Host config to port (copy, never move, never edit the originals): `~/.claude/settings.json`, `~/.claude/hooks/`, `~/.claude/skills/`,
  `~/.claude/star/`, `~/.claude/CLAUDE.md`, `~/CLAUDE.md`, `~/.claude/projects/*/memory/`, plugin dirs listed in `enabledPlugins`.
- Omnipool (API-OMNI-BRAIN) on the host: `127.0.0.1:8799`, speaks `/v1/messages` (Anthropic) and `/v1/chat/completions`. The app key is in
  `$MGD_HOME/secret/omni.key` (mode 600). NEVER print, log, commit or put it on a command line; read it from the file, pass it by environment or file only.
- Verified: real `claude -p` against the omnipool with that key answers (pong).

## Architecture
Host app `bin/mgd` (bash or python3 stdlib, no pip) with subcommands `build | sync | up | down | status | open | audit-local | selftest`.
State dir `$MGD_HOME` (default `~/mgd`). Ports: GUI `$MGD_GUI_PORT` (default 8851, 127.0.0.1 only).
- System disk: copy of `rootfs.raw`, grown to 4 GiB (`resize2fs`), harness + helper packages injected rootless with `debugfs -w` scripts
  (all files root:root; no sudo, no mounting). Boot uses a throw-away qcow2 overlay over it (EntityOS rule: every start is fresh).
- Data disk `$MGD_HOME/data.img` (sparse ext4, 8 GiB, label mgdata, second virtio-blk, persistent) mounted at `/home/mg` (uid 1000 user `mg`).
  Built with `fakeroot sh -c 'chown -R 1000:1000 DIR; mke2fs -d DIR ...'`. Holds: the synced `.claude` snapshot, a consistent SQLite snapshot of unified.db
  (`sqlite3.Connection.backup`, never a raw copy; the live DB stays untouched on the host), harness state, workspace.
  Why not a shared folder: WAL/mmap over virtiofs can corrupt a live SQLite file.
- Network: QEMU user-net with `restrict=on` (guest cannot reach the host or the home network directly). Internet goes through one door: the HTTP proxy 10.0.2.100:3128 (`bin/mgd-egress`, run by QEMU per connection) that only connects to public internet addresses on web/git ports (80, 443, 8080, 8443, 9418, 22, 21); loopback, LAN, Tailscale and reserved ranges are refused after DNS, every request is logged to `$MGD_HOME/egress.log`, off switch `~/.machine-god/egress/AUS`. The guest gets `HTTP(S)_PROXY` from `/etc/mgd-env` and apt from `/etc/apt/apt.conf.d/95mgd-proxy` and exactly one guest forward
  `guestfwd=tcp:10.0.2.100:8799-tcp:127.0.0.1:8799` (the omnipool). The guest reaches the omnipool at `http://10.0.2.100:8799`.
  GUI: `hostfwd=tcp:127.0.0.1:${MGD_GUI_PORT}-:8851`. The guest needs static `10.0.2.15/24`, gateway 10.0.2.2, no DNS. `ip`/iproute2 is missing in the
  guest: supply it (or `busybox`) from Debian 13 (trixie) .deb packages downloaded on the host and unpacked with `dpkg-deb -x` into the image;
  also `curl`, `jq`, `git`, `sqlite3`, `procps`, `ripgrep` if resolvable offline in the guest. The guest itself never downloads anything.
- Guest services (systemd units written into the image): `mgd-net` (static IP), `mgd-data` (mount vdb on /home/mg), `mgd-gui` (see below).
  The original `eos-agent` (jspace) stays as is.
- GUI: `mgd-gui` = Python stdlib server in the guest on 0.0.0.0:8851 (reached only via hostfwd): serves a page with a vendored xterm.js
  (npm `@xterm/xterm` + `@xterm/addon-fit`, vendored into `app/vendor/`, no CDN at runtime) and a WebSocket pty bridge (RFC 6455 implemented with stdlib)
  that runs `machine-god-core` as user `mg` with the env above. Endpoints: `GET /health` JSON `{"vm":"entityos","harness":"machine-god 0.1.3","omnibrain":true|false}`
  (omnibrain = a real `/v1/models` round trip to the omnipool succeeded), `GET /api/selftest` runs `claude -p "reply with exactly: pong"` and returns the text,
  `GET /api/config` returns counts of hooks/skills/plugins/MCP servers that the guest actually loaded plus the list of excluded local-model items.
- Desktop window: `bin/mgd open` starts the VM if needed and opens `google-chrome --app=http://127.0.0.1:$MGD_GUI_PORT --class=MGD
  --user-data-dir=$MGD_HOME/chrome`; `mgd.desktop` installed to `~/.local/share/applications/` and `~/Desktop/` (Name "Machine God (EntityOS)").
- Config port (`bin/mgd sync`): builds the snapshot in `$MGD_HOME/stage/home-mg/` from the host config list above, rewrites absolute host paths
  (`/home/immortal369` -> `/home/mg`), writes `settings.json` for the guest with hook commands that still make sense inside the guest, sets
  `ANTHROPIC_BASE_URL`/model env through the harness env, never copies vault dirs (`~/.config/frank_vault`, `~/.last-resort`, `~/.ssh`, `*.key`, `keys.env`, cookie files).
  Hooks/scripts that need a local model are EXCLUDED from the guest settings and listed with the reason in `$MGD_HOME/stage/LOCAL_MODEL_EXCLUDED.md`.
  Detection: script text or its imports/ports contain llama, gguf, ollama, llama-server, whisper, vosk, sentence-transformers/embedding server calls,
  `127.0.0.1:8199`/`8210`/`8000`/`8081`, Titan/Qwen/0.8B model loading. Hooks that only call the omnipool/free pool stay.
  Skills are copied whole (skills are text); a skill that requires a local model is flagged in the same file but kept.

## Non-goals / honest limits (state them in the final report, never hide)
- The original EntityOS VM is network-less compute-only; this VM deliberately has ONE restricted forward to the omnipool because the harness needs a model.
- Hooks that depend on host-only things (Wayland retina, phone adb, systemd user units, Chrome extension) will not work in the guest; report them, do not fake them.
- Parity "100%" is measured by `selftest`/`audit`, not claimed: report loaded vs excluded vs failed counts.
- No push, no publishing, no deleting of existing user data, no changes to host `~/.claude`, `~/mgd-stage`, the omnipool or its settings.

## Environment variables (all scripts honour them so tests can use isolated dirs)
`MGD_HOME` (default ~/mgd), `MGD_ASSETS` (default ~/mgd-stage/from-vps), `MGD_GUI_PORT` (default 8851), `MGD_OMNI_PORT` (default 8799), `MGD_KVM` (default auto: kvm if rw else tcg).

## Layout (owners, disjoint)
- `bin/mgd` + `app/` (launcher, desktop file, window, vendored xterm assets): unit APP
- `image/` (build_image.sh, debs fetch/unpack, debugfs injection, `image/check_image.sh`): unit IMAGE
- `guest/` (systemd units, `mgd-gui.py`, `mg-env`, harness launcher script placed into the image): unit GUEST
- `sync/` (`mgd-sync`, local-model detector, data disk builder): unit SYNC
- `tests/` and this file belong to the owner (Claude). Never edit them.

## Official CLI inside the VM (Immortal 2026-11-30: "build yourself in via the official CLI too")
- The official Claude Code CLI is the bundled `node_modules/@anthropic-ai/claude-agent-sdk-linux-x64/claude` (2.1.323; the host has 2.1.319). In the guest it is
  linked as `/usr/local/bin/claude` and runs as user `mg` with `HOME=/home/mg`, so it reads the synced `/home/mg/.claude` (settings, hooks, skills, CLAUDE.md, memory).
- Env for every guest process that talks to a model: `ANTHROPIC_BASE_URL=http://10.0.2.100:8799`, `ANTHROPIC_API_KEY` from `/home/mg/.secret/omni.key` (read at start, never on a command line),
  `DISABLE_TELEMETRY=1 DISABLE_AUTOUPDATER=1 CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`.
- The GUI has the terminal tab "Machine God" (`machine-god-core`) and the tab "Omni Brain": an iframe of the API-OMNI-BRAIN UI, served same-origin under `/omni/` by the GUI proxy (GET; POST only to `/omni/api/*` with the UI's own `X-Omnipool: 1` header; absolute URLs in html/js are moved under `/omni/`). The separate "Claude" terminal tab was removed (it needed an API key); `/ws?term=claude` is refused. `/api/config` and `/api/selftest` still use the official CLI.
- Auth mode (`/api/auth`, state `~/.machine-god/auth`, status-bar chip): `omni` = the terminal gets `ANTHROPIC_BASE_URL`/`ANTHROPIC_API_KEY` from the omnipool app key and the first-run wizard is skipped, so no Claude subscription or `/login` is needed (measured: clean HOME, `claude -p` answers pong); `subscription` = our env is stripped and the CLI uses its own login (without one it says "Not logged in"); `auto` (default) = omni when the key file exists and the omnibrain answered, else subscription. Applies to new or reconnected terminals.

## Later layers (NOT part of the first run; do not build them now, but do not block them)
Layer 2 cognition inside the VM: Titan-MX, regelkreis/thalamus, GRID10, RL2/emergent retrieval, all organs with their LLM backend pointed at the omnipool, the unified.db snapshot.
Layer 3 speech: the local speech mode (Qwen3-ASR + Piper, local models are an explicit exception for speech I/O only) wired to the GRID, LLM = omnipool, mic only when a human sets the flag.
The first run therefore must keep `guest/` extensible: units are listed in `guest/MANIFEST`, new files are added by listing them there.

## Interface contracts between units (parallel work depends on these exact names)
- GUEST owns `guest/**`. It provides `guest/MANIFEST`: one line per file, tab separated: `<path relative to guest/>\t<absolute path inside the guest>\t<octal mode>`. Includes the three systemd units, `mgd-gui.py`, `mg-env`, `claude` link target info, and the xterm assets copied from `app/vendor/` (listed with a path starting `../app/vendor/`).
- IMAGE owns `image/**`. `image/build_image.sh` (env MGD_HOME, MGD_ASSETS) builds `$MGD_HOME/eos/rootfs-mgd.img` from `$MGD_ASSETS/eos/rootfs.raw`, injects `$MGD_ASSETS/machine-god/0.1.3` to `/opt/machine-god` (without `node_modules` other than `@anthropic-ai`), every file listed in `guest/MANIFEST`, enables the units by symlink, injects unpacked packages from `$MGD_HOME/debs-root/` (produced by `image/fetch_debs.sh`), and prints `IMAGE_BUILT`.
- SYNC owns `sync/**`. `sync/mgd-sync` (env MGD_HOME) writes `$MGD_HOME/stage/home-mg/`, `$MGD_HOME/stage/LOCAL_MODEL_EXCLUDED.md`, builds `$MGD_HOME/data.img` and prints `SYNC_DONE`. `sync/mgd-audit-local` prints `violations: N` and exits 0 only when N is 0.
- APP owns `bin/**` and `app/**`. `bin/mgd build` = `image/fetch_debs.sh && sync/mgd-sync && image/build_image.sh`; `audit-local` = `sync/mgd-audit-local`; `up/down/status/open/selftest` implemented in `bin/mgd`; `app/vendor/` holds xterm.js assets; desktop entry installed as in this spec using the icon at `$MGD_HOME/icon/mgd.png` (do not create or change the icon).
