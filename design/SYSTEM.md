# Machine God UI "AWAKENING" – Design System (owner: Claude, coordinator)

Goal: maximum wow, lighter, bigger type, modern, convenient. Implementation by Sonnet agents against this spec.

## 1. Look
- REVISED 2026-12-15 (Gabriel: "too light; rather dark, only lighter than black, with intense gradients"). DEFAULT = DARK "aurora obsidian": never pure black. Page base `#15131f` -> `#1d1730` (deep indigo charcoal), over it an INTENSE mesh gradient: 4 large blurred blobs violet `#7a4dff`, magenta `#ff2e88`, crimson `#ff4d5e`, cyan `#22d3ff` at 38-55% opacity, slow drift 40 s, plus a faint film-grain/noise overlay (3% opacity, static data-URI) so the gradients do not band.
- Surfaces: dark glass `rgba(255,255,255,.07)` + `backdrop-filter: blur(22px) saturate(1.5)`, 1 px border `rgba(255,255,255,.13)`, gradient hairline on focus/hover (`conic-gradient` violet->magenta->cyan), outer shadow `0 24px 60px -20px rgba(0,0,0,.6)` + coloured glow `0 0 40px -12px rgba(122,77,255,.45)`, radius 20 px.
- Ink `#f3f1fb`, muted `#a8a3c2` (contrast >= 4.5:1 on the surfaces). Accent gradient `linear-gradient(135deg,#7a4dff 0%,#ff2e88 55%,#ff8a3d 100%)`; headings and key buttons use gradient fills/text. Success `#2fe0a0`, warn `#ffb547`, danger `#ff4d5e`.
- Optional lighter theme behind the toggle only (dusk: base `#2a2540`, same gradients); it is NOT the default and `prefers-color-scheme` is ignored. No white/near-white theme.
- Type: base 17 px (was ~13), line-height 1.55; chat text 18 px; h1 40/44, h2 28/34, labels 14 px caps +.06em. Font stack: `"Inter var","Inter","SF Pro Display",system-ui,"Segoe UI",sans-serif`; headings weight 700-800 with `letter-spacing:-.02em`; mono `"JetBrains Mono","Fira Code",ui-monospace`. Use bundled woff2 if present, else system stack (guest may be offline).
- All tokens are CSS custom properties in one `:root` block (`--bg --ink --muted --accent-a --accent-b --glass --radius --ease-spring`), no hard-coded colours elsewhere.

## 2. Intro (<= 8 s, skippable by click/Esc, `prefers-reduced-motion` => 0.4 s fade)
t=0.0  full black. A single red-violet heartbeat glow pulses (2 beats).
t=1.2  monster silhouette (assets/monster-silhouette.png) fades in, eyes ignite (CSS filter + radial glow), slight camera shake grows.
t=2.6  screen-crack.png slams in with a flash; canvas draws radial cracks (fallback if PNG missing).
t=3.0  glass shatters: 60-90 shards (canvas/WebGL, own physics: gravity, spin, parallax by depth), monster-burst.png scales 0.4 -> 1.6 and passes the camera.
t=3.2  the UI panels (sidebar, header, chat, composer) are "thrown" from the burst centre to their slots with spring easing (stagger 70 ms, overshoot, tiny rotation settling).
t=3.0-8.0 physically-based smoke: curl-noise advected particle field on canvas (>=2000 particles, additive+alpha, sprites smoke-puff-1..3), buoyancy + drag + turbulence, density decays exponentially; starts opaque black, thins out and reveals the UI by t=8 s. Pointer movement pushes the smoke (velocity impulse).
After intro: smoke canvas removed (no idle cost).

## 3. Layout
- Top banner (brand strip with emblem + animated gradient title "MACHINE G.O.D."): stays after intro, then collapses to a slim 44 px bar at the latest after 30 s (earlier on first user message). Collapse = height/opacity spring, never reappears unless clicked on the emblem.
- Left rail (72 px icons, expands to 280 px on hover/pin): Chat, Files, Image Studio, Devices, Brain/Organs, Terminal, Settings. Large 3D-glass icons (assets/icon-*.png, SVG fallback), tooltip with shortcut.
- Centre: chat thread, max-width 880 px, bubbles with big type, avatar sigil, streaming text with soft caret, code blocks with copy button, message actions on hover.
- Composer ("bubble to write in") FIXED AT THE BOTTOM, floating pill like Claude's interface: width min(880px, 100% - 32px), radius 28 px, glass, grows to 8 lines, attach button, mic/voice, model chip, big gradient send button that morphs (arrow -> stop spinner while streaming). Enter send, Shift+Enter newline, `/` focuses it from anywhere.
- Right drawer (slide-in, 420 px): viewer/cards/console output, resizable, Esc closes.
- Command palette `Ctrl/Cmd+K`: fuzzy search over sessions, files, actions, settings, with recent items and hints. This is THE convenience feature: everything reachable in 2 keystrokes.

## 4. Motion language
- Easing: spring `cubic-bezier(.2,.9,.25,1.15)` (<=320 ms), emphasised decel `cubic-bezier(.05,.7,.1,1)`.
- Buttons: magnetic hover (follow cursor 6 px), press scale .96, ripple + glow bloom, gradient shifts on hover, loading state morphs into spinner without width jump.
- Messages enter with 12 px rise + blur(6px)->0; list uses FLIP reordering.
- Idle ambient: gradient blobs drift, emblem breathes (4 s), nothing >4 % CPU idle (use `requestAnimationFrame` only while visible, pause on `document.hidden`).
- Everything respects `prefers-reduced-motion`.

## 5. Convenience rules (from repo research, to be merged with findings of the recon agent)
- Keyboard first: `Ctrl+K` palette, `/` focus composer, `Ctrl+Enter` send, `Alt+1..7` rail, `Esc` closes drawers/overlays, `?` shows shortcut sheet.
- Plain language labels (no internal jargon in the UI: "Organs" -> "Gehirn / Brain", tooltips explain).
- Empty states with 3 suggested actions; skeleton loaders instead of spinners; undo toast for destructive actions; status chip always visible (online / thinking / offline) with plain wording.
- Language follows user setting; default German UI strings with English fallback (existing i18n keys must be kept).

## 6. Hard constraints
- Do not change backend routes or JSON shapes. Front end only (+ new static assets).
- No external CDN; everything local. PNG assets optimised (<= 400 KB each, WebP/AVIF not needed).
- Keep existing tests green (desk/src/*.test.js); add tests for new pure logic (palette ranking, banner timer, intro state machine).
- Perf: intro must hold 60 fps on the laptop (cap particles adaptively when frame time > 20 ms).
