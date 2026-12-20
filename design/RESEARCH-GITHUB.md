# RESEARCH-GITHUB: new design skills and low-cost effects (state 2026-12-15)

Scope: (A) frontend-design / UI-design skills for coding agents, (B) cheap-but-spectacular effects for the vanilla-JS, single-file, offline, no-CDN Machine God Desk (light aurora-glass, smoke intro, shattering glass, spring-thrown panels).

## Method and honesty notes
- Every repo row was fetched from the GitHub API on 2026-12-15 (`gh api repos/...`, `search/repositories`). Stars, SPDX license, `pushed_at` and `size` are API values, not README claims. Search was filtered to `pushed:>2026-06-01`; repos outside that window are marked STALE.
- GitHub `size` is the whole repo in KB (demos, images, history), NOT the size of the file you would vendor. Where I give a core-file size it comes from the git tree (`blob.size`, bytes).
- "SPDX = NOASSERTION" means GitHub could not classify the LICENSE file. I read the file where I list it.
- Cost class and mechanism are my reading of the code/README plus platform knowledge. NO benchmark was run (machine load ~17-25). Everything labelled `[unverified]` is not confirmed by me.
- Code ideas in Table B are my own sketches, written from platform knowledge, NOT executed or tested here, unless the row says otherwise. Local Chrome is 157.0.8103.38 (verified with `google-chrome --version`), so every modern CSS feature below is available in the desk's likely runtime. If the desk is shipped in another engine, re-check `[unverified]`.
- Star counts are as reported; I cannot rule out star inflation on very young repos (several were created in 2026).

## Table A: skills and design systems

