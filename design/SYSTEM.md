# Machine God UI "AWAKENING" – Design System (owner: Claude, coordinator)

Goal: maximum wow, lighter, bigger type, modern, convenient. Implementation by Sonnet agents against this spec.

## 1. Look
- Light "aurora glass": page `#eef0f8` -> `#f7f1ff` soft mesh gradient (3 blurred blobs: violet `#7a5cff`, coral `#ff5d73`, cyan `#3fd0ff`, 18% opacity, slow drift 40 s).
- Surfaces: glass cards `rgba(255,255,255,.62)` + `backdrop-filter: blur(22px) saturate(1.4)`, 1 px inner border `rgba(255,255,255,.8)`, outer shadow `0 18px 50px -18px rgba(70,50,160,.35)`, radius 20 px.
- Ink `#15121f`, muted `#6b6784`. Accent gradient `linear-gradient(135deg,#6a4cff,#ff4d6d)`. Success `#18b97a`, warn `#f5a524`, danger `#ee3d55`.
- Dark mode = same tokens inverted (`prefers-color-scheme` + toggle), default LIGHT.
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
