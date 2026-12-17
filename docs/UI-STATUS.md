# GUI status (2026-12-05, ui/stick-redesign, owner: ui-perfect session)

Local commits only, nothing pushed. Deploy: `python3 image/patch_image.py ...` into `~/mgd/eos/rootfs-mgd.img` (rollback dirs under `~/mgd/backups/patch-*`).

## What works (each verified by a real screenshot in the in-app browser, 2026-12-05)
- **Layout**: hero banner with moving background, logo glow, sweeping title; steel tab bar; HUD side panel. Screenshots taken at 1440, 1024, 768 and 390 px; no horizontal page overflow at any of them (`scrollWidth == innerWidth`). At 768 the bar wraps to two rows and the connections panel is a drawer; at 390 only the tabs and Reconnect remain.
- **Window**: `bin/mgd open` (desktop launcher) starts the app window at 1624x948 outer = exactly a 1600x900 (16:9) page area, measured in a real Chrome app window; `--window-size` beats a saved size (tested 1200x700 -> 1176x652 viewport). Override with `MGD_WINDOW=W,H`. A window that is already open keeps its size until it is closed and reopened.
- **Console**: 16:9 frame, quick-start chips (Analyze code, Isolate a bug, Review architecture, /help, /model; hide button), welcome cards from the guest CLI.
- **Buttons**: brushed-steel look (`assets/metal.css`) with specular sweep, press animation, red ripple and soft click (`assets/fx.js`, switch in Settings); `animations.css` classes `tab-underline`, `card-hud`, `toggle-orb` applied.
- **Consciousness Stream**: bubble cards per kind, relative times, copy, show-more; `role=log aria-live=polite`.
- **OmniSearch tab** (replaces the old Browser tab): `assets/omnisearch.html` + `mgd_omnisearch.py` + `GET /api/search?q=`. The guest has no DNS, so the GUI asks the host bridge (`10.0.2.100:8865/search`, header `X-MGD: 1`, no Origin) which runs ddg, wikipedia, ahmia, brave, google in parallel with a hard deadline, merges by canonical URL (tracking params stripped), ranks multi-engine hits first, flags `.onion` (text only, never opened). Live test: "machine learning" returned 17 merged results, ddg 10, wikipedia 8; brave and google show "API key missing" (put keys in `~/.machine-god/search-keys.json` as `{"brave": "...", "google": "..."}` plus `GOOGLE_CSE_CX`, or the env vars).
- **My Chrome** button (bar): `POST 8865/chrome/open` opens the owner's own Chrome window (default profile, http(s) only). The injected **Chrome** tab (live view of the agent's Chrome) is unchanged.
- **Voice**: header knob (live voice, `POST /voice/live`, shows "backend not installed yet" while the host answers 501), header switch "Voice allowed / blocked" (flag `~/mgd/voice_blocked`, toggled and read back live from the page, state shown even when idle), Settings section "Voice and sound" with block, "Speak directly when a popup appears" (flag `popup_speak`) and UI sounds.
- **Popup** (`mgd_popup.py`, `mgd_browser.py`): soft plop, animated bubble, embedded chat; `tests/popup_check.py` prints POPUP-PASS.
- **Accessibility**: `prefers-reduced-motion` blocks in every new CSS part, tabs are `role=tab` with `tabindex`, Enter/Space/Arrow keys, 2 px focus ring, `<html lang="en">`, no external src/href (checked on the served page), page 87 KB.
- **Checks**: `tests/ui_check.py` UI-CHECK-PASS (includes `node --check` of the inline script), `tests/omnisearch_check.py` OMNISEARCH-PASS, `tests/popup_check.py` POPUP-PASS, `test_mgd_browser.py` and `test_mgd_minibrowser.py` pass.

## Pixel/terminal pass (2026-12-06, owner request: remove the skull banner, everything back to pixel/terminal style)
- **Removed**: hero banner image, skull logo, ember canvas and the particle script from the page (assets stay on disk, `ui_check` still lists them).
- **Header**: one 46 px title bar `>_ FRANKENSTEIN` in the pixel font (Pixelify Sans, OFL, `assets/PixelifySans-Medium.ttf`, 51 KB, license file next to it) with a hard red shadow and square status LED. Tab bar 46 px, flat, 3 px red underline on the active tab.
- **Everything else** (`assets/pixel.css`, loaded last, one link switch): square corners everywhere, flat black panels with a 2 px frame and a faint 4 px scanline dither, buttons = flat fill + 2 px stepped bevel (red variant for Reconnect/Search/Send), hover = red frame, press = 2 px sink, dashed red focus ring, disabled = dimmed; square LED switch and knob (blinks in steps when live voice is on), pixel scrollbars. `metal.css` and `material.css` are still loaded but overridden; delete the `pixel.css` link in `mgd-gui.py` to get the metal/stone look back.
- Popup and OmniSearch page use the same file (popup inlines it without the font-face, so the popup keeps the monospace font).
- Verified by screenshots at 1280, 768 (bar height 92, no overlap), 390 (title 10..134 px, no overlap, `scrollWidth == innerWidth`), Settings tab, live OmniSearch, popup static render. Checks: UI-CHECK-PASS, POPUP-PASS, OMNISEARCH-PASS, 12 pytest.
- Not verified: the pixel font inside the already-open desktop window until it is reloaded; hover/press of the new buttons only by CSS rules (computed styles not re-measured); Stream and Free API tabs not re-screenshotted. Seen, not mine: the guest console shows "Authentication required: Claude Login" and model `claude-sonnet...` instead of omnipool-smallh (guest settings changed by something else).

