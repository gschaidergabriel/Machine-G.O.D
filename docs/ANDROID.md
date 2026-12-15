# Android Workstation (Machine God)

A virtual Android phone plus an app-development chat on its own page ("Android Workstation" button in the top bar).
Machine God itself stays small: nothing Android-related is installed until the user clicks **Approve and install** on that page.

## What lives where

| Part | Where | Notes |
|---|---|---|
| Bridge (host side, stdlib only) | `sync/mgd_android.py`, `sync/mgd_android_core.py` | started by `bin/mgd up` (`android_up`), stopped by `bin/mgd down` |
| Page | `guest/opt/mgd/assets/android.js`, `android.css` | button + subpage + global device popups; referenced from `mgd-gui.py` |
| Agent CLI (in the VM) | `guest/opt/mgd/bin/mgd-android` | prints one JSON value; used by the chat agent |
| Links manifest | `host/android/links.json` | latest JDK / cmdline-tools / Gradle / AGP with checksums |
| Links updater | `tools/update_android_links.py` | `--selftest`, `--offline DIR`; fail-safe (writes nothing if any source fails) |
| Registered apps | `host/android/apps.json` | `frankenstein` -> package `dev.omega.home` (assumed; best match found) |
| Heavy files | `~/Android/` (JDK, SDK, Gradle, projects, state) | outside the repo and the VM image |
| State and world-model ledger | `~/.mgd/android/` (`welt.jsonl`, `sessions.json`, `install.json`) | append-only ledger |

The emulator needs KVM, so it runs on the **host**. The VM reaches the bridge through qemu guestfwd `10.0.2.100:8874`.

## Ports and trust

- **User port 8877**: the page in the user's browser. Full control, including `/android/approve` and prompt dismissal.
- **Agent port 8874**: the in-VM agent. No approve, no prompt answers, no forced phone start. `tests/android_live.sh` proves approve is refused here.
- Both listen on 127.0.0.1 only. Host header allowlist (DNS rebinding), POST needs `X-MGD: 1`, Origin must be the GUI (`MGD_GUI_PORT`, default 8861).
- Switches: `MGD_ANDROID_PORT`, `MGD_ANDROID_AGENT_PORT`, `MGD_ANDROID_NO_WELT_DB=1` (ledger only, no DB write), `MGD_ANDROID_LINKS` (alternate manifest).

## Lazy install

`/android/approve` (user port only) starts an idempotent installer: JDK, cmdline-tools, SDK packages (licenses accepted because the approval text says so),
AVD, Gradle. Every download is checksum-verified, disk space is checked first (need x 1.5), it resumes after errors, and progress is streamed as events
that the page shows as Frankenstein messages in the chat bubble.

## Phone behaves like a real phone

Quickboot snapshots are used; the bridge never wipes data and never starts the emulator with `-no-snapshot-save`. Apps and data survive Stop/Start.
Sessions: each has a project folder under `~/Android/projects/<id>` and either shares the main phone or gets its own AVD clone. Sessions are only created or selected, never deleted.
The bridge refuses to start the emulator when memory is short (MemAvailable < 3 GB or swap > 80 % used) unless forced from the user port.

## Plugging in a real phone

The bridge scans USB and `adb devices` every 3 s:
- adb state `device`: Developer mode is already on, **no question**; a "Phone connected" popup offers *Install Frankenstein app*.
- `unauthorized`: USB debugging is on; hint to tap Allow.
- phone in USB but unseen by adb and its vid:pid was never seen before: popup **"Enable Developer mode?"** with the four steps.
- vid:pid known from earlier: only a hint about USB mode/cable. `no permissions`: udev hint (needs sudo; only the user can do that).
- Emulators are ignored; dismissed prompts stay dismissed until unplug.

Limit: Android reveals Developer mode only through adb, so "already enabled" can be detected only when adb sees the device.

## World model

Every device event (connect/disconnect/state), action (install, run, build, session, phone start/stop, links update) and geo fix is appended to the ledger
`~/.mgd/android/welt.jsonl` and summarised (devices, geo per device, last 20 actions) into the MGD `durable_memory` row `f1-android-welt` through `mgd_dbclient`
(spooled if the VM is away). Geo comes from `dumpsys location` (gps > fused > network) every 300 s for physical phones, and from `set_geo` for the emulator.
Unverified: the real write into a running VM's database (unit tests use a fake sink).

## Automatic link updates

The bridge refreshes `links.json` itself when it is older than 7 days (checked every 6 h, never during an install). The agent can force it with `mgd-android links-update`.
A failed update leaves the old file untouched.

## Rollback

`git revert` the feat/mgd-android commits, or just remove `android_up`/`android_down` calls in `bin/mgd`. `~/Android/` can be deleted by the user at any time
(only the user may delete real data; I never do).

## Known limits

- First emulator boot of the system image was never completed on this machine (load); gate A9 (install and persistence evidence) is open.
- "Frankenstein app" = the OMEGA phone app `dev.omega.home` (APK candidates in `apps.json`); change `apps.json` if another app is meant.
- Deploying into the VM needs a VM restart (guest files + guestfwd), the user's call.

## Reuse of existing data (2026-12-15)
The workbench never downloads or creates what is already on the machine. SDK, JDK and Gradle live in `~/Android` (`MGD_ANDROID_ROOT`), virtual phones in `~/.android/avd` (`ANDROID_AVD_HOME`). If the configured phone (`mgd_phone`) is missing but another AVD uses the same system image, that one is adopted (`Workstation.avd_name()`), also for the stored "Main phone" session. A real install on a fresh machine fills the same two places, so both cases look identical.
