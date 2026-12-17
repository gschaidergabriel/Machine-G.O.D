/* MGD multimedia studio (images at any size, video from frames): viewer with brush/mask editing + side chat, and console file drops. Vanilla JS, no external deps, no eval.
   Every generation/edit is a real ChatGPT message of the owner: nothing here ever retries or sends by itself. */
(function () {
  "use strict";
  var API = "/api/image";
  var POLL_MS = 3000;
  var MAX_UNDO = 40;
  var $ = function (s, r) { return (r || document).querySelector(s); };

  function el(tag, cls, txt) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (txt != null) e.textContent = txt;
    return e;
  }
  function btn(cls, txt, title, fn) {
    var b = el("button", cls, txt);
    b.type = "button";
    if (title) b.title = title;
    if (fn) b.addEventListener("click", fn);
    return b;
  }
  function mmss(s) {
    s = Math.max(0, Math.round(s));
    return String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
  }
  function rid() {
    var a = "abcdefghijklmnopqrstuvwxyz0123456789", o = "";
    for (var i = 0; i < 12; i++) o += a[Math.floor(Math.random() * a.length)];
    return o;
  }
  function jfetch(url, opt) {
    return fetch(url, opt).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, status: r.status, j: j }; });
    });
  }

  // ---------- state ----------
  var st = {
    project: rid(), versions: [], idx: -1, tool: "brush", size: 40, zoom: 1, tx: 0, ty: 0, iw: 0, ih: 0,
    undo: [], redo: [], compare: false, job: null, open: false, spaceDown: false
  };
  var ui = {};
  var toastTimer = null;

  function toast(msg) {
    if (!ui.toast) return;
    ui.toast.textContent = msg;
    ui.toast.classList.add("mgs-visible");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { ui.toast.classList.remove("mgs-visible"); }, 4000);
  }

  function say(kind, text) {
    var b = el("div", "mgs-bubble mgs-bubble-" + kind, text);
    ui.history.appendChild(b);
    ui.history.scrollTop = ui.history.scrollHeight;
    return b;
  }

  // ---------- build UI ----------
  var SIZES = [["native", "Native (what ChatGPT makes)"], ["hd", "HD 1280x720"], ["fullhd", "Full HD 1920x1080"], ["2k", "2K 2560x1440"], ["4k", "4K 3840x2160"],
    ["square", "Square 1080x1080"], ["portrait", "Portrait / story 1080x1920"], ["banner", "Banner 1500x500"], ["custom", "Custom size..."]];
  function sizeBody() {
    var v = ui.sizeSel.value, fit = ui.fitSel.value;
    if (v === "native") return null;
    return v === "custom" ? { w: +ui.sizeW.value, h: +ui.sizeH.value, fit: fit } : { preset: v, fit: fit };
  }
  function sizeText() { var z = sizeBody(); return !z ? "native size" : z.preset ? ui.sizeSel.selectedOptions[0].textContent : z.w + "x" + z.h; }
  function build() {
    var root = el("div", "mgs-overlay mgs-hidden");
    root.id = "mgs-root";
    root.setAttribute("role", "dialog");
    root.setAttribute("aria-label", "Multimedia studio");
    ui.root = root;

    var top = el("div", "mgs-topbar");
    top.appendChild(el("span", "mgs-topbar-title", "MULTIMEDIA STUDIO"));
    ui.strip = el("div", "mgs-versions-strip");
    top.appendChild(ui.strip);
    ui.compareBtn = btn("mgs-topbar-btn mgs-compare-toggle", "Compare", "Before / after", toggleCompare);
    ui.dlBtn = btn("mgs-topbar-btn", "Download", "Download the current version", download);
    ui.openBtn = btn("mgs-topbar-btn", "Open file", "Open an image from disk", function () { ui.file.click(); });
    ui.exportBtn = btn("mgs-topbar-btn", "Export size", "Resample this version to the chosen size (no ChatGPT message)", exportSize);
    ui.videoBtn = btn("mgs-topbar-btn", "Video", "Make a video from the versions", toggleVideoPanel);
    top.appendChild(ui.compareBtn); top.appendChild(ui.dlBtn); top.appendChild(ui.exportBtn); top.appendChild(ui.videoBtn); top.appendChild(ui.openBtn);
    top.appendChild(btn("mgs-topbar-btn", "Close", "Close (Esc)", close));
    root.appendChild(top);

    var main = el("div", "mgs-main");
    var tools = el("div", "mgs-tools");
    ui.toolBtns = {};
    [["brush", "Brush", "B"], ["eraser", "Eraser", "E"], ["rect", "Rect", "R"], ["hand", "Hand", "H"]].forEach(function (t) {
      var b = btn("mgs-tool-btn", t[1], t[1] + " (" + t[2] + ")", function () { setTool(t[0]); });
      b.appendChild(el("span", "mgs-tool-hint", " " + t[2]));
      ui.toolBtns[t[0]] = b; tools.appendChild(b);
    });
    var sc = el("div", "mgs-size-control");
    ui.sizeLabel = el("span", "mgs-size-label", "Size 40");
    ui.size = el("input", "mgs-size-slider");
    ui.size.type = "range"; ui.size.min = 4; ui.size.max = 200; ui.size.value = st.size;
    ui.size.setAttribute("aria-label", "Brush size");
    ui.size.addEventListener("input", function () { st.size = +ui.size.value; ui.sizeLabel.textContent = "Size " + st.size; });
    sc.appendChild(ui.sizeLabel); sc.appendChild(ui.size); tools.appendChild(sc);
    ui.undoBtn = btn("mgs-tool-btn", "Undo", "Undo (Ctrl+Z)", undo);
    ui.redoBtn = btn("mgs-tool-btn", "Redo", "Redo (Ctrl+Shift+Z)", redo);
    ui.clearBtn = btn("mgs-tool-btn", "Clear mask", "Remove the whole mask", clearMask);
    tools.appendChild(ui.undoBtn); tools.appendChild(ui.redoBtn); tools.appendChild(ui.clearBtn);
    tools.appendChild(btn("mgs-tool-btn", "+", "Zoom in", function () { zoomBy(1.25); }));
    tools.appendChild(btn("mgs-tool-btn", "-", "Zoom out", function () { zoomBy(0.8); }));
    tools.appendChild(btn("mgs-tool-btn", "Fit", "Fit to window", fit));
    tools.appendChild(btn("mgs-tool-btn", "100%", "Actual size", function () { zoomTo(1); }));
    ui.zoomLabel = el("span", "mgs-zoom-display", "100%");
    tools.appendChild(ui.zoomLabel);
    main.appendChild(tools);

    ui.wrap = el("div", "mgs-stage-wrap");
    ui.stage = el("div", "mgs-stage");
    ui.stage.style.cssText = "position:absolute;left:0;top:0;transform-origin:0 0";
    ui.base = el("canvas", "mgs-canvas mgs-base-canvas");
    ui.mask = el("canvas", "mgs-canvas mgs-mask-canvas");
    ui.mask.style.opacity = "0.55";
    ui.cmp = el("div", "mgs-compare-overlay mgs-hidden");
    ui.cmpBefore = el("div", "mgs-compare-before");
    ui.cmpImg = el("img");
    ui.cmpBefore.appendChild(ui.cmpImg);
    ui.cmpSplit = el("div", "mgs-compare-split");
    ui.cmpSplit.style.pointerEvents = "auto";
    ui.cmp.appendChild(ui.cmpBefore); ui.cmp.appendChild(ui.cmpSplit);
    ui.stage.appendChild(ui.base); ui.stage.appendChild(ui.mask); ui.stage.appendChild(ui.cmp);
    ui.wrap.appendChild(ui.stage);
    ui.empty = el("div", "mgs-empty-state", "Drop an image here, open a file, or describe a new image in the chat");
    ui.drop = el("div", "mgs-drop-overlay mgs-hidden", "Drop the image to open it");
    ui.wrap.appendChild(ui.empty); ui.wrap.appendChild(ui.drop);
    main.appendChild(ui.wrap);

    var chat = el("div", "mgs-chat");
    chat.appendChild(el("div", "mgs-chat-header", "Talk to Machine God"));
    ui.history = el("div", "mgs-chat-history");
    chat.appendChild(ui.history);
    ui.prog = el("div", "mgs-chat-progress");
    ui.progTimer = el("div", "mgs-progress-timer", "00:00");
    ui.progEta = el("div", "mgs-progress-eta", "");
    var pb = el("div", "mgs-progress-bar"); ui.progFill = el("div", "mgs-progress-fill"); pb.appendChild(ui.progFill);
    ui.prog.appendChild(ui.progTimer); ui.prog.appendChild(ui.progEta); ui.prog.appendChild(pb);
    chat.appendChild(ui.prog);
    var bottom = el("div", "mgs-chat-bottom");
    var qp = el("div", "mgs-quick-prompts");
    ["Remove what I marked", "Replace marked area with ", "Make it brighter", "Change background"].forEach(function (t) {
      qp.appendChild(btn("mgs-quick-prompt", t.trim(), "Fills the box; nothing is sent", function () { ui.input.value = t; ui.input.focus(); }));
    });
    var sz = el("div", "mgs-size-row");
    sz.appendChild(el("span", "mgs-size-caption", "Output size"));
    ui.sizeSel = el("select", "mgs-select"); ui.sizeSel.setAttribute("aria-label", "Output size");
    SIZES.forEach(function (o) { var op = el("option", "", o[1]); op.value = o[0]; ui.sizeSel.appendChild(op); });
    ui.sizeW = el("input", "mgs-num"); ui.sizeH = el("input", "mgs-num");
    [ui.sizeW, ui.sizeH].forEach(function (i) { i.type = "number"; i.min = 16; i.max = 8192; i.value = 1920; i.style.display = "none"; });
    ui.sizeH.value = 1080;
    ui.fitSel = el("select", "mgs-select"); ui.fitSel.setAttribute("aria-label", "How the picture fills the size");
    [["cover", "fill (crop edges)"], ["contain", "fit (black bars)"]].forEach(function (o) { var op = el("option", "", o[1]); op.value = o[0]; ui.fitSel.appendChild(op); });
    ui.sizeSel.addEventListener("change", function () { var c = ui.sizeSel.value === "custom"; ui.sizeW.style.display = ui.sizeH.style.display = c ? "" : "none"; });
    [ui.sizeSel, ui.sizeW, ui.sizeH, ui.fitSel].forEach(function (e) { e.addEventListener("keydown", function (ev) { ev.stopPropagation(); }); sz.appendChild(e); });
    bottom.appendChild(sz);
    var iw = el("div", "mgs-chat-input-wrap");
    ui.input = el("textarea", "mgs-chat-input");
    ui.input.rows = 3;
    ui.input.placeholder = "Say what to create or change (mark areas with the brush first)";
    ui.input.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); apply(); }
      e.stopPropagation();
    });
    ui.apply = btn("mgs-chat-apply", "Create", "Send to ChatGPT (one real message)", apply);
    iw.appendChild(ui.input); iw.appendChild(ui.apply);
    bottom.appendChild(qp); bottom.appendChild(iw);
    chat.appendChild(bottom);
    main.appendChild(chat);
    root.appendChild(main);

    ui.file = el("input", "mgs-file-input");
    ui.file.type = "file"; ui.file.accept = "image/*";
    ui.file.addEventListener("change", function () { if (ui.file.files[0]) openFile(ui.file.files[0]); ui.file.value = ""; });
    root.appendChild(ui.file);
    document.body.appendChild(root);

    ui.cursor = el("div", "mgs-cursor-preview"); document.body.appendChild(ui.cursor);
    ui.pill = el("div", "mgs-pill", "");
    ui.pill.addEventListener("click", open); document.body.appendChild(ui.pill);

    wireStage(); wireDrop(); wireKeys();
    setTool("brush"); refreshUi();
    say("status", "Mark areas with the brush, then say what to change. Every Apply is one real ChatGPT message.");
  }

  // ---------- image loading / versions ----------
  function loadImage(url) {
    return new Promise(function (res, rej) {
      var im = new Image();
      im.onload = function () { res(im); };
      im.onerror = function () { rej(new Error("could not load the image")); };
      im.src = url;
    });
  }
  function showVersion(i) {
    var v = st.versions[i];
    if (!v) return Promise.resolve();
    return loadImage("/api/media/" + v.id).then(function (im) {
      var first = st.iw !== im.naturalWidth || st.ih !== im.naturalHeight;
      st.idx = i; st.iw = im.naturalWidth; st.ih = im.naturalHeight;
      [ui.base, ui.mask].forEach(function (c) { c.width = st.iw; c.height = st.ih; c.style.width = st.iw + "px"; c.style.height = st.ih + "px"; });
      ui.stage.style.width = st.iw + "px"; ui.stage.style.height = st.ih + "px";
      ui.base.getContext("2d").drawImage(im, 0, 0);
      st.undo = []; st.redo = [];
      ui.base.style.opacity = "0"; ui.base.style.transition = "opacity .2s";
      requestAnimationFrame(function () { ui.base.style.opacity = "1"; });
      if (first || st.zoom <= 0) fit(); else applyTransform();
      ui.empty.classList.add("mgs-hidden");
      renderStrip(); updateCompare(); refreshUi();
    });
  }
  function addVersion(id, label, select) {
    st.versions.push({ id: id, label: label });
    return select === false ? Promise.resolve() : showVersion(st.versions.length - 1);
  }
  function renderStrip() {
    ui.strip.textContent = "";
    st.versions.forEach(function (v, i) {
      var t = el("div", "mgs-version-thumb" + (i === st.idx ? " mgs-current" : ""));
      t.tabIndex = 0; t.title = i === 0 ? "Original" : "v" + i + ": " + (v.label || "");
      var im = el("img"); im.src = "/api/media/" + v.id; im.alt = t.title; t.appendChild(im);
      var go = function () { if (!st.job) showVersion(i); };
      t.addEventListener("click", go);
      t.addEventListener("keydown", function (e) { if (e.key === "Enter") go(); });
      ui.strip.appendChild(t);
    });
  }
  function openFile(f) {
    if (st.job) { toast("A job is running, wait for it"); return; }
    if (!/^image\//.test(f.type)) { toast("That is not an image"); return; }
    jfetch("/api/upload?name=" + encodeURIComponent(f.name), { method: "POST", body: f }).then(function (r) {
      if (!r.ok || !r.j.media) { say("error", "Upload failed: " + (r.j.error || r.status)); return; }
      st.project = rid(); st.versions = []; st.idx = -1;
      addVersion(r.j.media, f.name).then(function () { say("status", "Opened " + f.name); });
    }).catch(function (e) { say("error", "Upload failed: " + e.message); });
  }
  function openId(id) {
    if (st.job) return;
    st.project = rid(); st.versions = []; st.idx = -1;
    addVersion(id, "original").catch(function (e) { say("error", e.message); });
  }
  function download() {
    var v = st.versions[st.idx];
    if (!v) return;
    var a = document.createElement("a"); a.href = "/api/media/" + v.id; a.download = "studio-" + (st.idx || "original") + ".png";
    document.body.appendChild(a); a.click(); a.remove();
  }

  // ---------- view: zoom / pan ----------
  function applyTransform() {
    ui.stage.style.transform = "translate(" + st.tx + "px," + st.ty + "px) scale(" + st.zoom + ")";
    ui.zoomLabel.textContent = Math.round(st.zoom * 100) + "%";
  }
  function fit() {
    if (!st.iw) return;
    var r = ui.wrap.getBoundingClientRect();
    st.zoom = Math.min((r.width - 40) / st.iw, (r.height - 40) / st.ih, 1);
    if (!(st.zoom > 0)) st.zoom = 1;
    st.tx = (r.width - st.iw * st.zoom) / 2; st.ty = (r.height - st.ih * st.zoom) / 2;
    applyTransform();
  }
  function zoomTo(z, mx, my) {
    var r = ui.wrap.getBoundingClientRect();
    if (mx == null) { mx = r.width / 2; my = r.height / 2; }
    z = Math.max(0.05, Math.min(16, z));
    st.tx = mx - (mx - st.tx) * (z / st.zoom); st.ty = my - (my - st.ty) * (z / st.zoom); st.zoom = z;
    applyTransform();
  }
  function zoomBy(f) { zoomTo(st.zoom * f); }

  // ---------- mask ----------
  function mctx() { return ui.mask.getContext("2d"); }
  function pushUndo() {
    if (!st.iw) return;
    st.undo.push(mctx().getImageData(0, 0, st.iw, st.ih));
    if (st.undo.length > MAX_UNDO) st.undo.shift();
    st.redo = []; refreshUi();
  }
  function undo() {
    if (st.job || !st.undo.length) return;
    st.redo.push(mctx().getImageData(0, 0, st.iw, st.ih));
    mctx().putImageData(st.undo.pop(), 0, 0); refreshUi();
  }
  function redo() {
    if (st.job || !st.redo.length) return;
    st.undo.push(mctx().getImageData(0, 0, st.iw, st.ih));
    mctx().putImageData(st.redo.pop(), 0, 0); refreshUi();
  }
  function clearMask() { if (st.job || !st.iw) return; pushUndo(); mctx().clearRect(0, 0, st.iw, st.ih); refreshUi(); }
  function maskEmpty() {
    if (!st.iw) return true;
    var s = document.createElement("canvas"); s.width = 64; s.height = 64;
    var c = s.getContext("2d"); c.drawImage(ui.mask, 0, 0, 64, 64);
    var d = c.getImageData(0, 0, 64, 64).data;
    for (var i = 3; i < d.length; i += 4) if (d[i] > 8) return false;
    return true;
  }
  function maskRegions(text) {
    var N = 64, s = document.createElement("canvas"); s.width = N; s.height = N;
    var c = s.getContext("2d"); c.drawImage(ui.mask, 0, 0, N, N);
    var d = c.getImageData(0, 0, N, N).data, seen = new Uint8Array(N * N), boxes = [];
    for (var i = 0; i < N * N; i++) {
      if (seen[i] || d[i * 4 + 3] <= 8) continue;
      var q = [i], x0 = N, y0 = N, x1 = 0, y1 = 0; seen[i] = 1;
      while (q.length) {
        var k = q.pop(), x = k % N, y = (k - x) / N;
        x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
        for (var dy = -1; dy <= 1; dy++) for (var dx = -1; dx <= 1; dx++) {
          var nx = x + dx, ny = y + dy, n = ny * N + nx;
          if (nx < 0 || ny < 0 || nx >= N || ny >= N || seen[n] || d[n * 4 + 3] <= 8) continue;
          seen[n] = 1; q.push(n);
        }
      }
      boxes.push([x0, y0, x1 + 1, y1 + 1]);
    }
    while (boxes.length > 6) {
      var bi = 0, bj = 1, best = Infinity;
      for (var a = 0; a < boxes.length; a++) for (var b = a + 1; b < boxes.length; b++) {
        var ax = (boxes[a][0] + boxes[a][2]) / 2, ay = (boxes[a][1] + boxes[a][3]) / 2, bx = (boxes[b][0] + boxes[b][2]) / 2, by = (boxes[b][1] + boxes[b][3]) / 2;
        var dist = Math.hypot(ax - bx, ay - by);
        if (dist < best) { best = dist; bi = a; bj = b; }
      }
      var u = [Math.min(boxes[bi][0], boxes[bj][0]), Math.min(boxes[bi][1], boxes[bj][1]), Math.max(boxes[bi][2], boxes[bj][2]), Math.max(boxes[bi][3], boxes[bj][3])];
      boxes.splice(bj, 1); boxes[bi] = u;
    }
    return boxes.map(function (b) {
      return { x: +(b[0] / N * 100).toFixed(1), y: +(b[1] / N * 100).toFixed(1), w: +((b[2] - b[0]) / N * 100).toFixed(1), h: +((b[3] - b[1]) / N * 100).toFixed(1), text: text };
    });
  }

  // ---------- stage pointer handling ----------
  function setTool(t) {
    st.tool = t;
    Object.keys(ui.toolBtns).forEach(function (k) { ui.toolBtns[k].classList.toggle("mgs-active", k === t); });
    ui.wrap.style.cursor = t === "hand" ? "grab" : "crosshair";
    if (t === "hand") ui.cursor.classList.remove("mgs-visible");
  }
  function pos(e) {
    var r = ui.stage.getBoundingClientRect();
    return { x: (e.clientX - r.left) / st.zoom, y: (e.clientY - r.top) / st.zoom };
  }
  function wireStage() {
    var drawing = false, panning = null, last = null, snap = null, start = null;
    ui.wrap.addEventListener("wheel", function (e) {
      if (!st.iw) return;
      e.preventDefault();
      var r = ui.wrap.getBoundingClientRect();
      zoomTo(st.zoom * (e.deltaY < 0 ? 1.12 : 1 / 1.12), e.clientX - r.left, e.clientY - r.top);
    }, { passive: false });
    ui.wrap.addEventListener("pointerdown", function (e) {
      if (!st.iw || e.target === ui.cmpSplit) return;
      if (e.button === 1 || st.spaceDown || st.tool === "hand") {
        panning = { x: e.clientX, y: e.clientY, tx: st.tx, ty: st.ty }; ui.wrap.setPointerCapture(e.pointerId); e.preventDefault(); return;
      }
      if (e.button !== 0 || st.job || st.compare) return;
      pushUndo(); drawing = true; ui.wrap.setPointerCapture(e.pointerId);
      var p = pos(e); last = p; start = p;
      var c = mctx();
      if (st.tool === "rect") { snap = c.getImageData(0, 0, st.iw, st.ih); }
      else { dot(c, p); }
    });
    ui.wrap.addEventListener("pointermove", function (e) {
      if (st.iw && st.tool !== "hand" && !st.spaceDown) {
        var d = st.size * st.zoom;
        ui.cursor.style.width = ui.cursor.style.height = (st.tool === "rect" ? 12 : d) + "px";
        ui.cursor.style.left = e.clientX + "px"; ui.cursor.style.top = e.clientY + "px";
        ui.cursor.classList.add("mgs-visible");
      }
      if (panning) { st.tx = panning.tx + e.clientX - panning.x; st.ty = panning.ty + e.clientY - panning.y; applyTransform(); return; }
      if (!drawing) return;
      var p = pos(e), c = mctx();
      if (st.tool === "rect") {
        c.putImageData(snap, 0, 0); c.globalCompositeOperation = "source-over"; c.fillStyle = "#ff2d37";
        c.fillRect(Math.min(start.x, p.x), Math.min(start.y, p.y), Math.abs(p.x - start.x), Math.abs(p.y - start.y));
      } else {
        c.globalCompositeOperation = st.tool === "eraser" ? "destination-out" : "source-over";
        c.strokeStyle = "#ff2d37"; c.lineWidth = st.size; c.lineCap = "round"; c.lineJoin = "round";
        c.beginPath(); c.moveTo(last.x, last.y); c.lineTo(p.x, p.y); c.stroke(); c.globalCompositeOperation = "source-over";
      }
      last = p;
    });
    function up() { if (drawing) { drawing = false; snap = null; refreshUi(); } panning = null; }
    ui.wrap.addEventListener("pointerup", up);
    ui.wrap.addEventListener("pointercancel", up);
    ui.wrap.addEventListener("pointerleave", function () { ui.cursor.classList.remove("mgs-visible"); });
    function dot(c, p) {
      c.globalCompositeOperation = st.tool === "eraser" ? "destination-out" : "source-over";
      c.fillStyle = "#ff2d37"; c.beginPath(); c.arc(p.x, p.y, st.size / 2, 0, 6.2832); c.fill(); c.globalCompositeOperation = "source-over";
    }
    var cmpDrag = false;
    ui.cmpSplit.addEventListener("pointerdown", function (e) { cmpDrag = true; ui.cmpSplit.setPointerCapture(e.pointerId); e.stopPropagation(); });
    ui.cmpSplit.addEventListener("pointermove", function (e) {
      if (!cmpDrag) return;
      var r = ui.stage.getBoundingClientRect(), f = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
      ui.cmpBefore.style.width = f * 100 + "%"; ui.cmpSplit.style.left = "calc(" + f * 100 + "% - 2px)";
    });
    ui.cmpSplit.addEventListener("pointerup", function () { cmpDrag = false; });
  }

  // ---------- compare ----------
  function toggleCompare() { st.compare = !st.compare; updateCompare(); }
  function updateCompare() {
    var prev = st.versions[st.idx - 1], on = st.compare && !!prev;
    ui.cmp.classList.toggle("mgs-hidden", !on);
    ui.compareBtn.classList.toggle("mgs-active", st.compare);
    if (st.compare && !prev && st.idx >= 0) toast("No earlier version to compare with yet");
    if (!on) return;
    ui.cmpImg.src = "/api/media/" + prev.id;
    ui.cmpImg.style.cssText = "width:" + st.iw + "px;height:" + st.ih + "px;object-fit:fill;max-width:none";
    ui.cmpBefore.style.width = "50%"; ui.cmpSplit.style.left = "calc(50% - 2px)";
  }

  // ---------- jobs ----------
  function lock(on) {
    [ui.input, ui.apply, ui.openBtn, ui.undoBtn, ui.redoBtn, ui.clearBtn, ui.exportBtn, ui.videoBtn, ui.sizeSel, ui.sizeW, ui.sizeH, ui.fitSel].forEach(function (e) { e.disabled = on; });
    Object.keys(ui.toolBtns).forEach(function (k) { ui.toolBtns[k].disabled = on && k !== "hand"; });
    ui.strip.style.pointerEvents = on ? "none" : "";
    ui.prog.classList.toggle("mgs-visible", on);
    ui.root.setAttribute("aria-busy", on ? "true" : "false");
  }
  function refreshUi() {
    ui.apply.textContent = st.iw ? "Apply" : "Create";
    if (!st.job) {
      ui.undoBtn.disabled = !st.undo.length; ui.redoBtn.disabled = !st.redo.length;
      ui.dlBtn.disabled = st.idx < 0; ui.clearBtn.disabled = !st.iw; ui.exportBtn.disabled = !st.iw;
    }
  }
  function apply() {
    if (st.job) return;
    var text = ui.input.value.trim();
    if (!text) { toast("Write what you want first"); return; }
    var body, path, kind;
    if (!st.iw) { kind = "generate"; path = API + "/generate"; body = { prompt: text, project: st.project }; }
    else {
      kind = "edit"; path = API + "/edit";
      var regs = maskEmpty() ? [] : maskRegions(text);
      body = { parent: st.versions[st.idx].id, instruction: text, general: regs.length ? "" : text, regions: regs, project: st.project };
    }
    body.size = sizeBody();
    ui.input.value = "";
    startJob(kind, path, body, text, text + (kind === "edit" ? (body.regions.length ? "  [" + body.regions.length + " marked area(s)]" : "  [whole image]") : "") + (body.size ? "  [" + sizeText() + "]" : ""));
  }
  function startJob(kind, path, body, text, shown) {
    say("user", shown);
    st.job = { kind: kind, t0: Date.now(), eta: 0, id: null, label: text };
    lock(true); tick();
    jfetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then(function (r) {
      if (!r.ok || !r.j.job) { failJob(r.j.error || ("HTTP " + r.status), text); return; }
      st.job.id = r.j.job; st.job.eta = r.j.eta || 70; poll();
    }).catch(function (e) { failJob("Console not reachable: " + e.message, text); });
  }
  function failJob(msg, text) {
    clearTimeout(st.job && st.job.timer); clearTimeout(st.job && st.job.pt);
    st.job = null; lock(false); refreshUi(); ui.pill.classList.remove("mgs-visible");
    say("error", msg);
    if (text && !ui.input.value) ui.input.value = text;      // kept so the user can press Apply again on purpose
  }
  function tick() {
    var j = st.job; if (!j) return;
    var el_ = (Date.now() - j.t0) / 1000;
    ui.progTimer.textContent = mmss(el_);
    if (j.eta) {
      var left = j.eta - el_;
      ui.progEta.textContent = left > 0 ? "about " + mmss(left) + " left" : "taking longer than usual (" + mmss(-left) + " over), still waiting";
      ui.progFill.classList.toggle("mgs-indeterminate", left <= 0);
      if (left > 0) ui.progFill.style.width = Math.min(100, el_ / j.eta * 100) + "%";
    } else ui.progEta.textContent = "starting...";
    ui.pill.textContent = "Studio: working " + mmss(el_);
    ui.pill.classList.toggle("mgs-visible", !st.open);
    j.timer = setTimeout(tick, 1000);
  }
  function poll() {
    var j = st.job; if (!j) return;
    j.pt = setTimeout(function () {
      jfetch(API + "/job/" + j.id).then(function (r) {
        if (st.job !== j) return;
        if (r.j.status === "running") return poll();
        var secs = (Date.now() - j.t0) / 1000;
        if (r.j.status === "done" && r.j.media) {
          clearTimeout(j.timer); st.job = null; lock(false); ui.pill.classList.remove("mgs-visible");
          if (r.j.mime === "video/mp4") { showVideo(r.j.media); say("assistant", "Video ready (" + (r.j.size || "") + ") in " + mmss(secs) + ". It is also in the Media drawer."); return; }
          addVersion(r.j.media, j.label).then(function () {
            say("assistant", "Done in " + mmss(secs) + ". New version v" + (st.versions.length - 1) + (r.j.size ? ", " + r.j.size : "") + "." +
              (r.j.upscaled ? " It is larger than ChatGPT's native size, so it was upscaled: sharper edges, no new detail." : ""));
          });
        } else failJob(r.j.error || "The job failed (HTTP " + r.status + ")", j.label);
      }).catch(function (e) { failJob("Lost contact with the console: " + e.message + ". The job may still be running; check the Media drawer before asking again.", j.label); });
    }, POLL_MS);
  }

  // ---------- export size, video ----------
  function exportSize() {
    if (st.job || !st.iw) return;
    var z = sizeBody();
    if (!z) { toast("Pick an output size first"); return; }
    startJob("resize", API + "/resize", { parent: st.versions[st.idx].id, size: z, project: st.project }, "resized " + sizeText(), "Export v" + st.idx + " at " + sizeText());
  }
  function toggleVideoPanel() {
    if (!ui.vp) {
      var vp = el("div", "mgs-video-panel mgs-hidden");
      ui.vpList = el("div", "mgs-video-frames");
      var row = el("div", "mgs-size-row");
      ui.vSecs = el("input", "mgs-num"); ui.vSecs.type = "number"; ui.vSecs.min = 0.5; ui.vSecs.max = 20; ui.vSecs.step = 0.5; ui.vSecs.value = 3;
      ui.vFps = el("select", "mgs-select"); [24, 30, 60].forEach(function (n) { var o = el("option", "", n + " fps"); o.value = n; ui.vFps.appendChild(o); }); ui.vFps.value = 30;
      ui.vMotion = el("select", "mgs-select"); [["zoom", "slow zoom (Ken Burns)"], ["none", "still"]].forEach(function (o) { var op = el("option", "", o[1]); op.value = o[0]; ui.vMotion.appendChild(op); });
      [ui.vSecs, ui.vFps, ui.vMotion].forEach(function (e) { e.addEventListener("keydown", function (ev) { ev.stopPropagation(); }); });
      row.appendChild(el("span", "mgs-size-caption", "seconds per frame")); row.appendChild(ui.vSecs); row.appendChild(ui.vFps); row.appendChild(ui.vMotion);
      var go = btn("mgs-chat-apply", "Make video", "Builds an MP4 on the host with ffmpeg at the chosen output size (Full HD if native). No ChatGPT message.", makeVideo);
      vp.appendChild(el("div", "mgs-chat-header", "Video from frames (tick, in order)")); vp.appendChild(ui.vpList); vp.appendChild(row);
      vp.appendChild(el("div", "mgs-size-caption", "Size comes from Output size on the right. There is no AI video generator here: frames are your versions, motion and fades are added by ffmpeg."));
      var br = el("div", "mgs-size-row"); br.appendChild(go); br.appendChild(btn("mgs-topbar-btn", "Close", "", function () { vp.classList.add("mgs-hidden"); })); vp.appendChild(br);
      ui.vp = vp; ui.wrap.appendChild(vp);
    }
    ui.vpList.textContent = "";
    st.versions.forEach(function (v, i) {
      var lab = el("label", "mgs-video-frame"), cb = el("input"); cb.type = "checkbox"; cb.checked = true; cb.dataset.id = v.id;
      var im = el("img"); im.src = "/api/media/" + v.id;
      lab.appendChild(cb); lab.appendChild(im); lab.appendChild(el("span", "", i === 0 ? "original" : "v" + i)); ui.vpList.appendChild(lab);
    });
    ui.vp.classList.toggle("mgs-hidden");
  }
  function makeVideo() {
    if (st.job) return;
    var ids = [].map.call(ui.vpList.querySelectorAll("input:checked"), function (c) { return c.dataset.id; });
    if (!ids.length) { toast("Tick at least one frame"); return; }
    if (ids.length * (+ui.vSecs.value || 3) > 60) { toast("At most 60 seconds in total"); return; }
    ui.vp.classList.add("mgs-hidden");
    startJob("video", API + "/video", { frames: ids, size: sizeBody(), secs: +ui.vSecs.value || 3, fps: +ui.vFps.value, motion: ui.vMotion.value, title: "video " + ids.length + " frames" },
      "video", "Make video: " + ids.length + " frame(s), " + (+ui.vSecs.value || 3) + " s each, " + (sizeBody() ? sizeText() : "Full HD"));
  }
  function showVideo(id) {
    if (!ui.vid) {
      ui.vid = el("div", "mgs-video-overlay mgs-hidden");
      ui.vidEl = el("video"); ui.vidEl.controls = true; ui.vidEl.loop = true;
      ui.vidDl = el("a", "mgs-topbar-btn", "Download MP4");
      ui.vid.appendChild(ui.vidEl); ui.vid.appendChild(ui.vidDl);
      ui.vid.appendChild(btn("mgs-topbar-btn", "Close video", "", function () { ui.vidEl.pause(); ui.vid.classList.add("mgs-hidden"); }));
      ui.wrap.appendChild(ui.vid);
    }
    ui.vidEl.src = "/api/media/" + id; ui.vidDl.href = "/api/media/" + id; ui.vidDl.download = "studio-video.mp4";
    ui.vid.classList.remove("mgs-hidden"); ui.vidEl.play().catch(function () {});
  }

  // ---------- open / close ----------
  function open(id) {
    if (!ui.root) build();
    st.open = true; ui.root.classList.remove("mgs-hidden"); ui.pill.classList.remove("mgs-visible");
    if (typeof id === "string" && id) openId(id);
    else if (st.iw) fit();
    setTimeout(function () { ui.input.focus(); }, 50);
  }
  function close() {
    if (!ui.root) return;
    st.open = false; ui.root.classList.add("mgs-hidden"); ui.cursor.classList.remove("mgs-visible");
  }

  // ---------- drops inside the studio, paste, keys ----------
  function isFiles(e) { return e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types || [], "Files") >= 0; }
  function wireDrop() {
    var n = 0;
    ui.wrap.addEventListener("dragenter", function (e) { if (!isFiles(e)) return; e.preventDefault(); e.stopPropagation(); n++; ui.drop.classList.remove("mgs-hidden"); });
    ui.wrap.addEventListener("dragover", function (e) { if (isFiles(e)) { e.preventDefault(); e.stopPropagation(); } });
    ui.wrap.addEventListener("dragleave", function (e) { if (isFiles(e) && --n <= 0) { n = 0; ui.drop.classList.add("mgs-hidden"); } });
    ui.wrap.addEventListener("drop", function (e) {
      if (!isFiles(e)) return;
      e.preventDefault(); e.stopPropagation(); n = 0; ui.drop.classList.add("mgs-hidden");
      var f = e.dataTransfer.files[0]; if (f) openFile(f);
    });
    document.addEventListener("paste", function (e) {
      if (!st.open || !e.clipboardData) return;
      for (var i = 0; i < e.clipboardData.items.length; i++) {
        var it = e.clipboardData.items[i];
        if (it.kind === "file" && /^image\//.test(it.type)) { openFile(it.getAsFile()); e.preventDefault(); return; }
      }
    });
  }
  function wireKeys() {
    document.addEventListener("keydown", function (e) {
      if (!st.open) return;
      var typing = /^(TEXTAREA|INPUT)$/.test((e.target.tagName || ""));
      if (e.key === "Escape") { close(); e.stopPropagation(); return; }
      if (e.key === " " && !typing) { st.spaceDown = true; e.preventDefault(); return; }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); e.shiftKey ? redo() : undo(); return; }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") { e.preventDefault(); redo(); return; }
      if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
      var m = { b: "brush", e: "eraser", r: "rect", h: "hand" }[e.key.toLowerCase()];
      if (m && !st.job) setTool(m);
    }, true);
    document.addEventListener("keyup", function (e) { if (e.key === " ") st.spaceDown = false; });
    window.addEventListener("resize", function () { if (st.open && st.iw) fit(); });
  }

  // ---------- console integration: toolbar button, lightbox button, file drops ----------
  function addToolbarButton() {
    var tries = 0;
    (function try_() {
      var bar = $("#tbar"), media = $("#tmedia");
      if (bar && !$("#tstudio")) {
        var b = btn("", "Studio", "AI image studio: create and edit images with ChatGPT", function () { open(); });
        b.id = "tstudio";
        bar.insertBefore(b, media ? media.nextSibling : null);
      } else if (!bar && tries++ < 50) setTimeout(try_, 200);
    })();
  }
  function watchLightbox() {
    new MutationObserver(function () {
      var lb = $("#mgd-lightbox"), img = lb && $("img", lb);
      if (!img || $(".mgs-open-btn", lb)) return;
      var m = /\/api\/media\/([A-Za-z0-9_-]+)/.exec(img.getAttribute("src") || "");
      if (!m) return;
      var b = btn("mgs-topbar-btn mgs-open-btn", "Open in Studio", "Edit this image", function () { lb.remove(); open(m[1]); });
      b.style.cssText = "position:absolute;top:14px;right:64px;z-index:2";
      lb.appendChild(b);
    }).observe(document.body, { childList: true });
  }
  function consoleDrops() {
    var pane = $("#p-mg"), depth = 0, ov = null;
    if (!pane) return;
    function inStudio(e) { return st.open || (e.target.closest && e.target.closest("#mgs-root")); }
    function show(on) {
      if (on && !ov) {
        if (getComputedStyle(pane).position === "static") pane.style.position = "relative";
        ov = el("div", "mgs-drop-overlay", "Drop files for Machine God");
        ov.style.zIndex = "50"; ov.style.pointerEvents = "none"; pane.appendChild(ov);
      } else if (!on && ov) { ov.remove(); ov = null; }
    }
    pane.addEventListener("dragenter", function (e) { if (isFiles(e) && !inStudio(e)) { e.preventDefault(); depth++; show(true); } });
    pane.addEventListener("dragover", function (e) { if (isFiles(e) && !inStudio(e)) e.preventDefault(); });
    pane.addEventListener("dragleave", function (e) { if (isFiles(e) && --depth <= 0) { depth = 0; show(false); } });
    pane.addEventListener("drop", function (e) {
      if (!isFiles(e) || inStudio(e)) return;
      e.preventDefault(); depth = 0; show(false);
      var files = Array.prototype.slice.call(e.dataTransfer.files, 0, 10);
      Promise.all(files.map(function (f) {
        if (f.size > 50 * 1024 * 1024) { toast(f.name + " is over 50 MB, skipped"); return null; }
        return jfetch("/api/upload?name=" + encodeURIComponent(f.name), { method: "POST", body: f }).then(function (r) { return r.ok ? r.j : (toast(f.name + ": " + (r.j.error || r.status)), null); }).catch(function () { return null; });
      })).then(function (rs) {
        rs = rs.filter(Boolean); if (!rs.length) return;
        var ws = null; try { ws = S.mg.ws; } catch (x) { ws = null; }
        if (ws && ws.readyState === 1) {
          ws.send(rs.map(function (r) { return r.path; }).join(" ") + " ");
          toast(rs.length + " file(s) uploaded: " + rs.map(function (r) { return r.name; }).join(", ") + ". Say what to do with them.");
        } else toast(rs.length + " file(s) uploaded to " + rs[0].path.replace(/\/[^/]*$/, "") + " but the console is not connected");
      });
    });
  }

  window.mgdStudio = { open: open, close: close };
  function init() {
    if (!ui.toast) { ui.toast = el("div", "mgs-toast"); ui.toast.setAttribute("role", "status"); document.body.appendChild(ui.toast); }
    addToolbarButton(); watchLightbox(); consoleDrops();
  }
  document.readyState !== "loading" ? init() : document.addEventListener("DOMContentLoaded", init);
})();