## Material pass: metal buttons + black stone (2026-12-05, verified by screenshots at 1440/1024/390 and live OmniSearch at 1024)
- **Buttons** (`assets/metal.css`, generated procedural textures, no external src): brushed gunmetal face (200x64 px seamless feTurbulence tile, fixed scale), CSS bevel, engraved light label, red anodised variant (Reconnect, Search, Send), 100 ms-class hover lift with red rim, specular highlight that follows the pointer (`--hx/--hy` from `assets/fx.js`, soft-light under the label), 90 ms press with 2 px downward move and red ripple, 2 px red focus ring, disabled = grey, no motion. Round steel knobs (`.knob`), LED switch (`#vb`, red lamp when on). All native `<button>`. `prefers-reduced-motion` = static state changes, no ripple, no moving highlight.
- **Label contrast** measured on real screenshots (luminance ratio, 97th percentile text vs median face): rest 9.9-13.3, hover on label 9.8-13.1, pressed 9.8-10.6, red button 9.8; disabled My Chrome 2.4 on purpose.
- **Black stone / gunmetal** (`assets/material.css`, 256 px seamless basalt tile with faint veins): panels, stream bubbles, cards, side panel, chat, OmniSearch result cards; cut corners top-right/bottom-left; brushed bar and tab strip; scanline overlay only on the console frame. The xterm surface stays flat dark (no texture under the text).
- **Popup** (`mgd_popup.py`) inlines `metal.css` (host bridge serves no /assets) plus its own stone rules and a pointer-highlight script; `popup_check.py` POPUP-PASS. **OmniSearch page** links `/assets/metal.css`, `material.css`, `fx.js`; `omnisearch_check.py` OMNISEARCH-PASS.
- **Figma not used**: the Figma MCP needs the owner's own sign-in (`/mcp` -> figma -> Authenticate; Starter plan = about 20 tool calls per month). With it a "Metal Button" component set (default/hover/pressed/disabled, separate focus ring, short and long label) with a Smart Animate prototype could be exported as design context; everything here was built in code instead.
- Not verified: hover/press on the popup buttons in the live host bridge (popup was checked as a static render over http on localhost), side-by-side with the README image only by eye (`/tmp/ref/fi.png`), Safari/Firefox rendering (only the in-app Chromium).

## Open / not verified
- Live voice itself: only the switches and the stub path are wired; no audio ran. `/voice/popup-speak` only sets the flag, speaking on a popup needs the voice backend (docs/VOICE-STATUS.md section 6).
- The popup chat end to end against a real model (`/api/chat/send`) was not exercised, only token/origin checks and unit tests.
- My Chrome button was not clicked (it opens a real window); the route is unit-tested only.
- ahmia returns 0 hits (HTML format or token requirement not investigated); brave and google need keys.
- Console errors "Connection failed: Bridge did not complete initialization" appeared once right after a VM restart and cleared on reload; the guest CLI "Hook SessionStart failed" warning seen once at 768 px is in the guest harness, not in the GUI.
- `tests/omni_theme_check.py` needs the Omni server on the host and was not running.
- Tab strip at 1024 and below scrolls (fade mask marks the edge); the "hide" button of the quick-start row overlaps the last chip slightly.
- Not done from UI-STUDIE: Stop/Retry/Edit on console turns, stream kind filters and unread counter, toasts with undo.

## Stream filters + unread badge (2026-12-06)
- Consciousness Stream: category chips with counts, text filter, "N of M shown", empty-state line.
- Tab badge (pixel style) counts new thoughts while another tab is open; polled every 30 s, last-seen id in localStorage `mg.stream.seen`, cleared on opening the tab.
- Measured in the 1280x720 pane: chip filter 200 -> 33 lines, no-match message, badge 99+ and clear, no horizontal overflow. Not measured: 390 px layout of the chip row, toasts/undo (not built).
- Deploy: `tools/deploy-gui.sh` (ui_check, image patch, restart, bridge restart; prints rollback dir).