| Name | URL | Stars | License (SPDX) | Pushed | What it gives us | How to use | Verdict |
|---|---|---|---|---|---|---|---|
| anthropics/skills `frontend-design` | github.com/anthropics/skills/tree/main/skills/frontend-design | 208126 (repo) | Apache-2.0 (skill dir `LICENSE.txt`, header read; repo root license = none, other skills in the repo have their own terms) | repo 2026-12-04; skill last changed 2026-09-03 ("avoid generic design defaults") | 9.4 KB SKILL.md. Plan-then-build in two passes (palette/type/layout tokens, review plan against brief), list of "AI-default" tells (cream+terracotta, near-black+acid green, SaaS card kit, tracked caps eyebrows), restraint rule ("one memorable element"), reduced-motion and focus floor. Says non-user-triggered motion should be sparing, but also says the brief's own words always win. | Copy SKILL.md into the builder agents' skill dir; the brief (SYSTEM.md section 2 intro) explicitly asks for spectacle so it overrides the "sparing motion" advice. Use its token-plan step for the shell. | ADOPT (text is Apache-2.0; keep LICENSE.txt next to it) |
| AThevon/genjutsu | github.com/AThevon/genjutsu | 994 | MIT in LICENSE file (SPDX shows NOASSERTION because of an appended third-party notice; ui-ux-pro-max sub-skill is MIT upstream) | 2026-12-14 | Skill pack with sub-skills `css-native` (modern CSS: `animation-timeline`, View Transitions, `@starting-style`, anchor positioning, `sibling-index()` stagger, fallbacks, perf notes; 16 KB reference), `motion-principles` (easing guide incl. CSS `linear()`, enter/exit recipes), `canvas-generative` (simplex noise, pooled particle system, flow field; 26 KB), `desktop-principles` (keyboard patterns), `tells` (AI tells), `design-audit`. | Vendor only the 4 reference folders named left into the builders' context; ignore the Compose/SwiftUI/GSAP parts. | ADOPT references (read them, quote nothing wholesale) |
| LottieFiles/motion-design-skill | github.com/LottieFiles/motion-design-skill | 4553 | MIT | 2026-11-23 | Pure markdown (40 KB): timing/easing tables, Disney principles, choreography, `ambient-continuous`, `entrance-exit`, `state-feedback` patterns, quality checklist. No runtime. | Feed `timing-easing-tables.md` + `choreography.md` to the agent doing the intro timeline. | ADOPT (small, no deps) |
| oil-oil/oil-ui | github.com/oil-oil/oil-ui | 4601 | MIT | 2026-12-14 | UI skill: one-sentence "north star", 3-direction side-by-side HTML comparison, DESIGN.md conflict audit, real-browser screenshot check, independent review round. Chinese-first docs (EN readme exists). Scripts need Python 3 + optional Playwright/image tool, SKILL.md has update-check Bash hooks. | Useful as a review protocol, not as code. Our rule "no screenshots in browser automation, use Retina" conflicts with its screenshot gate. | SKIP for now (overlaps frontend-design; screenshot gate conflicts with house rule; update-check scripts we do not want) |
| oil-oil/oil-motion | github.com/oil-oil/oil-motion | 3348 | MIT | 2026-12-05 | Scroll/pointer-driven web animation made from AI-generated video/sprite frames. Needs ZenMux API key, ffmpeg, Pillow, Node. | None: its own description says it is NOT for CSS/JS/SVG UI transitions. | SKIP (wrong tool; paid API; heavy assets) |
| plugin87/ux-ui-agent-skills | github.com/plugin87/ux-ui-agent-skills | 3311 | MIT | 2026-11-18 | 26 skills, DTCG tokens, WCAG 2.2, "52 gates" that fail a build, 2144 design systems (26 MB repo). | Only the accessibility/token-gate idea is relevant; we have our own gates. | SKIP (size, framework-heavy) |
| dominikmartn/nothing-design-skill | github.com/dominikmartn/nothing-design-skill | 2954 | MIT | 2026-11-10 | Strict "Nothing" monochrome industrial style. | Opposite of aurora glass. | SKIP (wrong look) |
| bitjaru/styleseed | github.com/bitjaru/styleseed | 1099 | MIT | 2026-12-14 | "Design-method engine": 22 workflows, semantic palettes, reference compilation, evidence-verified UI (83 MB repo). | Too big and opinionated for a single-file desk. | SKIP |
| educlopez/ui-craft | github.com/educlopez/ui-craft | 522 | MIT | 2026-12-13 | Multi-agent plugin layout (.claude/.codex/.cursor/.gemini), MCP config; "craft-level" design engineering. Contents not read in depth. `[unverified]` | Candidate only if reference-level review is wanted. | SKIP (not read; 19 MB) |
| LeoStehlik/no-slop-ui | github.com/LeoStehlik/no-slop-ui | 191 | MIT | 2026-12-13 | Review skill: buried actions, hard-to-scan tables. | Fits chat/file/device lists in the shell; cheap review pass. | OPTIONAL (use as a checklist) |
| Ilm-Alan/frontend-design | github.com/Ilm-Alan/frontend-design | 229 | MIT | 2026-09-26 | Eight "aesthetic anchors", each locking palette, type, texture to CSS tokens. 107 KB. | Pick the anchor closest to light glass if tokens need a second opinion. | SKIP (we already have SYSTEM.md tokens) |
| uxpilot-ai/frontend-design-skill | github.com/uxpilot-ai/frontend-design-skill | 212 | Apache-2.0 | 2026-11-25 | 9 KB skill that designs on the vendor's UX Pilot canvas. | Needs their cloud canvas. | SKIP (offline requirement) |
| akseolabs-seo/cinematic-ui | github.com/akseolabs-seo/cinematic-ui | 150 | MIT | 2026-11-29 | "Direct the site like a film": shot list, director cast, scrollytelling/WebGL; SaaS-app mode. Step 0 wants Blender, image-gen, Playwright and a Runware key. | Take only the shot-list idea for the intro timeline. | SKIP as skill (toolchain), borrow the idea |
| madebymustafa/design-taste | github.com/madebymustafa/design-taste | 257 | MIT | 2026-08-15 | 24 skills, ten "genre identities". | Not relevant to our single look. | SKIP |
| ethanplusai/designtaste | github.com/ethanplusai/designtaste | 356 | MIT | 2026-12-14 | Skill + gallery + hosted zero-auth MCP server (146 MB). | Needs network. | SKIP (offline) |
| iart-ai/web-animation-skills | github.com/iart-ai/web-animation-skills | 140 | MIT | 2026-12-08 | GSAP/Lottie/SVG/page-transition/60fps skills. GSAP is not vendorable (see Table B notes). | Perf-section ideas only. | SKIP |
| dembrandt/dembrandt-skills, superdesigndev/superdesign-skill, Railly/tinte, arvindrk/extract-design-system, bergside/awesome-design-skills | (see GitHub) | 260 / 1149 / 639 / 397 / 4054 | MIT | 2026-12-11 / 2026-08-21 / 2026-11-17 / 2026-09-05 / 2026-06-28 | Brand extraction, token compilation, list of 67 DESIGN.md files. Not read in depth. `[unverified]` | n/a | SKIP |
| Collections: ComposioHQ/awesome-claude-skills (81652, license none, pushed 2026-09-18), hesreallyhim/awesome-claude-code (60044, NOASSERTION, 2026-12-15), sickn33/agentic-awesome-skills (51514, MIT, 560 MB), heilcheng/awesome-agent-skills (6497, MIT) | github.com/... | as listed | as listed | as listed | Indexes only. | Use for discovery; do not vendor (no licence on the first). | SKIP |

