# Image studio UI spec (studio.js / studio.css)

Files: guest/opt/mgd/assets/studio.js, studio.css. Vanilla JS (ES2018, IIFE, "use strict"), no external URLs/libs, no eval, no innerHTML with data (textContent/createElement only).
Palette: black #0b0b0d / grays / white / blood red #c81e28 and #ff2d37. NO blue. prefers-reduced-motion respected. All class/id names prefixed `mgs-`.
Page context: console GUI at same origin. Existing: window media drawer (media.js) with toolbar button #tmedia inside #tbar. Terminal global `S` (lexical global, may be undefined): `S.mg.term` is the xterm, `S.mg.ws` its WebSocket (send raw text to type into the prompt).

## API (same origin, JSON)
- GET /api/media -> [{id,ts,name,title,mime,bytes}] newest first; GET /api/media/<id> -> file bytes.
- POST /api/upload?name=<filename>  raw body (octet-stream) -> {path,name,bytes,media?,mime?}
- POST /api/image/generate {prompt, project} -> {job, eta, kind} | {error,code}
- POST /api/image/edit {parent: <media id>, instruction, general, regions:[{x,y,w,h,text}] (percent 0-100), project} -> {job, eta, kind}
- GET /api/image/job/<job> -> {status: running|done|error, elapsed, eta, media, error}
- GET /api/image/status -> {bridge, studio, research, busy, eta:{generate,edit,research}}
- GET /api/image/project/<pid> -> {id, versions:[{id,kind,instruction,parent,ts}]}
A request error (non-200 / status error) must be SHOWN as text in the side chat (red), never retried automatically. One job at a time. Poll /api/image/job every 3 s only while a job runs.

## A. Studio overlay (window.mgdStudio.open(mediaIdOrNull))
Full-screen overlay #mgs-root (z-index above the media lightbox), opened by (1) a "Studio" button inserted into #tbar right after #tmedia (create it on DOMContentLoaded; if #tbar is absent, retry for 10 s), (2) window.mgdStudio.open(id), (3) an "Open in Studio" button added to the media lightbox (#mgd-lightbox, use MutationObserver to add it when an image lightbox appears; its entry id is in the img src /api/media/<id>). Esc closes (if no unsaved mask prompt needed). Layout: top bar (title, version strip thumbnails, compare toggle, Download, Open file, Close), left tool column, centre stage, right side chat (320px; below 900px width it becomes a bottom sheet).
Open an image: "Open file" button (hidden <input type=file accept=image/*>), drag&drop onto the stage (show a red dashed drop overlay), paste (Ctrl+V image). A file is uploaded via POST /api/upload then shown via /api/media/<media>. Empty state: centred text "Drop an image here, open a file, or describe a new image in the chat".
A new project id (random 12 [a-z0-9]) is created per opened image; all jobs send it as `project`.

## B. Canvas
Stage holds two stacked canvases at the image's natural size, scaled by CSS transform: base (the image) and mask (red #ff2d37 strokes at 55% opacity, drawn on an offscreen alpha canvas at natural size). Zoom: mouse wheel (towards cursor), buttons + / - / Fit / 100%; pan: Space+drag, middle-mouse drag, or Hand tool. Show zoom %. Fit on open.
Tools (left column, keyboard hints): Brush (B), Eraser (E), Rectangle mask (R), Hand (H); size slider 4-200 px (natural-image px) with live circular cursor preview; Undo (Ctrl+Z) / Redo (Ctrl+Shift+Z / Ctrl+Y) over mask operations (store mask snapshots as ImageData, max 40); "Clear mask"; "Invert" not required. Mask strokes use pointer events with pointer capture; smooth round strokes. No other pixel tools.
Compare: toggle shows before/after with a draggable vertical split (before = previous version, after = current).
Versions: strip of thumbnails (original, v1, v2 ...) from the project; click selects that version as current (and base for the next edit); the current one is highlighted in red. Download saves the current version (a[download] from /api/media/<id>).

## C. Side chat
History list of bubbles: user instruction (right, dark gray), Machine God replies (left, with red left border) and status/error lines. Textarea + "Apply" button (Enter sends, Shift+Enter newline). Behaviour on send:
- no image open -> POST /api/image/generate {prompt} (button reads "Create").
- image open and mask empty -> edit with `general: instruction`, regions [].
- image open and mask non-empty -> compute regions from the mask: downsample alpha to a 64x64 grid, label 8-connected non-empty cells, bounding box per component as percent of the image, merge the closest components until at most 6; send {parent: currentVersionId, instruction, regions:[{x,y,w,h,text:instruction}]}.
Quick-prompt chips above the textarea (clicking only fills the textarea, never sends): "Remove what I marked", "Replace marked area with ...", "Make it brighter", "Change background".
While a job runs: the textarea, Apply, tool buttons that change the image/mask, version clicks and file open are DISABLED (chat locked); show in the chat panel a progress block: large mm:ss elapsed timer, "about mm:ss left" countdown computed from `eta` (when elapsed > eta show "taking longer than usual (mm:ss over)" without ever cancelling or re-sending), and a thin red progress bar (indeterminate after eta). The timer ticks every 1 s from the client clock started at job start. When done: new version appears (auto-selected, stage swaps with a 200 ms fade), chat unlocks, bubble "Done in mm:ss". On error: unlock, red bubble with the exact error text, keep the mask and instruction text so the user can click Apply again deliberately.
Closing the overlay while a job runs keeps polling in the background; reopening resumes (keep state in module scope). A small floating pill "Studio: working mm:ss" appears bottom-right while a job runs and the overlay is closed; clicking reopens.

## D. Console drag & drop (any file type)
document-level dragenter/dragover/drop handling for the console pane `#mgt` (and the whole #p-mg pane): while files are dragged over, show an overlay "Drop files for Machine God" (red dashed). On drop, for each file (max 10, 50 MB each) POST /api/upload?name=...; then type into the terminal, via `S.mg.ws.send(text)` (only if S && S.mg && S.mg.ws && readyState==1; else show a toast), the text `<path> ` for each file separated by spaces, plus a leading `[files: ` ... `] ` is NOT used; just the absolute paths separated by spaces, so the user can add what to do and press Enter themselves. Never press Enter for them. Show a small toast "N file(s) uploaded: name" (auto-hides in 4 s). Image drops also appear in the media drawer (server side). Ignore drops inside the studio overlay (it has its own handler; stopPropagation there).

## Quality
Run `node --check` on studio.js. No console errors on load. Keep studio.js under ~900 lines. studio.css under 350 lines, with focus-visible rings in red.
