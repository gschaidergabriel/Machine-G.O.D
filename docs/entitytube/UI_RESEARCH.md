# EntityTube UI research (2026-12-15)

Audience: the designer session that redesigns `~/mgd-entitytube/guest/opt/mgd/assets/`.

## 0. Method and honest limits

- **Verified** = I fetched the URL and read the quoted fact myself on 2026-12-15. Each item gives its source URL.
- **Judgment** = my own engineering recommendation. No source claims it. Tune these by measuring.
- **Reddit was NOT researched.** reddit.com is blocked on every path I have: curl returns an HTML shell, WebSearch refuses the domain, and the built-in browser and Chrome refuse the site. I did not use mirrors or other workarounds. Section 8 therefore holds no Reddit citations. Do not treat any "users hate X" statement here as Reddit-sourced.
- **arXiv:** the papers that directly study hover previews are few. The relevant verified papers are in section 7. I found no arXiv paper on skeleton screens or reduced motion (several queries returned unrelated results). Those areas rest on W3C/MDN/web.dev sources instead.

## 1. Current UI (read-only audit of `~/mgd-entitytube`)

- `tube.css` has 401 lines. It already has CSS variables for the black/gray/white/red palette, a shimmer skeleton, and one `prefers-reduced-motion` block that only stops the skeleton.
- Cards are built in `tube_views.js` `video()`, lines 69-108. They carry **inline styles** (`style:` strings with position, aspect-ratio, `#121214`), so CSS cannot override them cleanly. Move these into classes first.
- The thumbnail is `<img src=/tube/thumb?id=...>`. Cards have no hover state except `background: var(--tube-panel)`. They have no transition, no preview and no focus ring on the card itself.
- Keyboard: only `/` focuses search and `Escape` closes the language panel (`tube_core.js:240-247`). There are no player shortcuts.
- Backend: `/tube/stream` forwards the `Range` header upstream (`mgd_tube_media.py:283`). A short preview via `currentTime` seeking is therefore feasible. There is no storyboard or sprite endpoint yet. ffmpeg is used via `MGD_TUBE_FFMPEG`.
- The page has no `@starting-style`, no view transitions and no `content-visibility`.

## 2. Top 15 recommendations (ranked by impact / effort)

