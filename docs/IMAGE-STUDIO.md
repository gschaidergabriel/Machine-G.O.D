# AI image studio (Machine God)

A small "AI Photoshop" inside the Machine God GUI. You mark what you want changed with a brush, say what you want in a side chat, and Machine God has ChatGPT do it in the background. Only the key functions exist: brush / eraser / rectangle, undo / redo, zoom / pan, before/after compare, version history, download.

> **About the screenshots.** They show the real `studio.js` / `studio.css` running against a **mock API** with drawn sample images (no ChatGPT call, no account, no key). They are produced by `tools/make_studio_screenshots.py`. A real ChatGPT image has never been generated through this code on the dev machine: the host `bild` studio was not installed there (see [Status](#status-and-honest-limits)).

## What it can do

| | |
|---|---|
| **Create** | An empty studio plus a prompt creates a new image (`Create`). |
| **Edit** | Open an image (button, drag and drop, file picker, paste, or "Open in Studio" from the media lightbox), paint the area, describe the change, `Apply`. |
| **Mask tools** | Brush, eraser, rectangle, hand; size slider; 40-step undo / redo; clear mask. |
| **View** | Zoom / pan, fit, 100 %, before/after compare slider. |
| **History** | Every result is a version in a strip; click one to go back. Download any version. |
| **Timer** | While a job runs the chat and tools are locked and a timer plus countdown shows the expected time left. The countdown is the median of the last 10 real runs (default 70 s generate, 80 s edit, 60 s research). |
| **Research** | `mgd-research "question"` asks ChatGPT for a read-only research answer; it lands in the media drawer as a `.md` file. |
| **Console drops** | Drop **any** file on the console chat: it is uploaded to `~/.mgd/uploads` and its path is typed into the prompt (never sent with Enter), so you can then say what to do with it. Images also appear in the media drawer. |

## Screenshots

**1. The studio, an image opened.** Tools on the left, canvas in the middle, version strip on top, side chat on the right.

![studio open](img/studio-1-open.png)

**2. Mark what to change.** The red area is the mask; the circle is the brush.

![mask painted](img/studio-2-mask.png)

**3. While ChatGPT works.** Chat and tools are locked, the timer counts up and "about … left" counts down. Close the studio and a small pill keeps showing the job.

![timer and lock](img/studio-3-timer-locked.png)

**4. Result as a new version, compared with the original.**

![result and compare](img/studio-4-result-compare.png)

## How it works

```
 you (side chat, brush)                       Machine God GUI (VM)               host (your PC)
 ─────────────────────        ┌──────────────────────────────────────┐   ┌─────────────────────────────┐
 mask + "remove the house" ─► │ studio.js → /api/image/edit          │   │ mgd_browser.py  (bridge)    │
                              │ mgd_image.py: one job, stores result │──►│  mgd_imagehost.py           │
                              │ ~/.mgd/studio (versions, durations)  │   │   bild / chatgpt-task       │──► ChatGPT
 timer, version strip      ◄─ │ poll /api/image/job/<id> every 3 s   │◄──│   audit, 1 job at a time    │    (your account)
                              └──────────────────────────────────────┘   └─────────────────────────────┘
                               guest has no internet and never sees the studio key or the login
```

1. **Mask → regions.** The mask is a canvas. On `Apply` it is downsampled to 64×64, flood-filled (8-connected) and merged into at most **6 percentage rectangles** (`x%,y%,w%,h%`). The studio CLI takes regions, not pixel masks, so the mask is approximated by bounding boxes. With no mask, the whole image is edited (`--general`).
2. **Guest → bridge.** `mgd_image.py` forwards the job through the existing host bridge (`http://10.0.2.100:8865`, header `X-MGD: 1`). The bridge is the only place that runs `bild` (generate / edit) and `chatgpt-task` (research). The guest never gets the studio key and has no direct route to ChatGPT.
3. **One job, no retries.** The host runs a single job at a time (a second request gets HTTP 429 `busy`). There is no queue, no batching and no automatic retry: every job is a real message in your ChatGPT account. Jobs are audited (kind, sizes, sha8 of the prompt, first 80 characters, outcome) in `browser-audit.jsonl`.
4. **Result stored once.** On completion the guest stores the image once through `mgd_media.add()`, so it shows up in the console media drawer, and records a project version plus the duration for the next countdown.
5. **Honest errors.** The text of the failure is shown, never swallowed: not logged in (log in yourself in the GUI Browser tab), limit reached, ChatGPT answered with text instead of an image (exit 2, its text is shown), timeout (exit 3: the job may still finish inside the studio, check before asking again), studio not installed (503). The prompt stays in the box so you resend deliberately.

### For the model inside the VM

```bash
mgd-image generate "a quiet hill at dusk"   # prints the media file path; exit 3 = still running, do NOT start it again
mgd-research "what changed in X?"           # prints the answer text
```

Both post to the local GUI API and poll; they are documented for the model in `sync/guest-CLAUDE.md`.

## Files

| Path | Role |
|---|---|
| `guest/opt/mgd/assets/studio.js`, `studio.css` | Viewer, tools, side chat, timer, console drops (vanilla JS, no external requests, palette black / gray / white / blood red) |
| `guest/opt/mgd/mgd_image.py` | Guest API: jobs, ETA, versions, uploads (`/api/image/*`, `/api/upload`, `/api/research`) |
| `guest/opt/mgd/mgd_imagehost.py` | Host side inside the bridge: runs `bild` / `chatgpt-task`, single-job slot, audit |
| `guest/opt/mgd/bin/mgd-image`, `mgd-research` | CLIs for the model |
| `guest/opt/mgd/test_mgd_image.py` | pytest with a fake `bild` |
| `tools/make_studio_screenshots.py` | Regenerates `docs/img/studio-*.png` (mock API + headless Chrome) |
| `docs/IMAGE-STUDIO-SPEC.md` | The UI spec the viewer was built from |

## Test, deploy, regenerate screenshots

```bash
python3 -m pytest -q guest/opt/mgd/test_mgd_image.py   # backend with a fake bild
python3 tests/ui_check.py                              # prints UI-CHECK-PASS
bash tools/deploy-gui.sh                               # restarts the VM and the console sessions
python3 tools/make_studio_screenshots.py               # needs google-chrome and Pillow
```

Host requirements: `bild` (or `~/omega-browser/studio/bild.py`) for generate / edit, `chatgpt-task` for research, a running `mgd-bridge.service` with the current `mgd_browser.py` and `mgd_imagehost.py`. `GET /api/image/status` reports `bridge`, `studio`, `research` and `busy`.

## Status and honest limits

- **Not exercised against real ChatGPT.** Generate / edit / research were tested with a fake `bild` and a mock API, not with a real ChatGPT message (each one spends the owner's quota). The `bild` CLI output format (`--json`, `upload`, `--region`) is assumed from its skill description.
- **`bild` was missing** on the dev host, so `/api/image/status` reports `studio: false` there and generate / edit return "not installed".
- **The mask is lossy.** At most 6 bounding rectangles are sent, not the exact brush shape, and the mask image itself is not sent.
- **The side chat is not an LLM interpreter.** Your text goes straight to the studio as the instruction (optionally with the marked regions).
- Chat composer bug found while writing these screenshots: an earlier stylesheet hid the input on desktop. It is fixed and `tests/ui_check.py` now fails if CSS hides the composer.

## Logins: move your browser accounts into Machine God

The **Logins** button (next to Studio) copies the login cookies of the sites you tick from one of YOUR Chrome profiles into Machine God's own Chrome (`~/mgd/chrome-agent`). After that, ChatGPT (and anything else you ticked) is signed in there, the Machine God browser extension runs in that Chrome, and Machine God sets itself up: it starts its Chrome, loads the extension, checks ChatGPT's login by page text, and reports the Codex bridge (`codex`, `chatgpt-task`, `pcbridge-gate`, `pcbridge-remote`); if the Codex CLI is present the Codex bridge switch is turned on.

Safety, all enforced on the host (`mgd_cookies.py`), not in the GUI:
- Cookie values are never read, returned or logged. Encrypted rows are copied inside SQLite; the audit line holds profile, domain names and counts.
- Only ticked domains are copied. Passwords and history are never touched.
- A native desktop dialog must be answered Yes by a human. No display, no answer or No means 403 and nothing is copied, so nothing inside the VM can start a transfer.
- Machine God's Chrome is stopped for the copy; the old Cookies file is saved as `Cookies.bak-<time>` and the transfer merges.

Not verified: copying real Chrome-encrypted (v11) cookies, which assumes both profiles share the same OS keyring key.

## Multimedia: any resolution, video from frames

The studio is now the **Multimedia studio**: the same viewer, plus an *Output size* picker, *Export size* and *Video*.

![Export at Full HD](img/studio-5-export-size.png)

*Export v0 at Full HD: no ChatGPT message, ffmpeg on the host resamples the version to exactly 1920x1080. The studio tells you when the result is larger than ChatGPT's native size ("upscaled: sharper edges, no new detail").*

**Any resolution.** Pick a preset (HD, Full HD, 2K, 4K, square, portrait/story, banner) or a custom width and height, and choose *fill (crop edges)* or *fit (black bars)*. The size applies to everything: a new image or an edit (ChatGPT makes it at its native size, then the host resamples to exactly your size) and *Export size* on any existing version. Images are limited to 8192 px per side, sides are rounded to even numbers.

![Video panel](img/studio-6-video-panel.png)

*The Video panel: tick the versions to use as frames, set seconds per frame, fps and motion, then Make video. The size comes from Output size (Full HD if you left it on Native).*

**Video.** There is no AI video generator in this stack, and the studio does not pretend there is. A video is built from still frames, which are your versions (made by ChatGPT or opened from disk), with a slow Ken Burns zoom and crossfades, encoded by ffmpeg on the host as H.264 MP4 at exactly the chosen size, up to 3840x2160, 12 frames, 60 s in total, 48 MB. The result lands in the Media drawer (which now plays video) and in a player inside the studio.

How it runs: `POST /api/image/resize` and `/api/image/video` in the guest, which forward to the bridge (`mgd_imagehost.py`, same one-job-at-a-time slot and audit as image jobs) and run `mgd_mediahost.py` on the host. Neither sends a ChatGPT message.

Measured here: exact sizes for 1500x500, 600x1000 and 4000x2000; a two-frame 480x270 clip is H.264 with the right size and duration; the MP4 plays in a real browser (1280x720, 4.6 s). Not measured: a 4K, 60 s job (it will be slow on a loaded host, the job timeout is 15 minutes), and a full run through the real VM and bridge, which needs a deploy.
