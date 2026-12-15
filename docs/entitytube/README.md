# EntityTube

EntityTube is the video app of Machine God. It is a YouTube-style viewer that runs on the host and shows up
inside the Machine God GUI as the **EntityTube** tab (or standalone in any browser at `http://entitytube.localhost:8872`).
It has no ads and no account. It pulls videos from several open sources, remembers what you watch and builds a
taste profile on your machine only.

![EntityTube start page: structured shelves (Quick watches, one shelf per source), topic chips, collapsible sidebar](screenshots/home.png)

## What it does

- **Structured start page.** Topic chips (Music, Gaming, Science, News, Technology, Documentary), a "Quick watches"
  shelf (under 5 minutes) and one shelf per source. Each shelf shows 10 cards; "Show more" expands it to a grid.
- **Sources.** PeerTube, Dailymotion, Bilibili and YouTube (through `yt-dlp`). Sources can be switched in Settings.
- **Embedded watch page.** Videos open in the page like on YouTube: player, title, channel, description and a list of
  related videos beside it. It also has a "Play in VLC" button for a native player.
- **Hover preview.** Rest the pointer on a card for 350 ms and a muted preview plays (one at a time, 12 s cap).
  Hovering never writes anything to your history.
- **Remembers you.** Volume, speed, subtitles and autoplay are kept; a video resumes where you stopped; going back
  returns to your scroll position; double-click toggles fullscreen.
- **Mini-player.** Leave a playing video and it continues in a small player. `Expand` brings it back.
- **Shortcuts.** `?` shows the cheat sheet: `/` search, `j`/`k` move, `Enter` open, `Space`/`k` play, `←`/`→` seek,
  `f` fullscreen, `t` theater, `m` mute, `i` mini-player, `b` sidebar.
- **Comfort settings.** Collapsible sidebar, three card densities, preview and glow switches, theater mode.
- **18 languages, RTL included.** en de fr es it pt nl pl ru uk tr ar he fa hi ja ko zh. The UI language also steers
  which videos the home page and search ask for (`?lang=`).
- **Design.** Black, gray, white and blood red. No external URLs, fonts or CDNs, vanilla JS and CSS only.
  `prefers-reduced-motion` is respected.

| Watch page | Mobile |
|---|---|
| ![Watch page with embedded player and related videos](screenshots/watch.png) | ![Start page on a phone-sized screen](screenshots/mobile.png) |

*Screenshots were taken from a headless Chrome against the running service on 2026-12-15. Titles and thumbnails
come from the live sources and change.*

## Layout

```
guest/opt/mgd/mgd_tube*.py        host service (port 8872), sources, store, UI server
guest/opt/mgd/assets/tube*        UI: tube.css, tube_ux.css, tube_*.js (vanilla, no CDN)
guest/opt/mgd/test_mgd_tube*.py   tests
tools/tube_smoke.sh               read-only live smoke test
tools/mgd-tube.service            systemd user unit
tools/deploy-gui.sh               ships the GUI files into the VM image
```

The service is plain Python 3 (standard library) plus `yt-dlp`. `mgd_tube_ui.py` serves the single page and
concatenates the assets. `mgd_tube_sources.py` fetches and normalizes the sources; `mgd_tube_store.py` keeps history,
playlists, subscriptions and the local taste profile.

## Run

```bash
MGD_TUBE_PORT=8872 MGD_TUBE_YTDLP=$HOME/.local/share/mgd-ytdlp/bin/yt-dlp python3 guest/opt/mgd/mgd_tube.py
```

Then open `http://entitytube.localhost:8872/`. To keep it running, install `tools/mgd-tube.service` as a systemd user unit.

## Test

```bash
cd guest/opt/mgd && python3 -m pytest -q test_mgd_tube*.py     # needs node for the asset checks
bash tools/tube_smoke.sh                                         # read-only checks against the running service
```

Measured on 2026-12-15: the live smoke test finished with `TUBE_SMOKE_OK` (all 18 languages, search, recs, video,
thumbnail, stream range 206, reads leave history unchanged).

## Known limits

- The first cold load of the start page takes about 15 s, because the sources are fetched over the network.
- Some thumbnails and a few streams return 404/403 from their source.
- The "Autoplay" label is English only.
- Language change inside the Machine God GUI tab is not yet verified (the tab is an iframe with its own storage).
- Python-to-Rust conversion was tried (depyler): the pure functions run about 2.6x faster, but the module does not
  convert cleanly and the latency is network-bound, so the service stays Python.