Takeaway for A: the only first-party source is anthropics/skills `frontend-design` (rewritten 2026-09-03, shorter and more brief-driven than the 2025 version). The rest is a crowded field of 2026 repos with high star counts and overlapping content; the only ones with concrete, offline-usable CSS/canvas reference material are genjutsu and LottieFiles/motion-design-skill.

## Table B: low-cost effects and animations

Cost classes: CSS-compositor (transform/opacity/filter/clip-path animated on the compositor, near-zero main-thread), canvas2D small, WebGL small. "Mechanism" is how the low cost is achieved. All repos MIT/Apache unless flagged.

| # | Effect | Source (repo, stars, license, pushed, core size) | Mechanism | Cost class | Verdict |
|---|---|---|---|---|---|
| 1 | Smoke / fog (physical) | PavelDoGreat/WebGL-Fluid-Simulation: 17023 stars, MIT, pushed 2024-11-12 (STALE), `script.js` 51849 B. Defaults read from file: `SIM_RESOLUTION 128`, `DYE_RESOLUTION 1024`, `PRESSURE_ITERATIONS 20`, bloom and sunrays on. | GPU Navier-Stokes: advect, curl/vorticity confinement, pressure solve in fragment shaders on small FBOs; dye field at higher res. Cost scales with resolutions, not with particles. For the intro: set sim 64-96, dye 384-512, bloom/sunrays off, 3-5 s only, then `loseContext()` so idle cost is 0. Strip `ga(...)`, promo popups, dat.gui (50 KB) before vendoring. | WebGL small (intro only) | ADOPT as basis for smoke |
| 2 | Smoke / fog (cheap fallback) | No repo needed; genjutsu `canvas-generative/references/algorithms.md` has simplex noise + pooled particles (MIT) | Pre-render 3 soft puff sprites to offscreen canvases once, draw N=300-600 with `globalAlpha` and `lighter` compositing, advect by a 2D curl of a cheap noise; alpha decays exponentially. Draw at half resolution canvas CSS-scaled up. | canvas2D small | ADOPT as fallback when WebGL is unavailable |
| 3 | Glass shatter | TarikurRahmann/Interactive-Glass-Shattering-Simulation: 17 stars, MIT, pushed 2026-09-29, `script.js` 21711 B (Babel-transpiled). Radial crack rays + shard polygons in SVG layers (shadow, shard, crack, dust, bloom, impact), screen shake. Imports tweakpane from jsDelivr (CDN) and plays audio: both must be removed. | Geometry only: ~8-14 rays from the impact point, shard polygons between rays, then animate shards with transform. Reimplement shards on canvas or as clipped `<div>`s with `transform: translate3d() rotate()` (compositor). | CSS-compositor (shards as promoted layers) or canvas2D small | ADOPT geometry idea; rewrite, do not vendor transpiled file |
| 4 | Spring easing (CSS `linear()`) | jakearchibald/linear-easing-generator: 164 stars, Apache-2.0, pushed 2024-08-23 (STALE but a tool, output is plain data). Spring I computed myself (damped oscillator, zeta 0.62, ~8 % overshoot, 21 points). | `linear()` is a CSS timing function with sampled points, so a spring runs as an ordinary transition on the compositor: no JS per frame. | CSS-compositor | ADOPT |
| 5 | Magnetic buttons | amineyarman/Kinesis.js: 241 stars, MIT, pushed 2026-10-06, README claims ~14 KB gzip, no deps, writes `translate/rotate/scale` (not `transform`), `--k-magnetic: .4`; ships TS + vite config, so a built `dist/` is needed `[unverified whether dist is committed]`. | Pointer position written to CSS vars, applied via individual transform properties. Own 15-line version is simpler (see code). | CSS-compositor (one rAF-free `pointermove` handler per button) | OWN CODE; Kinesis as reference only |
| 6 | Gradient-border glow | No repo (platform feature). | `@property --a` angle animated on a `conic-gradient` border via mask; one element, painted not composited, so animate only while hovered/focused. | CSS paint (cheap if small and short) | ADOPT |
| 7 | Text split-reveal | dimicx/griffo: 123 stars, MIT, pushed 2026-06-27, kerning-aware splitting, `splitText.ts` 64.5 KB (React-oriented; too big). Own splitter is ~10 lines. | Wrap chars/words in spans once; reveal with `transform: translateY` + `opacity` + `clip-path` with per-index `animation-delay` (or `sibling-index()` stagger, Chrome 135+ `[unverified for 157]`). | CSS-compositor | OWN CODE; griffo only as a kerning reference |
| 8 | Entry animation (`@starting-style`) | Platform. Reference text: genjutsu `css-native/references/modern-css.md`. | Browser transitions from the starting style when an element is first rendered or `display` changes, no JS class juggling. Compositor-only properties. | CSS-compositor | ADOPT |
| 9 | View transitions (same-doc) | Platform. Polyfill demarketed/view-transitions-polyfill (75 stars, ISC, 2026-08-19) is unnecessary on Chrome 157. | `document.startViewTransition(fn)` snapshots old/new and animates pseudo-elements (`::view-transition-old/new`) on the compositor; give panels `view-transition-name` for shared-element moves. | CSS-compositor (snapshots are GPU textures, avoid on very large layers) | ADOPT for drawer/palette/panel swaps |
| 10 | Scroll-driven entry | Platform; viliket/pure-web-bottom-sheet (236 stars, MIT, 2026-12-08) is a real-world example `[not read]`. | `animation-timeline: view()` ties keyframes to scroll position, off main thread. Use for chat messages revealing, collapsing top banner (`animation-timeline: scroll()`). | CSS-compositor | ADOPT |
| 11 | Liquid glass / refraction | VII-Cae/hyalite--liquid-glass: 288 stars, MIT, pushed 2026-09-11, `hyalite.js` 51559 B, "one file, no WebGL, no build step"; `Hyalite.supported()` true only on Chromium. nordify/css-liquid-glass: 40 stars, MIT, 2026-11-09, TS src. shuding/liquid-glass: 1254 stars, MIT, 2026-03-26 (STALE-ish), `liquid-glass.js` 9397 B. | SVG `feDisplacementMap` with a baked map, used as `backdrop-filter: url(#id)`. Same-document inline SVG only, Chromium only; falls back to plain blur. Cost: the filter re-runs whenever the backdrop changes, so use on 1-3 hero surfaces over a static or slow backdrop, not on every card. | CSS filter, medium (limit count) | ADOPT hyalite sparingly; ONLY chrome-like fallback elsewhere |
| 12 | Skeleton shimmer | Platform. | One `linear-gradient` background 200 % wide, animate `background-position` OR (cheaper) a pseudo-element with `transform: translateX` over `overflow:hidden`. Use the transform variant. | CSS-compositor | ADOPT |
| 13 | Morphing send button | antuuanyf/apertura: 9 stars, SPDX NOASSERTION (license not read), 2026-08-27, "button becomes the dialog", `morph.js` 17 KB; not vendorable until license is checked. | Own: animate `width` via `grid-template-columns: 1fr -> 0fr` or FLIP with `transform: scale`; swap icon with `clip-path`/opacity; never animate `width` on text. | CSS-compositor with FLIP | OWN CODE |
| 14 | Ambient aurora | SYSTEM.md already specifies 3 blurred blobs. kawarp (better-lyrics/kawarp, 56 stars, MIT, 2026-11-06, core 61 KB TS, WebGL Kawase blur + domain warping) is the heavier alternative. | 3 `radial-gradient` layers on one pre-blurred element, `transform: translate3d()` + `rotate` keyframes at 40-60 s, `will-change: transform`. Blur is baked into the gradient (no `filter: blur` on animated layers). | CSS-compositor | ADOPT own CSS; kawarp SKIP (needs build, GPU idle cost) |
| 15 | Cursor light (spotlight) | faraasat/smokey-fluid-cursor: 14 stars, MIT, 2026-09-30, `index.ts` 56 KB, full fluid cursor: too heavy. | Own: one fixed `radial-gradient` positioned from `--mx/--my` set in a `pointermove` rAF-throttled handler; apply with `mix-blend-mode: soft-light`, or per-card `background` using the same vars. | CSS paint (one layer) | OWN CODE |
| 16 | Spring-thrown panels | Platform + skevy/wobble: 865 stars, MIT, pushed 2026-07-24, `index.ts` 13099 B spring solver (1.7 KB gz claimed). | Use WAAPI `el.animate(keyframes, {duration, easing: 'linear(...)'})`, with start transform computed from the burst centre (FLIP), stagger 70 ms. No library needed; wobble only if a real-time (interruptible) spring is required. | CSS-compositor | ADOPT WAAPI + linear() |

