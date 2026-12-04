# GUI status (2026-12-05, ui/stick-redesign, owner: ui-perfect session)

Local commits only, nothing pushed. Deploy: `python3 image/patch_image.py ...` into `~/mgd/eos/rootfs-mgd.img` (rollback dirs under `~/mgd/backups/patch-*`).

## What works (each verified by a real screenshot in the in-app browser, 2026-12-05)
- **Layout**: hero banner with moving background, logo glow, sweeping title; steel tab bar; HUD side panel. Screenshots taken at 1440, 1024, 768 and 390 px; no horizontal page overflow at any of them (`scrollWidth == innerWidth`). At 768 the bar wraps to two rows and the connections panel is a drawer; at 390 only the tabs and Reconnect remain.
- **Console**: 16:9 frame, quick-start chips (Analyze code, Isolate a bug, Review architecture, /help, /model; hide button), welcome cards from the guest CLI.
- **Buttons**: brushed-steel look (`assets/metal.css`) with specular sweep, press animation, red ripple and soft click (`assets/fx.js`, switch in Settings); `animations.css` classes `tab-underline`, `card-hud`, `toggle-orb` applied.
- **Consciousness Stream**: bubble cards per kind, relative times, copy, show-more; `role=log aria-live=polite`.
- **OmniSearch tab** (replaces the old Browser tab): `assets/omnisearch.html` + `mgd_omnisearch.py` + `GET /api/search?q=`. The guest has no DNS, so the GUI asks the host bridge (`10.0.2.100:8865/search`, header `X-MGD: 1`, no Origin) which runs ddg, wikipedia, ahmia, brave, google in parallel with a hard deadline, merges by canonical URL (tracking params stripped), ranks multi-engine hits first, flags `.onion` (text only, never opened). Live test: "machine learning" returned 17 merged results, ddg 10, wikipedia 8; brave and google show "API key missing" (put keys in `~/.machine-god/search-keys.json` as `{"brave": "...", "google": "..."}` plus `GOOGLE_CSE_CX`, or the env vars).
- **My Chrome** button (bar): `POST 8865/chrome/open` opens the owner's own Chrome window (default profile, http(s) only). The injected **Chrome** tab (live view of the agent's Chrome) is unchanged.
- **Voice**: header knob (live voice, `POST /voice/live`, shows "backend not installed yet" while the host answers 501), header switch "Voice allowed / blocked" (flag `~/mgd/voice_blocked`, toggled and read back live from the page, state shown even when idle), Settings section "Voice and sound" with block, "Speak directly when a popup appears" (flag `popup_speak`) and UI sounds.
- **Popup** (`mgd_popup.py`, `mgd_browser.py`): soft plop, animated bubble, embedded chat; `tests/popup_check.py` prints POPUP-PASS.
- **Accessibility**: `prefers-reduced-motion` blocks in every new CSS part, tabs are `role=tab` with `tabindex`, Enter/Space/Arrow keys, 2 px focus ring, `<html lang="en">`, no external src/href (checked on the served page), page 87 KB.
- **Checks**: `tests/ui_check.py` UI-CHECK-PASS (includes `node --check` of the inline script), `tests/omnisearch_check.py` OMNISEARCH-PASS, `tests/popup_check.py` POPUP-PASS, `test_mgd_browser.py` and `test_mgd_minibrowser.py` pass.

## Open / not verified
- Live voice itself: only the switches and the stub path are wired; no audio ran. `/voice/popup-speak` only sets the flag, speaking on a popup needs the voice backend (docs/VOICE-STATUS.md section 6).
- The popup chat end to end against a real model (`/api/chat/send`) was not exercised, only token/origin checks and unit tests.
- My Chrome button was not clicked (it opens a real window); the route is unit-tested only.
- ahmia returns 0 hits (HTML format or token requirement not investigated); brave and google need keys.
- Console errors "Connection failed: Bridge did not complete initialization" appeared once right after a VM restart and cleared on reload; the guest CLI "Hook SessionStart failed" warning seen once at 768 px is in the guest harness, not in the GUI.
- `tests/omni_theme_check.py` needs the Omni server on the host and was not running.
- Tab strip at 1024 and below scrolls (fade mask marks the edge); the "hide" button of the quick-start row overlaps the last chip slightly.
- Not done from UI-STUDIE: Stop/Retry/Edit on console turns, stream kind filters and unread counter, toasts with undo.
