/* Banner dissolve. The console TUI draws its welcome art (a braille-dot monster) into the terminal buffer. On the first keystroke the art turns to
   ash, a red scan line sweeps across it, and the whole static welcome block (art, title, version, tips) collapses, so the chat starts at the very top.
   Everything is visual only: the TUI's own cursor maths never changes. No storage, no network, no external URLs. */
(function () {
  "use strict";
  var BRAILLE = /[⠀-⣿]/g, LIVE = /^\s*❯/;
  var DUR = 1500, REDUCED = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  var st = { term: null, mkA: null, mkB: null, mkS: null, phase: "idle", ghost: false, gone: false, canvas: null, timer: 0 };
  var PAL = ["#000000", "#cd3131", "#0dbc79", "#e5e510", "#2472c8", "#bc3fbc", "#11a8cd", "#e5e5e5", "#666666", "#f14c4c", "#23d18b", "#f5f543", "#3b8eea", "#d670d6", "#29b8db", "#ffffff"];

  function hex(n) { return ("0" + n.toString(16)).slice(-2); }
  function color(cell) {            // foreground colour of one buffer cell as #rrggbb
    try {
      if (cell.isFgRGB()) { var v = cell.getFgColor(); return "#" + hex(v >> 16 & 255) + hex(v >> 8 & 255) + hex(v & 255); }
      if (cell.isFgPalette()) {
        var c = cell.getFgColor();
        if (c < 16) return PAL[c];
        if (c >= 232) { var g = 8 + (c - 232) * 10; return "#" + hex(g) + hex(g) + hex(g); }
        c -= 16; var lv = [0, 95, 135, 175, 215, 255];
        return "#" + hex(lv[Math.floor(c / 36) % 6]) + hex(lv[Math.floor(c / 6) % 6]) + hex(lv[c % 6]);
      }
    } catch (e) { /* fall through */ }
    return "#e8e8ec";
  }
  function lineText(buf, i) { var l = buf.getLine(i); return l ? l.translateToString(true) : ""; }

  // the live welcome: last run of >= 6 consecutive braille lines near the bottom of the buffer, plus the static lines under it up to the first card or prompt
  function findBlock(term) {
    var buf = term.buffer.active, from = Math.max(0, buf.length - 160), run = null, best = null, i;
    for (i = from; i < buf.length; i++) {
      var m = lineText(buf, i).match(BRAILLE);
      if (m && m.length >= 10) { if (!run) run = { a: i, b: i }; else run.b = i; }
      else { if (run && run.b - run.a >= 5) best = run; run = null; }
    }
    if (run && run.b - run.a >= 5) best = run;
    if (!best) return null;
    var last = best.b;
    for (i = best.b + 1; i < Math.min(buf.length, best.b + 30); i++) {
      var t = lineText(buf, i);
      if (LIVE.test(t)) break;
      last = i;
    }
    while (last > best.b && !lineText(buf, last).trim()) last--;
    return { a: best.a, b: best.b, s: last };
  }
  function mark(term, line) {
    var buf = term.buffer.active, mk = term.registerMarker(line - (buf.baseY + buf.cursorY));
    return mk || null;
  }
  function alive(mk) { return mk && !mk.isDisposed && mk.line >= 0; }

  function reconcile() {           // map viewport rows to buffer lines and apply the ghost / gone classes
    var term = st.term; if (!term || !term.element) return;
    var rows = term.element.querySelectorAll(".xterm-rows > div"), vy = term.buffer.active.viewportY, i, ln, el;
    var hasA = alive(st.mkA), hasB = alive(st.mkB), hasS = alive(st.mkS);
    for (i = 0; i < rows.length; i++) {
      el = rows[i]; ln = vy + i;
      el.classList.toggle("mgd-ghost", !!(st.ghost && !st.gone && hasA && hasB && ln >= st.mkA.line && ln <= st.mkB.line));
      el.classList.toggle("mgd-gone", !!(st.gone && hasA && hasS && ln >= st.mkA.line && ln <= st.mkS.line));
    }
  }
  function reset() {
    if (st.canvas && st.canvas.parentNode) st.canvas.parentNode.removeChild(st.canvas);
    clearTimeout(st.timer);
    st.mkA = st.mkB = st.mkS = null; st.phase = "idle"; st.ghost = st.gone = false; st.canvas = null;
    reconcile();
  }

  function particles(term, blk, w, h) {
    var buf = term.buffer.active, vy = buf.viewportY, cw = w / term.cols, rh = h / term.rows, out = [], cell = buf.getNullCell(), r, c, line, ch, bits, k;
    var DOT = [[0, 0, 1], [0, 1, 2], [0, 2, 4], [1, 0, 8], [1, 1, 16], [1, 2, 32], [0, 3, 64], [1, 3, 128]];
    for (r = Math.max(blk.a, vy); r <= Math.min(blk.b, vy + term.rows - 1); r++) {
      line = buf.getLine(r); if (!line) continue;
      for (c = 0; c < term.cols; c++) {
        var cc = line.getCell(c, cell); if (!cc) continue;
        ch = cc.getChars(); if (!ch) continue;
        bits = ch.charCodeAt(0) - 0x2800; if (bits <= 0 || bits > 255) continue;
        var col = color(cc);
        for (k = 0; k < 8; k++) {
          if (!(bits & DOT[k][2])) continue;
          var x = c * cw + (DOT[k][0] + .5) * cw / 2, y = (r - vy) * rh + (DOT[k][1] + .5) * rh / 4;
          out.push({ x: x, y: y, col: col, d: (x / w) * .5 + (y / h) * .25 + Math.random() * .25, vx: 26 + Math.random() * 110, vy: -(18 + Math.random() * 120), s: 1 + Math.random() * 1.4 });
        }
      }
    }
    return out;
  }

  function finish() {
    if (st.canvas && st.canvas.parentNode) st.canvas.parentNode.removeChild(st.canvas);
    st.canvas = null; st.ghost = true; st.gone = true; st.phase = "done"; reconcile();
    try { if (typeof S !== "undefined" && S.mg && S.mg.send) setTimeout(S.mg.send, 450); } catch (e) { /* ignore */ }
  }

  function run() {
    var term = st.term; if (!term || st.phase !== "armed") return;
    refresh(); st.phase = "run"; st.ghost = true;
    var scr = term.element.querySelector(".xterm-screen");
    if (REDUCED || !scr || !scr.clientWidth) { reconcile(); setTimeout(finish, 60); return; }
    var w = scr.clientWidth, h = scr.clientHeight, dpr = Math.min(2, window.devicePixelRatio || 1);
    var blk = { a: st.mkA.line, b: st.mkB.line }, P = particles(term, blk, w, h);
    var cv = document.createElement("canvas"); cv.id = "dsv";
    cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr);
    cv.style.cssText = "left:" + scr.offsetLeft + "px;top:" + scr.offsetTop + "px;width:" + w + "px;height:" + h + "px";
    term.element.appendChild(cv); st.canvas = cv; reconcile();
    var g = cv.getContext("2d"), t0 = performance.now();
    st.timer = setTimeout(finish, DUR + 400);          // hard stop even if the page is throttled
    (function frame(now) {
      if (st.phase !== "run") return;
      var p = Math.min(1, (now - t0) / DUR), i, q, a, lp, x, y;
      g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h);
      for (i = 0; i < P.length; i++) {
        q = P[i]; lp = (p - q.d * .55) / .45;
        if (lp <= 0) { g.fillStyle = q.col; g.fillRect(q.x, q.y, q.s, q.s); continue; }
        if (lp >= 1) continue;
        a = 1 - lp; x = q.x + q.vx * lp * lp * 1.4 * (DUR / 1000); y = q.y + q.vy * lp * (DUR / 1000);
        g.globalAlpha = a * a; g.fillStyle = lp < .35 ? "#ff2d37" : (lp < .7 ? "#a3202a" : "#3a3f48");
        g.fillRect(x, y, q.s * (1 - lp * .6), q.s * (1 - lp * .6));
      }
      g.globalAlpha = 1;
      var fx = (p * 1.15 - .05) * w * .5;              // scan line sweeping along the diagonal front
      if (p < .95) { var gr = g.createLinearGradient(fx - 40, 0, fx + 4, 0); gr.addColorStop(0, "rgba(255,45,55,0)"); gr.addColorStop(1, "rgba(255,45,55,.55)"); g.fillStyle = gr; g.fillRect(fx - 40, 0, 44, h); }
      if (p < 1) requestAnimationFrame(frame); else finish();
    })(t0);
  }

  function refresh() {             // the TUI keeps drawing after arming: keep the end markers on the real end of the welcome block
    var blk = findBlock(st.term);
    if (!blk || !alive(st.mkA) || Math.abs(blk.a - st.mkA.line) > 2) return;
    if (!alive(st.mkB) || st.mkB.line !== blk.b) { if (st.mkB) st.mkB.dispose(); st.mkB = mark(st.term, blk.b); }
    if (!alive(st.mkS) || st.mkS.line !== blk.s) { if (st.mkS) st.mkS.dispose(); st.mkS = mark(st.term, blk.s); }
  }
  function arm() {
    var term = st.term; if (!term || st.phase !== "idle") return;
    var blk = findBlock(term); if (!blk) return;
    st.mkA = mark(term, blk.a); st.mkB = mark(term, blk.b); st.mkS = mark(term, blk.s);
    if (st.mkA && st.mkB && st.mkS) st.phase = "armed"; else reset();
  }
  function typed(d) { return typeof d === "string" && d.length > 0 && d.charCodeAt(0) >= 32 && d.charCodeAt(0) !== 127; }

  function attach(term) {
    st.term = term; term.__dsv = true;
    term.onData(function (d) { if (st.phase === "armed" && typed(d)) run(); });
    term.onRender(reconcile);
    term.onWriteParsed(function () { clearTimeout(attach.t); attach.t = setTimeout(tick, 120); });
  }
  function tick() {
    var term = st.term; if (!term) return;
    if (st.phase !== "idle" && !(alive(st.mkA) && alive(st.mkB) && alive(st.mkS))) reset();   // terminal was reset or the art scrolled out of the buffer
    if (st.phase === "idle") arm(); else if (st.phase === "armed") refresh();
  }
  setInterval(function () {
    try {
      var t = typeof S !== "undefined" && S.mg && S.mg.term;
      if (t && t !== st.term) { reset(); attach(t); }
      tick();
    } catch (e) { /* the page is still booting */ }
  }, 400);

  window.MGDDissolve = { trigger: function () { if (st.phase === "armed") run(); }, state: function () { return st.phase; } };
})();