### Code ideas (own sketches, not executed here)

**4 + 16: spring easing and thrown panels.** The point list below is real (computed with a damped-oscillator formula in this session, zeta 0.62, peak 1.083); only the CSS around it is untested.
```css
:root{ --spring: linear(0,.159,.465,.752,.95,1.052,1.083,1.074,1.049,1.024,1.006,.997,.993,.994,.996,.998,.999,1,1.001,1.001,1); }
.panel{ transition: transform .7s var(--spring), opacity .25s; }
```
```js
// throw a panel from the burst centre to its slot (FLIP); run staggered
const r = el.getBoundingClientRect();
const dx = cx - (r.left + r.width/2), dy = cy - (r.top + r.height/2);
el.animate([{transform:`translate(${dx}px,${dy}px) rotate(${(i%2?1:-1)*14}deg) scale(.2)`, opacity:0},
            {transform:'none', opacity:1}],
           {duration:900, delay:i*70, easing:getComputedStyle(document.documentElement).getPropertyValue('--spring'), fill:'backwards'});
```

**1: smoke, WebGL budget (config changes to Pavel's `config`).**
```js
config.SIM_RESOLUTION = 64; config.DYE_RESOLUTION = 384;
config.BLOOM = false; config.SUNRAYS = false; config.PRESSURE_ITERATIONS = 12;
// after intro: fade canvas, then
gl.getExtension('WEBGL_lose_context')?.loseContext(); canvas.remove();
```
Splat smoke with buoyancy by adding an upward velocity splat each frame at the burst point; keep dye dissipation near 1.0-1.2 so it decays exponentially.

**2: smoke, canvas2D fallback.**
```js
const puff = makePuffSprite();               // radial gradient drawn once on a 64px canvas
ctx.globalCompositeOperation = 'lighter';
for (const p of parts){ p.vx += (noise(p.x*.004,p.y*.004,t)-.5)*.12; p.vy -= .02; // buoyancy
  p.x += p.vx; p.y += p.vy; p.a *= .985; p.s *= 1.004;
  ctx.globalAlpha = p.a; ctx.drawImage(puff, p.x, p.y, p.s, p.s); }
```

**3: glass shatter geometry.**
```js
const n = 9 + (Math.random()*5|0), ang = [...Array(n)].map((_,i)=> i/n*6.283 + (Math.random()-.5)*.35);
// shard i = polygon(center, ring1[i], ring1[i+1], ring2[i+1], ring2[i]) -> <div clip-path:polygon(...)> or canvas path
// on fire: each shard animate({transform:`translate3d(${vx}px,${vy}px,0) rotate(${spin}deg)`,opacity:0}, {duration:900, easing:'cubic-bezier(.3,0,.8,1)'})
```

**5: magnetic button.**
```js
btn.addEventListener('pointermove', e=>{ const r=btn.getBoundingClientRect();
  btn.style.translate = `${(e.clientX-r.left-r.width/2)*.18}px ${(e.clientY-r.top-r.height/2)*.18}px`; });
btn.addEventListener('pointerleave', ()=> btn.style.translate='');   // CSS: transition: translate .4s var(--spring)
```

**6: gradient-border glow.**
```css
@property --a{ syntax:'<angle>'; inherits:false; initial-value:0deg }
.glow{ border:2px solid transparent;
  background:linear-gradient(var(--glass),var(--glass)) padding-box, conic-gradient(from var(--a),#6a4cff,#ff4d6d,#3fd0ff,#6a4cff) border-box; }
.glow:hover{ animation: spin 3s linear infinite } @keyframes spin{ to{ --a:360deg } }
```

**7: text split-reveal.**
```js
h.innerHTML=[...h.textContent].map((c,i)=>`<span style="--i:${i}">${c===' '?'&nbsp;':c}</span>`).join('');
```
```css
h span{ display:inline-block; animation:up .7s var(--spring) both; animation-delay:calc(var(--i)*22ms) }
@keyframes up{ from{ transform:translateY(60%) rotate(4deg); opacity:0; clip-path:inset(0 0 100% 0) } }
```

**8: `@starting-style` entry.**
```css
.msg{ transition: opacity .35s, translate .35s var(--spring), filter .35s; }
@starting-style{ .msg{ opacity:0; translate:0 12px; filter:blur(6px) } }
```

**9: view transition for the drawer.**
```js
document.startViewTransition?.(()=> drawer.toggleAttribute('open')) ?? drawer.toggleAttribute('open');
```
```css
.drawer{ view-transition-name: drawer } ::view-transition-group(drawer){ animation-duration:.45s; animation-timing-function:var(--spring) }
```

**10: scroll-driven banner collapse.**
```css
@keyframes shrink{ to{ height:44px; font-size:.7em } }
.banner{ animation:shrink linear both; animation-timeline:scroll(nearest); animation-range:0 160px }
```

**11: liquid glass.** Use hyalite's API from its README on 1-3 elements; guard with `Hyalite.supported()`; elsewhere keep `backdrop-filter: blur(22px) saturate(1.4)` from SYSTEM.md (no extra cost).

**12: skeleton shimmer (transform variant).**
```css
.sk{ position:relative; overflow:hidden; background:#0001 }
.sk::after{ content:''; position:absolute; inset:0; background:linear-gradient(90deg,transparent,#fff8,transparent); animation:sh 1.4s infinite }
@keyframes sh{ from{ transform:translateX(-100%) } to{ transform:translateX(100%) } }
```

**13: morphing send button (FLIP, no layout jump).**
```js
btn.dataset.state='busy';                       // width fixed in CSS; icon swap by opacity
btn.querySelector('.ico-send').animate({opacity:[1,0],scale:[1,.4]},{duration:180,fill:'forwards'});
btn.querySelector('.ico-spin').animate({opacity:[0,1],scale:[.4,1]},{duration:260,delay:120,fill:'forwards'});
```

**14: ambient aurora.**
```css
.aurora{ position:fixed; inset:-20%; z-index:-1;
  background: radial-gradient(40% 40% at 25% 30%, #7a5cff2e, transparent), radial-gradient(35% 35% at 75% 25%, #ff5d732e, transparent), radial-gradient(45% 45% at 55% 80%, #3fd0ff2e, transparent);
  animation: drift 45s ease-in-out infinite alternate; will-change: transform }
@keyframes drift{ to{ transform: translate3d(3%,-2%,0) rotate(6deg) scale(1.08) } }
@media (prefers-reduced-motion:reduce){ .aurora{ animation:none } }
```

**15: cursor light.**
```js
let mx=0,my=0,q=false; addEventListener('pointermove',e=>{mx=e.clientX;my=e.clientY; if(!q){q=true;requestAnimationFrame(()=>{q=false;
  document.documentElement.style.setProperty('--mx',mx+'px');document.documentElement.style.setProperty('--my',my+'px');});}});
```
```css
.card{ background: radial-gradient(260px circle at var(--mx) var(--my), #fff8, transparent 60%), var(--glass) }
```
(Note: `--mx` on `:root` makes every card repaint on each move; scope to the hovered card for lower cost.)

### Not adoptable or not worth it (checked)
- GSAP (greensock/GSAP): 32268 stars, API license field = none, pushed 2026-11-04. Not an OSI license, so not vendorable under our MIT/Apache/BSD rule. Skip; WAAPI + `linear()` replaces it here.
- oframe/ogl: 4791 stars, GitHub reports no license (root LICENSE fetch returned 404), pushed 2025-04-13. Skip (also unnecessary: raw WebGL is enough).
- motiondivision/motion (36567, MIT, 2026-12-14), juliangarnier/anime (75846, MIT, 2026-12-08), tsparticles (9171, MIT, 2026-12-14), mrdoob/three.js (121195, MIT): all active and MIT, but need bundling or are far larger than the effects they would supply here. Skip for a single-file desk; consider only a hand-extracted function if a specific need appears `[unverified size of a minimal build]`.
- simeydotme/sparticles (MPL-2.0, weak copyleft), naughtyduk/liquidGL (NOASSERTION, 261 MB), ybouane/liquidglass (license none), lucasromerodb/liquid-glass-effect-macos (none): flagged, not for vendoring.
- Houdini paint worklets: only bramus/css-houdini-ringparticles (14 stars, MIT, 2026-11-30) found; worklet needs a separate JS file registration and is Chromium-only. Skip.
- Search misses: no relevant 2026 repos were found for "magnetic button", "css linear spring", "aurora css", "skeleton shimmer", "WebGL smoke". The queries are limited by GitHub's keyword search, not proof that none exist.

## Top-5 "adopt now" (licenses all vendorable)

1. **anthropics/skills `frontend-design`** (Apache-2.0, skill text updated 2026-09-03): give it to every builder agent for the shell; keep LICENSE.txt with it. Brief wins over its "sparing motion" advice.
2. **Native CSS motion stack** (no code to vendor): `linear()` spring (own computed points above; Apache-2.0 generator `jakearchibald/linear-easing-generator` for others), `@starting-style`, same-document View Transitions, scroll-driven animations, WAAPI for thrown panels. Everything compositor-bound; no library. Reference text: AThevon/genjutsu `css-native` + `motion-principles` (MIT) and LottieFiles/motion-design-skill (MIT).
3. **PavelDoGreat/WebGL-Fluid-Simulation** (MIT, 51.8 KB `script.js`, pushed 2024-11-12, STALE but self-contained) as the physically plausible smoke: cut resolutions, disable bloom/sunrays, strip analytics and dat.gui, destroy the GL context when the intro ends. Fallback: canvas2D sprite smoke (row 2).
4. **VII-Cae/hyalite--liquid-glass** (MIT, 51.5 KB single file, no build, pushed 2026-09-11): real refraction on 1-3 hero glass surfaces only, guarded by `Hyalite.supported()`; plain blur elsewhere. Needs one visual check on the actual backdrop (Chromium-only, `url()` filter in `backdrop-filter`).
5. **TarikurRahmann/Interactive-Glass-Shattering-Simulation** (MIT, pushed 2026-09-29) as the crack/shard geometry reference: radial rays plus polygon shards, shake, dust. Reimplement on canvas or compositor-bound shards; do NOT copy the CDN tweakpane import or the audio.

Flags: GSAP (non-OSI), ogl (no license detected), sparticles (MPL-2.0), apertura/liquidGL/genjutsu SPDX NOASSERTION (genjutsu read as MIT). Nothing from Table B is verified by running it.

## 10-line summary
1. Only first-party design skill: anthropics/skills `frontend-design` (Apache-2.0, rewritten 2026-09-03); adopt, note the brief overrides its "sparing motion" rule.
2. Best reference packs are MIT: AThevon/genjutsu (css-native, motion-principles, canvas-generative) and LottieFiles/motion-design-skill; they are markdown, vendorable.
3. High-star 2026 design skills (oil-ui 4601, ux-ui-agent-skills 3311, nothing 2954) are skipped: overlapping, heavy, screenshot/cloud/Python gates, or wrong look.
4. Smoke: Pavel's fluid sim (MIT, 52 KB, last push 2024-11) with sim 64 / dye 384, bloom off, GL context destroyed after the intro; canvas2D sprite smoke as fallback.
5. Spring/panels: CSS `linear()` plus WAAPI, compositor-only; I computed a 21-point spring (8 % overshoot) in this session.
6. Shatter: Tarikur's MIT SVG crack/shard geometry as reference; rewrite on canvas or promoted layers, remove CDN and audio.
7. Liquid glass: hyalite (MIT, one file, Chromium-only) on 1-3 hero surfaces; cost grows with count, keep the rest as plain `backdrop-filter` blur.
8. Entry/scroll/morph effects use platform features (`@starting-style`, view transitions, scroll-driven, `@property`); Chrome 157 is local; nothing was benchmarked.
9. Not vendorable by licence: GSAP (non-OSI), ogl (no license found), sparticles (MPL-2.0), liquidGL/ybouane (none/NOASSERTION).
10. All Table B code ideas are my untested sketches; `[unverified]` marks anything not confirmed; star counts of 2026-born repos may be inflated.
