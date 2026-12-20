# Video studio spec (FranKenstein)
Local web studio that turns a prompt into a narrated video, live, in two phases:
1. PLAN: prompt -> storyboard JSON (beats) via free pool; shown live; user edits and approves.
2. BUILD (only after approval): TTS per beat -> scene frames (scene.html + CDP capture, frames streamed live) -> captions -> mix -> encode -> player.

## scene.html contract
- 1280x720, no external URLs (fonts from local files via relative path `fonts/`, else system fonts).
- Reads `window.SCENE` (set before load by the renderer, or a default demo if absent):
  `{style, kind, heading, lines:[..], stat, accent, len, phrases:[[t0,t1,text],..], index, total, channel}`
- `style` in: interdimensional (dark, VHS noise, RGB-shift glitch, CH badge + LIVE, condensed type),
  explainer (light, clean, one blue accent), noir (black/white, film grain, serif, vignette),
  trailer (black/red, huge type, flash cuts, letterbox).
- `kind` in: title, bullets (lines appear one per phrase time), stat (big number counts up), quote, glitch (pure glitch transition).
- `window.seek(t)` renders the frame at time t seconds deterministically (no Date.now, no Math.random without seeded PRNG,
  no CSS transitions/animations driven by wall clock). Same t -> same pixels.
- Captions are NOT drawn by scene.html (burned later by ffmpeg).