| # | Recommendation | Impact | Effort | Source |
|---|---|---|---|---|
| 1 | Move the card's inline styles into CSS classes, then add a real card hover/focus state: lift 2-4px, thumbnail scale 1.03, red border or glow at `--tube-accent`. Use `transform` and `opacity` only. | high | low | MDN will-change (section 4) |
| 2 | Hover preview: after a delay, muted `<video>` overlaid on the thumbnail. See section 3. | high | med | [hover-preview-js](https://github.com/sixem/hover-preview-js); [Videogenic paper](https://arxiv.org/pdf/2211.12493) |
| 3 | Hover only under `@media (hover:hover) and (pointer:fine)`. Phones get tap-to-open and no preview. | high | low | [MDN hover media feature](https://developer.mozilla.org/en-US/docs/Web/CSS/@media/hover) |
| 4 | Fix `prefers-reduced-motion`. Currently only the skeleton is covered. Disable transforms, shimmer and autoplay previews. | high | low | [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/@media/prefers-reduced-motion); [WCAG 2.3.3](https://www.w3.org/WAI/WCAG22/Understanding/animation-from-interactions.html) |
| 5 | Player keyboard shortcuts following YouTube's map: `k` `m` `j` `l` `f` `c` `i` `,` `.` `<` `>` `0-9` `/`. See section 5. | high | low-med | [YouTube shortcuts](https://support.google.com/youtube/answer/7631406?hl=en) |
| 6 | Seekbar scrubbing preview from a sprite sheet (storyboard): server generates one tile image per N seconds. | high | med-high | [Jellyfin/Jellyscrub README](https://github.com/nicknsy/jellyscrub); [JellyRock trickplay API](https://jellyrock.github.io/api-docs/trickplay.html) |
| 7 | Reserve space to avoid layout shift: `aspect-ratio:16/9` on thumbs (already present) and fixed-size skeletons that match card size. | med | low | [web.dev CLS](https://web.dev/articles/optimize-cls) |
| 8 | Cap the hover preview budget: one preview at a time, pause on `visibilitychange` hidden, no preview when Save-Data is on. See section 3. | med | low | [Page Visibility](https://developer.mozilla.org/en-US/docs/Web/API/Page_Visibility_API); [saveData](https://developer.mozilla.org/en-US/docs/Web/API/NetworkInformation/saveData) |
| 9 | Hover and focus content must be dismissible (Esc), hoverable and persistent. Applies to preview and to any popover. | med | low | [WCAG 1.4.13](https://www.w3.org/WAI/WCAG22/Understanding/content-on-hover-or-focus.html) |
| 10 | Mini-player (picture-in-picture-like dock) and `i` shortcut, as Materialious and YouTube have. | med | med | [Materialious README](https://github.com/Materialious/Materialious); [YouTube shortcuts](https://support.google.com/youtube/answer/7631406?hl=en) |
| 11 | Entry animations for grid cards via `@starting-style` and staggered `animation-delay` (judgment on the stagger). | med | low | [MDN @starting-style](https://developer.mozilla.org/en-US/docs/Web/CSS/@starting-style) |
| 12 | View Transitions for grid -> watch navigation (same-document). Fallback: no animation. | med | med | [MDN View Transition API](https://developer.mozilla.org/en-US/docs/Web/API/View_Transition_API) |
| 13 | Clearly visible focus ring and 24x24 minimum targets. The current `:focus-visible` exists; extend it to cards and the thumbnail. Check 3:1 contrast on red-on-black borders. | med | low | [WCAG 2.5.8](https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html); [WCAG 1.4.11](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html) |
| 14 | Keep interaction latency under 200 ms (INP "good"). Handlers must not block; do the preview work after a timer, not on `mouseenter` directly. | med | low | [web.dev INP](https://web.dev/articles/inp) |
| 15 | Off-screen cards: `content-visibility:auto` with `contain-intrinsic-size`, plus `loading="lazy"` (already present on `<img>`). | med | low | [MDN content-visibility](https://developer.mozilla.org/en-US/docs/Web/CSS/content-visibility); [web.dev lazy video](https://web.dev/articles/lazy-loading-video) |

Palette note (judgment): keep red only for accent, active and focus states (`--tube-accent #c81e28`, `--tube-hover #ff2d37`). Use grays for everything else so red stays meaningful. Check `#c81e28` on `#0a0a0b` for text use; for small text prefer `#ff2d37`.

## 3. Hover-preview-on-video-card design

### What the sources say (verified)
- [hover-preview-js](https://github.com/sixem/hover-preview-js) (MIT, vanilla JS): option `delay` defaults to **75 ms**; `cursor:true` shows a loading cursor while the preview loads; `destroy()` removes all listeners.
- [Videogenic, arXiv 2211.12493](https://arxiv.org/pdf/2211.12493): says YouTube plays a **3-second preview** on thumbnail hover. This is a related-work remark, not a measurement.
- [LenAnderson/YouTube-Mouseover-Preview](https://github.com/LenAnderson/YouTube-Mouseover-Preview): a userscript that uses YouTube's **storyboard** (a sprite sheet) instead of video. It says YouTube's inline playback interferes with it. Shift+click jumps to the previewed time.
- [MDN autoplay guide](https://developer.mozilla.org/en-US/docs/Web/Media/Guides/Autoplay): autoplay blocking applies to audible media; media without sound or with muted audio is not blocked. So a muted preview is the safe path.
- [web.dev lazy video](https://web.dev/articles/lazy-loading-video): `preload="none"` plus `poster` avoids loading video bytes until needed.

### Recommended design (judgment unless marked)
1. **Trigger:** `pointerenter` on the card, only when `matchMedia('(hover:hover) and (pointer:fine)')` matches. Start a timer of **400-600 ms** (judgment; hover-preview-js's 75 ms is for images, too eager for video). Cancel the timer on `pointerleave`, `focusout`, scroll start and `Escape`.
2. **Keyboard parity:** also start the preview on card `focus` after 800 ms, but only if the user has not set reduced motion. Esc dismisses (WCAG 1.4.13).
3. **Preview element:** one shared `<video muted playsinline preload="none" loop>` that is moved into the hovered card. Never one video per card. Set `src` to `/tube/stream?id=...`, then seek to ~20-30 % of the duration once metadata loads. The stream endpoint already forwards `Range`, so seeking is cheap.
4. **Length:** play 3-5 s, then loop or fade back to the thumbnail. Hard cap at 8 s (judgment; WCAG 2.2.2 requires a pause/stop mechanism for motion longer than 5 s that starts automatically, see [W3C](https://www.w3.org/WAI/WCAG22/Understanding/pause-stop-hide.html)). Hence stay short or provide a visible stop; hover-out is the stop.
5. **Visual:** keep the thumbnail underneath. Fade the video in with `opacity` over 150 ms only after `playing` fires. Show a thin red progress bar at the card bottom (CSS animation, `transform:scaleX`). Show a spinner-free state: the progress line itself is the loading hint.
6. **Cancel cleanly:** on leave, `video.pause(); video.removeAttribute('src'); video.load()` so the connection closes. Check `AbortController` use if you fetch instead.
7. **Budget (judgment):** one active preview globally; at most one pending timer; no preview while scrolling; no preview if `navigator.connection?.saveData` is true ([MDN saveData](https://developer.mozilla.org/en-US/docs/Web/API/NetworkInformation/saveData)); pause on `document.hidden` ([MDN Page Visibility](https://developer.mozilla.org/en-US/docs/Web/API/Page_Visibility_API)); skip when load is high (the host shares CPU with sessions).
8. **Mobile fallback:** no hover preview (`hover:none`). Tap opens the watch view. Optional later: long-press preview.
9. **Storyboard variant (phase 2):** for items where server-side ffmpeg is allowed, generate one sprite per video: 160x90 tiles, one every 10 s, 5x5 per sheet. Jellyscrub reports about **6 MB** for a 1:30 h movie at 320x180 every 10 s ([README](https://github.com/nicknsy/jellyscrub/blob/main/README.md)), so keep tiles small. Use the same sprite for the card hover (cycle tiles at 2-4 fps with `background-position`) and for the seekbar scrub. The JellyRock docs describe the tile URL from the video id, width and tile index, plus mapping a position to a tile via the interval in ms ([JellyRock](https://jellyrock.github.io/api-docs/trickplay.html)).

### Snippet (vanilla, sketch)
```js
const canHover = matchMedia('(hover:hover) and (pointer:fine)').matches
  && !matchMedia('(prefers-reduced-motion: reduce)').matches
  && !(navigator.connection && navigator.connection.saveData);
let pv, timer;
function stopPreview(){
  clearTimeout(timer);
  if (!pv) return;
  pv.card.classList.remove('is-previewing');
  pv.v.pause(); pv.v.removeAttribute('src'); pv.v.load(); pv.v.remove(); pv = null;
}
document.addEventListener('pointerover', e => {
  if (!canHover) return;
  const card = e.target.closest('.tube-card'); if (!card || (pv && pv.card === card)) return;
  stopPreview();
  timer = setTimeout(() => {
    const v = document.createElement('video');
    v.muted = true; v.loop = true; v.playsInline = true; v.preload = 'metadata'; v.className = 'tube-preview';
    v.src = card.dataset.stream;          // e.g. /tube/stream?id=...
    v.addEventListener('loadedmetadata', () => { v.currentTime = v.duration * 0.25; v.play().catch(()=>{}); }, {once:true});
    v.addEventListener('playing', () => card.classList.add('is-previewing'), {once:true});
    card.querySelector('.tube-thumb').append(v); pv = {card, v};
    setTimeout(() => pv && pv.card === card && stopPreview(), 8000);
  }, 500);
}, {passive:true});
document.addEventListener('pointerout', e => { if (!e.relatedTarget || !e.relatedTarget.closest || !e.relatedTarget.closest('.tube-card')) stopPreview(); });
document.addEventListener('visibilitychange', () => document.hidden && stopPreview());
addEventListener('keydown', e => e.key === 'Escape' && stopPreview());
```
```css
.tube-preview{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;opacity:0;transition:opacity .15s}
.is-previewing .tube-preview{opacity:1}
```
Note: the snippet is a sketch, not tested. The card needs `data-stream` and `.tube-thumb` needs `position:relative; overflow:hidden`.

## 4. Animation catalogue (vanilla CSS/JS)

Rule (verified): MDN says use `will-change` as a last resort for existing problems and not to anticipate them ([MDN will-change](https://developer.mozilla.org/en-US/docs/Web/CSS/will-change)). Animate `transform` and `opacity` only (judgment, standard practice).

```css
/* 1. Card lift + thumb zoom */
.tube-card{transition:transform .18s ease, box-shadow .18s ease}
.tube-card:hover,.tube-card:focus-within{transform:translateY(-3px);box-shadow:0 10px 28px #000a, 0 0 0 1px var(--tube-accent)}
.tube-thumb img{transition:transform .35s cubic-bezier(.2,.7,.2,1)}
.tube-card:hover .tube-thumb img{transform:scale(1.04)}

/* 2. Entry animation (no JS needed) */
.tube-card{opacity:1;transform:none;transition:opacity .3s,transform .3s}
@starting-style{.tube-card{opacity:0;transform:translateY(8px)}}
/* stagger (set --i in JS for first ~12 cards only) */
.tube-card{transition-delay:calc(var(--i,0)*30ms)}

/* 3. Red progress line for preview or loading */
.tube-card.is-previewing .tube-thumb::after{content:"";position:absolute;inset:auto 0 0 0;height:3px;background:var(--tube-hover);transform-origin:left;animation:tube-prog 5s linear forwards}
@keyframes tube-prog{from{transform:scaleX(0)}to{transform:scaleX(1)}}

/* 4. Button press feedback */
.tube-btn:active{transform:scale(.97)}

/* 5. View transition (grid -> watch), progressive enhancement */
```
```js
function go(fn){ document.startViewTransition ? document.startViewTransition(fn) : fn(); }
```
```css
/* 6. Reduced motion: apply to ALL of the above */
@media (prefers-reduced-motion: reduce){
  *,*::before,*::after{animation-duration:.01ms!important;animation-iteration-count:1!important;transition-duration:.01ms!important;scroll-behavior:auto!important}
  .tube-preview{display:none}
}
```
Notes: `@starting-style` and `startViewTransition` are documented on MDN ([starting-style](https://developer.mozilla.org/en-US/docs/Web/CSS/@starting-style), [View Transitions](https://developer.mozilla.org/en-US/docs/Web/API/View_Transition_API)); the browser compatibility table was not checked here, so test in the target browsers and keep the no-animation fallback. The reduced-motion catch-all block is a common pattern (judgment).

More micro-interactions (judgment): shimmer skeleton that matches final card geometry; toast slide-in at 180 ms; chip active state with a 2px red underline growing from the left; duration badge fading when preview plays; focus ring grows from 0 to 2px outline-offset.

## 5. Keyboard shortcuts

Verified source for the full YouTube map: [YouTube keyboard shortcuts](https://support.google.com/youtube/answer/7631406?hl=en). Facts from that page: `k` play/pause, `m` mute, `j`/`l` seek -/+10 s, arrows on the seek bar -/+5 s, `0-9` seek to 0-90 %, `,`/`.` frame step when paused, `<`/`>` speed, `f` fullscreen, `c` captions, `i` miniplayer, `/` focus search, `Home`/`End` on the seek bar, `Shift+N`/`Shift+P` next/previous.

Recommended EntityTube map (judgment, subset): `/` search (exists), `k`/Space play, `j`/`l` +-10 s, left/right +-5 s, `m`, `f`, `c`, `i`, `<`/`>`, `0-9`, `Esc` closes overlays/stops preview, `?` opens a shortcut cheat sheet (red-bordered panel).

Rules: ignore shortcuts while focus is in `input`/`textarea`/`select`/`contenteditable` (the existing `/` handler checks only INPUT and TEXTAREA; extend it). Never intercept `Ctrl/Meta/Alt` combos. Let Space activate a focused button (YouTube does the same).

## 6. Accessibility

- **Reduced motion:** [MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/@media/prefers-reduced-motion) says large scaling and panning can trigger vestibular disorders. [WCAG 2.3.3](https://www.w3.org/WAI/WCAG22/Understanding/animation-from-interactions.html) requires that interaction-triggered motion can be disabled unless essential. So scale/zoom on hover must be gated.
- **Auto-moving content:** [WCAG 2.2.2](https://www.w3.org/WAI/WCAG22/Understanding/pause-stop-hide.html): moving content that starts automatically, lasts over five seconds and sits beside other content needs a pause/stop/hide mechanism. Keep previews under 5 s or stoppable.
- **Hover/focus content:** [WCAG 1.4.13](https://www.w3.org/WAI/WCAG22/Understanding/content-on-hover-or-focus.html): dismissible, hoverable, persistent.
- **Contrast:** [WCAG 1.4.11](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html): UI components and meaningful visual cues need at least 3:1 against adjacent colors. Measure `#c81e28` borders on `#0a0a0b` with a tool before trusting them (not measured here).
- **Targets:** [WCAG 2.5.8](https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html): at least 24x24 CSS px unless spacing exceptions apply. The `×` dismiss and chip buttons are the usual offenders.
- **Focus:** keep `:focus-visible`; add a visible focus state to cards (the whole card, not just inner buttons). Make the card one focusable element or ensure the title button is the clear target (today the thumbnail has only a click handler, no keyboard path except the title button).
- Add `aria-label` for icon-only buttons, `role="status"` for toasts (the code already uses `role=status/alert` for empty and error states).

## 7. Research findings (arXiv) and what to take

| Paper | Verified fact | Take |
|---|---|---|
| [2201.03408 Watch Less and Uncover More](https://arxiv.org/abs/2201.03408) | Content Flow Bar: pop-ups on a time-series bar under each video. Questionnaire: participants found it helpful and enjoyable for finding relevant information. | Show cues on the seekbar (chapters, keyword snippets, thumbnails) rather than only a plain bar. |
| [2611.25377 VideoTrail](https://arxiv.org/abs/2611.25377) | N=16 user study. Scrubbing relies on visual scanning and linear search. A hierarchical structure view helped users find key moments. | If EntityTube has chapters or segments, expose them on the seekbar. Scrubbing alone is weak navigation. |
| [2211.12493 Videogenic](https://arxiv.org/abs/2211.12493) | Related-work remark: YouTube plays a 3-second preview on thumbnail hover. | Keep hover previews short (3-5 s). |
| [2607.12882 What Would You Click?](https://arxiv.org/abs/2607.12882) | Thumbnails are a key factor for clicks; personalised thumbnails are proposed. | Thumbnail choice matters. Option: let the server pick a representative frame (not black frame) as the thumbnail. Not a UI task. |
| [2502.10190 VideoDiff](https://arxiv.org/abs/2502.10190) | Participants said thumbnail previews on the timeline cannot fully replace watching. | Offer both sprite scrub and a short real preview; do not rely on one. |

Not found: no verified arXiv paper on hover-preview effect sizes, on skeleton screens or on perceived loading time. Do not cite one. The Content Flow Bar paper's control condition (YouTube-style hover thumbnails) is reported by the search tool's summary; I read only the abstract.

## 8. GitHub patterns (what to take, with licence)

| Repo | Licence | Take |
|---|---|---|
| [sixem/hover-preview-js](https://github.com/sixem/hover-preview-js) | MIT | Small API: delay, loading cursor, `destroy()`. Copy the structure, not the code (images/videos in a floating box). |
| [LenAnderson/YouTube-Mouseover-Preview](https://github.com/LenAnderson/YouTube-Mouseover-Preview) | none stated | Sprite-based hover preview idea; shift+click to jump to the previewed time. Idea only, no code copied. |
| [Materialious/Materialious](https://github.com/Materialious/Materialious) | AGPL-3.0 | Feature checklist: chapters, mini player (PIP), playlists, SponsorBlock, DeArrow. AGPL: read for ideas, do not copy code. |
| [muxinc/media-chrome](https://github.com/muxinc/media-chrome) | MIT | Composable player controls as plain custom elements: a model for splitting the watch view into small controls. 2774 stars at check time. Evaluate before adoption; "no external URLs" means vendoring only. |
| [nicknsy/jellyscrub](https://github.com/nicknsy/jellyscrub) / Jellyfin trickplay | see repo | Sprite-sheet seek preview, sizes (6 MB / 1.5 h at 10 s intervals). |

Not verified: I did not read the source of Jellyfin web, FreeTube, Invidious, NewPipe or Plex. Do not attribute specific patterns to them from this report.

## 9. Performance rules

1. One shared preview `<video>` (section 3). Never put `<video>` tags in every card.
2. `loading="lazy"` on thumbs (exists); `preload="none"` plus poster for any real video ([web.dev](https://web.dev/articles/lazy-loading-video)).
3. Reserve size with `aspect-ratio` and fixed skeletons to avoid layout shift; also avoid content that shifts when the pointer rests on it ([web.dev CLS](https://web.dev/articles/optimize-cls)).
4. Keep INP at or below 200 ms ([web.dev INP](https://web.dev/articles/inp)): timers, not heavy work in handlers; event delegation (one listener on the grid) instead of per-card listeners; passive listeners.
5. `content-visibility:auto` + `contain-intrinsic-size` on cards in long grids ([MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/content-visibility)).
6. `will-change` only as a last resort ([MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/will-change)).
7. Pause or cancel work when the tab is hidden ([MDN Page Visibility](https://developer.mozilla.org/en-US/docs/Web/API/Page_Visibility_API)); honour `saveData` ([MDN](https://developer.mozilla.org/en-US/docs/Web/API/NetworkInformation/saveData)).
8. Polling in `tube_cards.js` runs every 4 s (`pollInterval:4000`); stop it while the tab is hidden (judgment, saves load on a busy host).
9. Machine load is often high here: make heavy features (sprite generation) lazy, cached on disk and off by default per item.

## 10. Anti-patterns to avoid

- Inline `style:` strings on cards (the present code): they block theming and hover states.
- A video element per card, autoplay with sound, or previews that start on scroll or touch.
- Previews with no way to stop (WCAG 2.2.2) and hover-only information with no keyboard path (WCAG 1.4.13).
- Hover scaling that makes neighbours shift (layout shift on hover counts toward CLS per [web.dev](https://web.dev/articles/optimize-cls)). Use `transform`, never width/margin changes.
- Red everywhere. Red only for accent/active/focus; no blue, even for links or focus (project rule). Browser default focus rings and link colors can be blue: override them.
- Heavy blocking animation libraries or external fonts/CDNs (project rule: no external URLs).
- Copying AGPL code (Materialious) into the project.
- Claiming user preferences without data: I have none from Reddit. If the designer needs user-voice evidence, ask Gabriel for a manual Reddit read or an allowed fetch path.

## 11. Suggested build order

1. Classes instead of inline styles; card hover/focus; reduced-motion block (1, 4, 7, 13).
2. Keyboard map and `?` cheat sheet (5, 9).
3. Hover preview with the shared video (2, 3, 8, 14).
4. Entry animations and view transitions (11, 12).
5. Mini-player (10).
6. Sprite storyboard endpoint plus scrub preview (6): needs backend work in `mgd_tube_media.py`.

## 12. Addendum (Gabriel, mid-session): intelligent autoplay-next + fullscreen persistence + convenience

### 12.1 Current code (read-only)
- `tube_watch.js:55-57`: `vid.onended` navigates to `side.dataset.nextId`, which is simply `related[0]` (line 139). Autoplay exists as `state.autoplay`; there is no countdown, no cancel, no "why this one".
- `mgd_tube_rec.py` already has what an intelligent pick needs: `_score_item` returns `(score, reasons)`, `recommend()` returns `{id, score, why}` with exploit/explore split, `mmr()` does diversity re-ranking (lambda 0.7), `_duration_band`, `candidate_queries`. `GET /tube/recs` and `GET /tube/video` (returns `related`) exist. The `why` string is ready to show in the UI.

### 12.2 Intelligent autoplay-next design (judgment unless marked)
1. **Pick = similar to the video just finished, not just to the profile.** Rank candidates by: (a) cosine similarity of title/channel/source vector to the finished video (reuse `_item_vector` + `_cosine`), (b) profile score from `_score_item`, (c) same duration band, (d) not already watched (history), (e) not same channel more than 2 in a row. Combine e.g. 0.5 sim + 0.3 profile + 0.2 band bonus; then MMR against the last 3 played items so the chain does not repeat. Weights are untested starting values; measure with `/tube/nn/status` style checks.
2. **Chain guard against rabbit holes.** arXiv [2307.09986](https://arxiv.org/abs/2307.09986) (abstract) describes the rabbit-hole phenomenon as personalisation collapsing mainstream recommendations into narrow ones; arXiv [2101.11778](https://arxiv.org/abs/2101.11778) found, in a survey of 120 users, that autoplay and recommendations primarily undermine sense of agency. So: after N autoplays in a row (suggest 5) stop and ask "Continue?"; every 4th pick uses a higher explore share (the code's `explore=0.15` parameter); always show the reason.
3. **UX at the end of a video:** a 5-8 s countdown card over the player (thumbnail, title, channel, red progress ring using the `tube-prog` keyframe from section 4, buttons "Play now" / "Cancel" / "Pick another"). Esc or any click cancels. Never navigate silently. A persistent toggle "Autoplay" in the player bar and in settings (stored locally). Respect `prefers-reduced-motion` (no ring animation, static countdown text).
4. **"Why this next" chip:** show `why` from the recommender as a short text under the title ("same channel", "similar topic: ..."), with a thumbs-down that records a `skip` event so the pick improves.
5. **Preload:** at about 80 % playback, fetch metadata for the chosen next video (`/tube/video?id=`) and the thumbnail so the card shows instantly. Do not start streaming the next video until the countdown ends (one stream at a time; bandwidth rule from section 3).
6. **Queue instead of single next:** keep an "Up next" list of 3-5 picks the user can reorder or remove; the head of the list is what autoplay uses. Same list powers the mini-player.
7. **Media Session:** register `navigator.mediaSession.setActionHandler('nexttrack', ...)` and `'previoustrack'` so OS media keys and lock-screen controls work ([MDN Media Session API](https://developer.mozilla.org/en-US/docs/Web/API/Media_Session_API), verified that `nexttrack` handler exists). Also YouTube's `Shift+N` / `Shift+P` ([shortcuts](https://support.google.com/youtube/answer/7631406?hl=en)).
8. **Events:** autoplay-started plays should be tagged `{auto:true}` in `/tube/event` so the taste profile weights them lower than deliberate clicks (judgment; avoids self-reinforcing loops).

### 12.3 Fullscreen must survive navigation (Gabriel: "if fullscreen is on it stays on after switching")
Mechanism (engineering judgment from how the Fullscreen API works; the MDN pages were reachable but I did not extract a sentence on element removal, so **test this**): fullscreen belongs to one DOM element. If the SPA rebuilds the player (today `renderPlayer` does `main.innerHTML = ''` and creates a new `<video>`), the fullscreen element is removed and the browser exits fullscreen. Fix:
- Keep ONE persistent player wrapper (`.tube-player-wrap`) and ONE `<video>` for the whole session. On next/previous swap `video.src` (and poster, title, metadata) instead of rebuilding. Request fullscreen on the **wrapper**, not on the bare video, so custom overlays (countdown card, Up-next, subtitles) stay visible in fullscreen.
- Remember the state: listen to `fullscreenchange`; store `wasFullscreen = !!document.fullscreenElement` in `state`. When the next video loads, do not call `exitFullscreen`. A new `requestFullscreen()` after a navigation needs a user gesture, so avoid needing one: never leave fullscreen in the first place.
- Autoplay-next while fullscreen: the countdown card is part of the wrapper, so it shows in fullscreen. Cancel keeps fullscreen.
- Same idea for other persistent preferences ("convenient"): store and restore volume/mute, playback rate, captions on/off, autoplay on/off, theater mode, last position per video (resume), and the view mode (grid/list) in `localStorage`; resume playback position on reopen with a "Resume at 12:41" chip.
- The existing mini-player (`ET.ux.takeMini`, seen in `tube_watch.js`) should reuse the same wrapper/video element so playing continues when navigating away from the watch page (a persistent element also avoids re-buffering).

### 12.4 More convenience items (judgment)
- Double-click the video toggles fullscreen; single click toggles play; double-tap left/right half seeks -/+10 s on touch. Space/`k`, arrows, `f` per section 5.
- Hover-preview (section 3) and autoplay-next share the same preview-video pool: one `<video>` element for previews, one for the player, never more.
- Prefetch the first screen of results; keep scroll position when going back from watch to grid (store `scrollY` per route).
- Remember the last search and chip filters; add "clear history of this session".
