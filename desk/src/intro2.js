/* Machine God Desk — intro v2 "BREAKOUT" (WebGL2).
   The ASCII skull of the banner prints like a terminal banner, fights its way out of the banner with its cable
   tentacles, eats a few computers, punches a hole into the screen and pulls the UI panels out of that hole.
   The simulation (createSim) is pure and separate from GL/DOM, so node can test it and render it offline.
   Contract unchanged: window.MGIntro = { play(opts), skip(), state }. Falls back to the canvas2D intro (intro.js)
   on reduced motion, #nointro or missing WebGL2. No network, no dependencies. */
(function (root) {
  'use strict';
  var PI = Math.PI, TAU = PI * 2;
  function sat(x) { return x < 0 ? 0 : x > 1 ? 1 : x; }
  function clamp(x, a, b) { return x < a ? a : x > b ? b : x; }
  function lerp(a, b, t) { return a + (b - a) * t; }
  function ramp(t, a, b) { return sat((t - a) / (b - a)); }
  function eOut(u) { u = 1 - u; return 1 - u * u * u; }
  function eIn(u) { return u * u * u; }
  function eIO(u) { return u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2; }
  function eBack(u, s) { u -= 1; return 1 + u * u * ((s + 1) * u + s); }
  function rng(a) { return function () { a |= 0; a = a + 0x6D2B79F5 | 0; var t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }

  /* the skull of the banner (hero.gif), one character per '+' cell: 1-9 brightness, r/R red eye */
  var SK = [
    '                                       ',
    '        97977779797777779797777        ',
    '       74 44 447 44 44 447444 47       ',
    '      94444  4444  7 47 44447 447      ',
    '     9    44444444 7 444477      7     ',
    '   77999777777777  7 477777799977777   ',
    '   74  444 7444 44 7 444 444  444 77   ',
    '   94474474 44 44  7 44 44 4474474 7   ',
    '   7447474 4 4 4 4 7 444444447474 49   ',
    '   79777797777977  7 497977977779777   ',
    '   9444 444 447 44 7 4 444 444 444 7   ',
    '   7444           444            447   ',
    '  77444           444           44477  ',
    '   9744  rrRRRrr    4  rrRRRrr  4  9   ',
    '  47 74   rRRRr   44    rRRRr   44494  ',
    '   74 4    RRR    74     RRR   44 47   ',
    '   94 4 4         444          4 477   ',
    '  474 44 4        4 4        44 47474  ',
    '  47 4447 444  444   47 444 4447 4474  ',
    '  4 744444447   44   447   44444447 4  ',
    '  4 474444      7     4444444444474 4  ',
    '  4 4 7  4444 744     44  4444  7 4 4  ',
    '    4  977977777       977797797  4 4  ',
    '  7 7   774 4 4474 4 4444 4 447   7 7  ',
    '         79777797 444477979777         ',
    '         9477 77 77 77 77 7747         ',
    '         7477 77 77 77 77 7779         ',
    '         74                  9         ',
    '         7477 77 77 77 77 77 9         ',
    '         7 77 77 77 77 77 77 9         ',
    '          7 44 44 44 44 44 47          ',
    '           7 4 4 4 4 4 4 447           ',
    '            74 44 4 44 4  7            ',
    '             7  44  44  47             '
  ];
  var FONT = {
    M: ['10001', '11011', '10101', '10101', '10001', '10001', '10001'], A: ['01110', '10001', '10001', '11111', '10001', '10001', '10001'],
    C: ['01111', '10000', '10000', '10000', '10000', '10000', '01111'], H: ['10001', '10001', '10001', '11111', '10001', '10001', '10001'],
    I: ['11111', '00100', '00100', '00100', '00100', '00100', '11111'], N: ['10001', '11001', '10101', '10011', '10001', '10001', '10001'],
    E: ['11111', '10000', '10000', '11110', '10000', '10000', '11111'], G: ['01111', '10000', '10000', '10111', '10001', '10001', '01111'],
    O: ['01110', '10001', '10001', '10001', '10001', '10001', '01110'], D: ['11110', '10001', '10001', '10001', '10001', '10001', '11110'],
    '.': ['0', '0', '0', '0', '0', '0', '1'], ' ': ['000', '000', '000', '000', '000', '000', '000']
  };
  /* the prey: # case, = text on the screen, . dark fill, o status light */
  var COMPS = [
    ['#############', '#...........#', '#.==.===.=..#', '#...........#', '#.===.==....#', '#.=.........#', '#############', '     ###     ', '   #######   '],
    ['  ###########  ', '  #.........#  ', '  #.==.===..#  ', '  #.=.......#  ', '  #.===.=...#  ', '  ###########  ', ' ############# ', '###############'],
    ['#########', '#.......#', '#.=====.#', '#.......#', '#.=====.#', '#.......#', '#.o...o.#', '#.......#', '#.=====.#', '#.......#', '#########']
  ];
  var T = { print: 0, struggle: 0.9, free: 2.2, feed: 2.9, punch: 5.3, hit: 5.62, pull: 6.0, retreat: 7.95, done: 9.4 };
  // tentacle roots on the skull: column, row, resting direction (rad, y down)
  var ANCH = [[3, 20, 2.97], [4, 23, 2.44], [9, 29, 2.0], [14, 32, 1.71], [24, 32, 1.43], [29, 29, 1.13], [34, 23, 0.70], [35, 20, 0.17]];
  var MEAL_TENT = [1, 6, 2, 5, 3];
  var MEAL_HOME = [[0.13, 0.38], [0.87, 0.36], [0.12, 0.76], [0.88, 0.78], [0.5, 0.89]];
  var RIM = [[0, 3.23], [2, 4.05], [5, 5.38], [7, 6.20]];
  var CARRY = [1, 6, 3, 4];          // tentacle for card rail, hdr, pill, ct
  var CARD_RAD = [20, 20, 28, 6];
  var CAP = 2600, MAXP = 9000;

  function createSim(W, H, R, seed) {
    R = R || {};
    var rnd = rng(seed || 7), M = Math.min(W, H);
    var hdr = R.hdr || { x: 10, y: 10, w: W - 20, h: Math.min(128, H * 0.16) };
    var emb = R.emblem || { x: hdr.x + 24, y: hdr.y + hdr.h * 0.15, w: hdr.h * 0.7, h: hdr.h * 0.7 };
    var slots = [R.rail || null, R.hdr ? hdr : null, R.pill || null, R.ct || null];
    var P0 = [hdr.x + hdr.w * 0.74, hdr.y + hdr.h * 0.5], p0 = hdr.h * 0.92 / 34;
    var P1 = [W * 0.5, H * 0.40], p1 = M * 0.44 / 34;
    var P2 = [W * 0.5, H * 0.24], p2 = p1 * 0.74;
    var P3 = [emb.x + emb.w / 2, emb.y + emb.h / 2], p3 = emb.h / 34;
    var HC = [W * 0.5, H * 0.63], R0 = M * 0.10, R1 = M * 0.165;
    var t = 0, ei = 0;

    /* ----- schedule ----- */
    var mealG = [], eatT = [], cardTd = [], cardTe = [], cardTl = [], j, c;
    for (j = 0; j < MEAL_TENT.length; j++) { mealG.push(T.feed + j * 0.44); eatT.push(T.feed + j * 0.44 + 0.56); }
    for (c = 0; c < 4; c++) { cardTd.push(T.pull + c * 0.38); cardTe.push(T.pull + c * 0.38 + 0.18); cardTl.push(T.pull + c * 0.38 + 0.73); }
    var tlLast = cardTl[3], tlFirst = 1e9;
    for (c = 0; c < 4; c++) if (slots[c] && cardTl[c] < tlFirst) tlFirst = cardTl[c];
    var SLAMS = [1.2, 1.5, 1.8, 2.05];
    var shakeImp = [[T.free, 14], [T.punch, 6], [T.punch + 0.09, 6], [T.punch + 0.18, 6], [T.hit, 22], [8.62, 4]];
    var bumpImp = [[T.free + 0.6, 0.05], [T.punch, 0.12]], flareImp = [[T.free, 1.2], [T.punch, 1.4], [T.hit, 1.0]];
    var flashImp = [[T.free, 0.28], [T.hit, 0.55], [8.62, 0.10]];
    var ringEv = [[T.free, 0, 1], [T.hit, 2, 1.3]];   // time, centre (0 skull, 1 mouth, 2 hole), strength
    SLAMS.forEach(function (s) { shakeImp.push([s, 5]); flareImp.push([s, 0.5]); ringEv.push([s, 0, 0.45]); });
    eatT.forEach(function (e) { shakeImp.push([e, 8]); bumpImp.push([e, 0.09]); flareImp.push([e, 1.1]); flashImp.push([e, 0.07]); ringEv.push([e, 1, 0.7]); });
    ringEv.sort(function (a, b) { return a[0] - b[0]; });
    for (c = 0; c < 4; c++) if (slots[c]) shakeImp.push([cardTl[c], c === 3 ? 9 : 5]);
    function imp(list, tt, k) { var s = 0; for (var i = 0; i < list.length; i++) { var d = tt - list[i][0]; if (d >= 0 && d < 1.5) s += list[i][1] * Math.exp(-d * k); } return s; }
    function mealsDone(tt) { var n = 0; for (var i = 0; i < eatT.length; i++) if (tt >= eatT[i]) n++; return n; }

    /* ----- skull ----- */
    var cells = [], r, q, ch;
    for (r = 0; r < SK.length; r++) for (q = 0; q < SK[r].length; q++) {
      ch = SK[r].charAt(q); if (ch === ' ') continue;
      cells.push({ c: q, r: r, red: ch === 'r' || ch === 'R', v: ch === 'R' ? 1 : ch === 'r' ? 0.7 : (+ch) / 9, app: (r / 34) * 0.5 + rnd() * 0.05 });
    }
    function jawAt(tt) {
      var jw = 0, i, e;
      if (tt > T.struggle && tt < T.free) jw = 0.35 * Math.abs(Math.sin(tt * 13));
      for (i = 0; i < eatT.length; i++) {
        e = eatT[i];
        if (tt > e - 0.26 && tt <= e) jw = Math.max(jw, eIO(ramp(tt, e - 0.26, e - 0.05)));
        else if (tt > e && tt < e + 0.07) jw = Math.max(jw, 1 - ramp(tt, e, e + 0.07));
      }
      if (tt > T.punch && tt < T.punch + 0.5) jw = Math.max(jw, 1.3 * Math.sin(PI * ramp(tt, T.punch, T.punch + 0.5)));
      if (tt >= T.pull && tt < T.retreat) jw = Math.max(jw, 0.12 + 0.08 * Math.sin(tt * 5));
      return jw;
    }
    function flareAt(tt) {
      var f = 0.3 + 0.9 * (Math.exp(-Math.pow((tt - 0.22) / 0.07, 2)) + Math.exp(-Math.pow((tt - 0.5) / 0.07, 2)));
      if (tt > T.struggle) f = Math.max(f, 0.7 + 0.25 * Math.sin(tt * 19));
      return f + imp(flareImp, tt, 6);
    }
    function skullAt(tt, s) {
      s = s || {};
      var x, y, p, u, grow = Math.pow(1.04, mealsDone(tt));
      if (tt < T.free) {
        x = P0[0]; y = P0[1]; p = p0; u = ramp(tt, T.struggle, T.struggle + 0.4);
        x += u * Math.sin(tt * 47) * p0 * 1.3; y += u * Math.cos(tt * 61) * p0 * 0.9;
      } else if (tt < T.punch + 0.25) {
        u = eBack(ramp(tt, T.free, T.free + 0.7), 1.3); x = lerp(P0[0], P1[0], u); y = lerp(P0[1], P1[1], u); p = lerp(p0, p1, u) * grow;
      } else if (tt < T.retreat) {
        u = eIO(ramp(tt, T.punch + 0.25, T.punch + 0.8)); x = lerp(P1[0], P2[0], u); y = lerp(P1[1], P2[1], u); p = lerp(p1, p2, u) * grow;
      } else {
        u = eIO(ramp(tt, T.retreat + 0.05, T.retreat + 0.68)); x = lerp(P2[0], P3[0], u); y = lerp(P2[1], P3[1], u); p = lerp(p2 * grow, p3, u);
      }
      if (tt >= T.free) { p *= 1 + imp(bumpImp, tt, 7); y += Math.sin(tt * 2.1) * p * 0.5 * (1 - ramp(tt, T.retreat, T.retreat + 0.4)); }
      s.x = x; s.y = y; s.p = p; s.jaw = jawAt(tt); s.flare = flareAt(tt);
      s.rot = 0.04 * Math.sin(tt * 1.7) + (tt < T.free ? 0.1 * ramp(tt, T.struggle, 1.3) * Math.sin(tt * 23) : 0);
      s.alpha = 1 - ramp(tt, 8.6, 8.8);
      return s;
    }
    function mouth(s) { return [s.x, s.y + 11 * s.p + s.jaw * s.p * 1.5]; }
    function anchor(i, s) {
      var a = ANCH[i], dx = (a[0] - 19) * s.p, dy = (a[1] - 16.5) * s.p + (a[1] >= 27 ? s.jaw * s.p * 3 : 0), cr = Math.cos(s.rot), sr = Math.sin(s.rot);
      return [s.x + dx * cr - dy * sr, s.y + dx * sr + dy * cr];
    }

    /* ----- hole and cards ----- */
    function holeR(tt) {
      if (tt < T.hit) return 0;
      var rr = R0 * eBack(ramp(tt, T.hit, T.hit + 0.25), 2.2);
      rr = lerp(rr, R1, eIO(ramp(tt, T.hit + 0.16, T.hit + 0.48)));
      return rr * (1 + 0.03 * Math.sin(tt * 6)) * (1 - eIO(ramp(tt, cardTe[3] + 0.05, cardTe[3] + 0.42)));   // the last, biggest card plugs the hole
    }
    function rimAt(a, tt) { var rr = holeR(tt) * 1.04; return [HC[0] + rr * Math.cos(a), HC[1] + rr * Math.sin(a)]; }
    function cardAt(ci, tt, o) {
      o = o || {};
      var sl = slots[ci], te = cardTe[ci], tl = cardTl[ci];
      o.a = 0; o.cut = 0; o.flash = 0; o.cx = HC[0]; o.cy = HC[1]; o.w = 1; o.h = 1; o.rot = 0;
      if (!sl || tt < te) return o;
      var u = ramp(tt, te, tl), e = eBack(u, 1.15), sx = sl.x + sl.w / 2, sy = sl.y + sl.h / 2, dx = sx - HC[0], dy = sy - HC[1], d = Math.sqrt(dx * dx + dy * dy) || 1;
      var bulge = Math.sin(PI * u) * M * 0.07 * (ci % 2 ? 1 : -1);
      o.cx = lerp(HC[0], sx, e) - dy / d * bulge; o.cy = lerp(HC[1], sy, e) + dx / d * bulge;
      var sc = (0.04 + 0.96 * eOut(u)) * (1 + 0.04 * Math.sin(PI * ramp(tt, tl, tl + 0.2)));
      o.w = sl.w * sc; o.h = sl.h * sc; o.rot = (1 - eOut(u)) * (ci % 2 ? 0.7 : -0.7);
      o.a = ramp(tt, te, te + 0.06) * (1 - ramp(tt, tl + 0.02, tl + 0.2));
      o.cut = ramp(tt, tl, tl + 0.12); o.flash = tt >= tl ? Math.exp(-(tt - tl) * 7) : 0;
      return o;
    }

    /* ----- prey ----- */
    var cpitch = Math.max(5, M * 0.0125), comps = COMPS.map(function (art) {
      var out = [], y, x, k;
      for (y = 0; y < art.length; y++) for (x = 0; x < art[y].length; x++) { k = art[y].charAt(x); if (k !== ' ') out.push({ x: x, y: y, k: k, h: rnd() }); }
      return { cells: out, w: art[0].length, h: art.length };
    });
    function compHome(i, tt) { return [MEAL_HOME[i][0] * W + Math.sin(tt * 2.3 + i) * M * 0.006, MEAL_HOME[i][1] * H + Math.cos(tt * 1.9 + i * 2) * M * 0.008]; }
    function compTarget(i, tt, s) {
      var h = compHome(i, tt), g0 = mealG[i]; if (tt <= g0 + 0.28) return h;
      var m = mouth(s), u = eIn(ramp(tt, g0 + 0.28, eatT[i])); return [lerp(h[0], m[0], u), lerp(h[1], m[1], u)];
    }

    /* ----- tentacle choreography: each action pulls the tip away from its idle sway ----- */
    var acts = [[], [], [], [], [], [], [], []], cs = {};
    function act(i, a, b, c2, d, pos) { acts[i].push({ a: a, b: b, c: c2, d: d, pos: pos }); }
    MEAL_TENT.forEach(function (ti, m) { act(ti, mealG[m], mealG[m] + 0.22, eatT[m] + 0.02, eatT[m] + 0.24, function (tt, s) { return compTarget(m, tt, s); }); });
    [3, 4].forEach(function (ti) {
      var side = ti === 3 ? -1 : 1, td = cardTd[ti === 3 ? 2 : 3];
      act(ti, T.punch, T.punch + 0.2, td, td + 0.12, function (tt, s) {
        var rx = s.x + side * M * 0.30, ry = s.y + M * 0.02, u;
        if (tt < T.hit - 0.07) return [rx, ry];
        if (tt < T.hit) { u = eIn(ramp(tt, T.hit - 0.07, T.hit)); return [lerp(rx, HC[0] + side * R0 * 0.25, u), lerp(ry, HC[1], u)]; }
        return [HC[0] + side * R0 * 0.25 + Math.sin(tt * 9 + ti) * R0 * 0.12, HC[1] + Math.cos(tt * 7 + ti) * R0 * 0.12];
      });
    });
    RIM.forEach(function (rm) { act(rm[0], T.hit + 0.04, T.hit + 0.26, tlLast - 0.05, tlLast + 0.2, function (tt) { return rimAt(rm[1], tt); }); });
    CARRY.forEach(function (ti, ci) {
      if (!slots[ci]) return;
      act(ti, cardTd[ci] - 0.12, cardTd[ci] + 0.06, cardTl[ci] + 0.03, cardTl[ci] + 0.3, function (tt) {
        if (tt < cardTe[ci]) return HC; cardAt(ci, tt, cs); return [cs.cx, cs.cy];
      });
    });
    function grow(i, tt) {
      return eOut(ramp(tt, T.struggle + i * 0.11, T.struggle + 0.55 + i * 0.11)) * (1 - eIn(ramp(tt, T.retreat + 0.05 + (i % 4) * 0.04, T.retreat + 0.5 + (i % 4) * 0.04)));
    }
    function tipOf(i, tt, s, B) {
      var thr = 1 - ramp(tt, T.free, T.free + 0.5);
      var th = ANCH[i][2] + 0.22 * Math.sin(tt * 1.3 + i * 1.7) + 0.09 * Math.sin(tt * 3.1 + i * 0.9);
      th = lerp(th, PI / 2 + (i - 3.5) * 0.2, thr * 0.65) + thr * 0.5 * Math.sin(tt * 8.5 + i * 2.3);
      var L = M * (0.30 + 0.05 * ((i * 7) % 3)), x = B[0] + L * Math.cos(th), y = B[1] + L * Math.sin(th), a = acts[i], k, w, pq;
      for (k = 0; k < a.length; k++) {
        w = eIO(ramp(tt, a[k].a, a[k].b)) * (1 - eIO(ramp(tt, a[k].c, a[k].d)));
        if (w > 0.001) { pq = a[k].pos(tt, s); x = lerp(x, pq[0], w); y = lerp(y, pq[1], w); }
      }
      return [x, y];
    }

    /* ----- banner (frame + title) that gets smashed ----- */
    var bcells = [], x, y;
    (function () {
      var step = 12, x0 = hdr.x + 6, x1 = hdr.x + hdr.w - 6, y0 = hdr.y + 6, y1 = hdr.y + hdr.h - 6, i, n;
      n = Math.max(2, Math.round((x1 - x0) / step));
      for (i = 0; i <= n; i++) { bcells.push({ x: lerp(x0, x1, i / n), y: y0, s: 5, v: 0.5 }); bcells.push({ x: lerp(x0, x1, i / n), y: y1, s: 5, v: 0.5 }); }
      n = Math.max(2, Math.round((y1 - y0) / step));
      for (i = 1; i < n; i++) { bcells.push({ x: x0, y: lerp(y0, y1, i / n), s: 5, v: 0.5 }); bcells.push({ x: x1, y: lerp(y0, y1, i / n), s: 5, v: 0.5 }); }
      var txt = 'MACHINE G.O.D.', cw = 0, k, g, tp, ox, oy, rr, cc;
      for (k = 0; k < txt.length; k++) cw += FONT[txt.charAt(k)][0].length + 1;
      tp = Math.min(hdr.h * 0.42 / 7, hdr.w * 0.5 / cw); ox = hdr.x + hdr.w * 0.06; oy = hdr.y + hdr.h / 2 - tp * 3;
      for (k = 0; k < txt.length; k++) {
        g = FONT[txt.charAt(k)];
        for (rr = 0; rr < 7; rr++) for (cc = 0; cc < g[rr].length; cc++) if (g[rr].charAt(cc) === '1') bcells.push({ x: ox + cc * tp, y: oy + rr * tp, s: tp * 0.95, v: 0.95 });
        ox += (g[0].length + 1) * tp;
      }
      bcells.forEach(function (b) { b.alive = true; b.app = ((b.y - hdr.y) / hdr.h) * 0.5 + rnd() * 0.06; });
    })();

    /* ----- particles ----- */
    var pn = 0, px = new Float32Array(CAP), py = new Float32Array(CAP), vx = new Float32Array(CAP), vy = new Float32Array(CAP), life = new Float32Array(CAP), ml = new Float32Array(CAP);
    var psz = new Float32Array(CAP), pk = new Float32Array(CAP), pr = new Float32Array(CAP), pg = new Float32Array(CAP), pb = new Float32Array(CAP), pgr = new Float32Array(CAP), pdr = new Float32Array(CAP);
    function spawn(sx, sy, svx, svy, lf, sz, kind, cr, cg, cb, grav, drag) {
      var i = pn++ % CAP; px[i] = sx; py[i] = sy; vx[i] = svx; vy[i] = svy; life[i] = ml[i] = lf; psz[i] = sz; pk[i] = kind; pr[i] = cr; pg[i] = cg; pb[i] = cb; pgr[i] = grav; pdr[i] = drag;
    }
    var PAL = { w: [1, 1, 1], red: [1, 0.16, 0.22], cy: [0.13, 0.83, 1], mag: [1, 0.18, 0.53], vio: [0.48, 0.30, 1], or: [1, 0.54, 0.24] };
    function burst(cx, cy, n, a0, spread, v0, v1, cols, grav, l0, l1, s0, s1, kindP) {
      for (var i = 0; i < n; i++) {
        var a = a0 + (rnd() - 0.5) * spread, v = lerp(v0, v1, rnd() * rnd() + rnd() * 0.3), col = PAL[cols[(rnd() * cols.length) | 0]];
        spawn(cx, cy, Math.cos(a) * v, Math.sin(a) * v, lerp(l0, l1, rnd()), lerp(s0, s1, rnd()), rnd() < kindP ? 1 : 0, col[0], col[1], col[2], grav, 1.2);
      }
    }
    function knock(frac, cx, cy, power) {
      bcells.forEach(function (b) {
        if (!b.alive || rnd() > frac) return; b.alive = false;
        var dx = b.x - cx, dy = b.y - cy, d = Math.sqrt(dx * dx + dy * dy) || 1, v = power * (0.35 + rnd()) * Math.min(1, 260 / d + 0.25);
        spawn(b.x, b.y, dx / d * v + (rnd() - 0.5) * 160, dy / d * v + (rnd() - 0.5) * 160 - 60, 0.9 + rnd() * 0.9, b.s, 1, b.v, b.v, b.v, 1500, 0.6);
      });
    }
    var sv = {}, ev = [];
    SLAMS.forEach(function (s) { ev.push([s, function () { skullAt(s, sv); knock(0.14, sv.x, sv.y + 40, 520); }]); });
    ev.push([T.free, function () { skullAt(T.free, sv); knock(1, sv.x, sv.y, 900); burst(sv.x, sv.y, 70, 0, TAU, 200, 900, ['w', 'red', 'red'], 700, 0.4, 1.0, 3, 6, 0.3); }]);
    eatT.forEach(function (e) { ev.push([e, function () { skullAt(e, sv); var m = mouth(sv); burst(m[0], m[1], 64, PI / 2, 2.6, 250, 1000, ['cy', 'w', 'red', 'cy'], 1300, 0.4, 0.95, 4, 8, 0.35); }]); });
    ev.push([T.hit, function () { burst(HC[0], HC[1], 170, 0, TAU, 200, 1150, ['w', 'mag', 'vio', 'cy'], 500, 0.5, 1.3, 3, 7, 0.35); }]);
    for (c = 0; c < 4; c++) (function (ci) {
      if (!slots[ci]) return;
      ev.push([cardTl[ci], function () {
        var sl = slots[ci], n = ci === 3 ? 60 : 28, i, u, bx, by, nx, ny, v, col;
        for (i = 0; i < n; i++) {
          u = rnd();
          if (rnd() < sl.w / (sl.w + sl.h)) { bx = sl.x + u * sl.w; by = rnd() < 0.5 ? sl.y : sl.y + sl.h; nx = 0; ny = by === sl.y ? -1 : 1; }
          else { by = sl.y + u * sl.h; bx = rnd() < 0.5 ? sl.x : sl.x + sl.w; ny = 0; nx = bx === sl.x ? -1 : 1; }
          v = 80 + rnd() * 260; col = PAL[['mag', 'vio', 'or', 'w'][(rnd() * 4) | 0]];
          spawn(bx, by, nx * v + (rnd() - 0.5) * 80, ny * v + (rnd() - 0.5) * 80, 0.3 + rnd() * 0.5, 2.5 + rnd() * 3, 0, col[0], col[1], col[2], 300, 2);
        }
      }]);
    })(c);
    ev.push([8.62, function () { burst(P3[0], P3[1], 40, 0, TAU, 60, 320, ['red', 'mag', 'w'], 0, 0.3, 0.7, 2.5, 5, 0.2); }]);
    ev.sort(function (a, b) { return a[0] - b[0]; });

    function step(dt) {
      var n = Math.max(1, Math.ceil(dt / 0.0167)), h = dt / n, k, i, d, a, rr, col;
      for (k = 0; k < n; k++) {
        t += h;
        while (ei < ev.length && ev[ei][0] <= t) ev[ei++][1]();
        rr = holeR(t);
        if (rr > 6) for (i = 0; i < 2; i++) {       // embers leaking from the rim
          a = rnd() * TAU; col = PAL[['mag', 'vio', 'cy'][(rnd() * 3) | 0]];
          spawn(HC[0] + Math.cos(a) * rr, HC[1] + Math.sin(a) * rr, Math.cos(a) * (30 + rnd() * 110), Math.sin(a) * (30 + rnd() * 110) - 40, 0.5 + rnd() * 0.6, 2.5 + rnd() * 2, 0, col[0], col[1], col[2], -70, 1.5);
        }
        for (i = 0; i < CAP; i++) {
          if (life[i] <= 0) continue;
          life[i] -= h; d = Math.exp(-pdr[i] * h); vy[i] += pgr[i] * h; vx[i] *= d; vy[i] *= d; px[i] += vx[i] * h; py[i] += vy[i] * h;
        }
      }
    }

    /* ----- frame assembly ----- */
    var buf = new Float32Array(MAXP * 8), np = 0;
    function P(ax, ay, sz, kind, cr, cg, cb, ca) {
      if (np >= MAXP || ca <= 0.004) return;
      var o = np++ * 8; buf[o] = ax; buf[o + 1] = ay; buf[o + 2] = sz; buf[o + 3] = kind; buf[o + 4] = cr; buf[o + 5] = cg; buf[o + 6] = cb; buf[o + 7] = ca;
    }
    var sk = {}, card = {}, F = {
      buf: buf, n: 0, t: 0, phase: 'print', reveal: false, done: false,
      u: { cover: 1, smoke: 0, flash: 0, eye: 0, hole: new Float32Array(3), ring: new Float32Array(4), skull: new Float32Array(3), shake: new Float32Array(2), card: new Float32Array(16), cardRA: new Float32Array(8), cut: new Float32Array(16), cutA: new Float32Array(12) }
    };
    function drawTentacle(i) {
      var g = grow(i, t); if (g < 0.02) return;
      var B = anchor(i, sk), tip = tipOf(i, t, sk, B), tx = B[0] + (tip[0] - B[0]) * g, ty = B[1] + (tip[1] - B[1]) * g;
      var dx = tx - B[0], dy = ty - B[1], d = Math.sqrt(dx * dx + dy * dy) || 1, ux = dx / d, uy = dy / d, nx = -uy, ny = ux;
      var od = ANCH[i][2] + sk.rot, sway = Math.sin(t * 1.7 + i * 1.3) * d * 0.16, thr = 1 - ramp(t, T.free, T.free + 0.5);
      var c1x = B[0] + Math.cos(od) * d * 0.42, c1y = B[1] + Math.sin(od) * d * 0.42, c2x = tx - ux * d * 0.28 + nx * sway, c2y = ty - uy * d * 0.28 + ny * sway;
      var pitch = clamp(sk.p * 0.9, 5.5, 11), n = clamp(Math.round(d * 1.2 / pitch), 5, 96), k, s, m, bx, by, gx, gy, gl, wx, wy, wave, hw, v, pulse, sz, al = sk.alpha;
      for (k = 0; k <= n; k++) {
        s = k / n; m = 1 - s;
        bx = m * m * m * B[0] + 3 * m * m * s * c1x + 3 * m * s * s * c2x + s * s * s * tx; by = m * m * m * B[1] + 3 * m * m * s * c1y + 3 * m * s * s * c2y + s * s * s * ty;
        gx = 3 * m * m * (c1x - B[0]) + 6 * m * s * (c2x - c1x) + 3 * s * s * (tx - c2x); gy = 3 * m * m * (c1y - B[1]) + 6 * m * s * (c2y - c1y) + 3 * s * s * (ty - c2y);
        gl = Math.sqrt(gx * gx + gy * gy) || 1; wx = -gy / gl; wy = gx / gl;
        wave = Math.sin(s * 9 - t * 7 + i * 1.3) * d * 0.035 * Math.sin(PI * s) * (1 + thr * 1.4);
        bx += wx * wave; by += wy * wave;
        pulse = Math.pow(Math.max(0, Math.sin(s * 11 - t * 9 + i)), 8);
        v = 0.30 + 0.45 * m; sz = pitch * (0.95 - 0.3 * s); hw = pitch * 0.95 * Math.pow(m, 0.8);
        if (s < 0.45) { P(bx + wx * hw, by + wy * hw, sz, 1, v, v, v, al); P(bx - wx * hw, by - wy * hw, sz, 1, v, v, v, al); P(bx, by, sz, 1, 0.25 + pulse, 0.07 + pulse * 0.1, 0.1 + pulse * 0.12, al); }
        else if (s < 0.8) { P(bx + wx * hw * 0.6, by + wy * hw * 0.6, sz, 1, v + pulse, v * (1 - pulse * 0.7), v * (1 - pulse * 0.7), al); P(bx - wx * hw * 0.6, by - wy * hw * 0.6, sz, 1, v, v, v, al); }
        else P(bx, by, sz, 1, v + 0.5 * s, v * 0.6, v * 0.6, al);
      }
      P(tx, ty, pitch * 1.25, 1, 1, 0.2, 0.25, al); P(tx, ty, pitch * 3.2, 0, 1, 0.12, 0.2, al * 0.45);
    }
    function frame() {
      np = 0; skullAt(t, sk);
      var u = F.u, i, cl, b, fl, a, pos, sc, panic, art, cp, ox, oy, kx, ky, g0, m, cr, sr, dx, dy, sz, v, f;
      // banner frame + title
      for (i = 0; i < bcells.length; i++) {
        b = bcells[i]; if (!b.alive || t < b.app) continue;
        fl = 1 + 2.2 * Math.exp(-(t - b.app) * 12); a = ramp(t, T.struggle, T.free);
        P(b.x + a * Math.sin(t * 40 + i) * 1.6, b.y + a * Math.cos(t * 33 + i * 1.7) * 1.6, b.s, 1, b.v * 0.9, b.v * 0.9, b.v, 0.85 * fl);
      }
      if (t < T.struggle) { a = (t * 2.5) % 1 < 0.55 ? 1 : 0; P(hdr.x + hdr.w * 0.06, hdr.y + hdr.h * 0.82, 7, 1, 1, 0.2, 0.25, a); }
      // prey
      for (m = 0; m < MEAL_TENT.length; m++) {
        if (t >= eatT[m]) continue;
        a = ramp(t, T.free + m * 0.1, T.free + 0.4 + m * 0.1); if (a <= 0) continue;
        g0 = mealG[m]; pos = t < g0 + 0.22 ? compHome(m, t) : compTarget(m, t, sk);
        sc = t <= g0 + 0.28 ? 1 : lerp(1, 0.3, eIn(ramp(t, g0 + 0.28, eatT[m])));
        panic = ramp(t, g0 - 0.4, g0 + 0.1); art = comps[m % 3]; cp = cpitch * sc; ox = pos[0] - art.w * cp / 2; oy = pos[1] - art.h * cp / 2;
        for (i = 0; i < art.cells.length; i++) {
          cl = art.cells[i]; if (cl.h > a * 1.2) continue;
          kx = ox + cl.x * cp + panic * Math.sin(t * 60 + i * 7.1) * 2.4; ky = oy + cl.y * cp + panic * Math.cos(t * 53 + i * 3.3) * 2.4; f = 0.65 + 0.35 * Math.sin(t * 17 + cl.h * 40);
          if (cl.k === '#') P(kx, ky, cp * 0.95, 1, 0.72, 0.80, 0.88, 0.95);
          else if (cl.k === '=') P(kx, ky, cp * 0.95, 1, lerp(0.13, 1, panic), lerp(0.83, 0.2, panic), lerp(1, 0.25, panic), f);
          else if (cl.k === 'o') P(kx, ky, cp * 0.95, 1, 0.2, 1, 0.5, f);
          else P(kx, ky, cp * 0.8, 1, 0.07, 0.16, 0.22, 0.9);
        }
        P(pos[0], pos[1], art.w * cp * 0.9, 0, lerp(0.13, 1, panic), lerp(0.6, 0.15, panic), lerp(0.9, 0.2, panic), 0.10 * a);
      }
      // tentacles behind the skull
      for (i = 0; i < 8; i++) drawTentacle(i);
      // skull
      cr = Math.cos(sk.rot); sr = Math.sin(sk.rot); sz = Math.max(2.4, sk.p * 0.93);
      for (i = 0; i < cells.length; i++) {
        cl = cells[i]; if (t < cl.app) continue;
        fl = 1 + 2.2 * Math.exp(-(t - cl.app) * 12);
        dx = (cl.c - 19) * sk.p; dy = (cl.r - 16.5) * sk.p + (cl.r >= 27 ? sk.jaw * sk.p * 3 : 0);
        kx = sk.x + dx * cr - dy * sr; ky = sk.y + dx * sr + dy * cr;
        if (cl.red) P(kx, ky, sz * 1.12, 1, 1, 0.10 + 0.2 * sat(sk.flare - 0.8), 0.16, sk.alpha * Math.min(1.8, 0.5 + sk.flare * 0.6) * fl);
        else { v = 0.10 + 0.90 * Math.pow(cl.v, 1.7); P(kx, ky, sz, 1, v, v, v * 1.03, sk.alpha * fl); }
      }
      if (t > 0.1) {
        f = Math.min(2.2, sk.flare) * sk.alpha;
        for (i = -1; i <= 1; i += 2) { dx = i * 7 * sk.p; dy = -2.5 * sk.p; P(sk.x + dx * cr - dy * sr, sk.y + dx * sr + dy * cr, sk.p * 9, 0, 1, 0.1, 0.16, 0.26 * f); }
        if (sk.jaw > 0.05) { pos = mouth(sk); P(pos[0], pos[1] - sk.jaw * sk.p * 0.8, sk.p * 8, 0, 1, 0.22, 0.16, 0.22 * sat(sk.jaw) * sk.alpha); }
      }
      // particles
      for (i = 0; i < CAP; i++) if (life[i] > 0) P(px[i], py[i], psz[i], pk[i], pr[i], pg[i], pb[i], Math.min(1, life[i] / (ml[i] * 0.5)));
      // uniforms
      u.cover = 1; u.smoke = ramp(t, tlLast, T.done - 0.1); u.flash = imp(flashImp, t, 9); u.eye = sk.flare * sk.alpha * (t < T.retreat ? 1 : 1 - ramp(t, T.retreat, 8.6));
      u.hole[0] = HC[0]; u.hole[1] = HC[1]; u.hole[2] = holeR(t);
      u.skull[0] = sk.x; u.skull[1] = sk.y; u.skull[2] = sk.p * 20;
      a = imp(shakeImp, t, 8); u.shake[0] = a * Math.sin(t * 93); u.shake[1] = a * Math.cos(t * 71);
      for (i = 0; i < 4; i++) {
        cardAt(i, t, card);
        u.card[i * 4] = card.cx; u.card[i * 4 + 1] = card.cy; u.card[i * 4 + 2] = card.w; u.card[i * 4 + 3] = card.h; u.cardRA[i * 2] = card.rot; u.cardRA[i * 2 + 1] = card.a;
        b = slots[i] || { x: 0, y: 0, w: 1, h: 1 };
        u.cut[i * 4] = b.x + b.w / 2; u.cut[i * 4 + 1] = b.y + b.h / 2; u.cut[i * 4 + 2] = b.w; u.cut[i * 4 + 3] = b.h;
        u.cutA[i * 3] = i === 3 ? 0 : card.cut;   // the chat area is not cut out: its cover leaves as smoke u.cutA[i * 3 + 1] = card.flash; u.cutA[i * 3 + 2] = CARD_RAD[i];
      }
      for (i = ringEv.length - 1, u.ring[3] = 0; i >= 0; i--) if (t >= ringEv[i][0]) {
        pos = ringEv[i][1] === 2 ? HC : ringEv[i][1] === 1 ? mouth(sk) : [sk.x, sk.y]; f = t - ringEv[i][0];
        u.ring[0] = pos[0]; u.ring[1] = pos[1]; u.ring[2] = f * 1500; u.ring[3] = ringEv[i][2] * Math.exp(-f * 2.4); break;
      }
      F.n = np; F.t = t; F.reveal = t >= tlFirst; F.done = t >= T.done;
      F.phase = t < T.struggle ? 'print' : t < T.free ? 'struggle' : t < T.feed ? 'free' : t < T.punch ? 'feed' : t < T.pull ? 'punch' : t < T.retreat ? 'pull' : 'retreat';
      return F;
    }
    return {
      step: step, frame: frame, time: function () { return t; },
      // inspection for tests
      skullAt: skullAt, cardAt: cardAt, holeR: holeR, tipOf: function (i, tt) { var s = skullAt(tt, {}); return tipOf(i, tt, s, anchor(i, s)); }, compHome: compHome,
      sched: { slams: SLAMS, mealG: mealG, eatT: eatT, cardTe: cardTe, cardTl: cardTl, tlFirst: tlFirst, slots: slots, HC: HC, P3: P3 }
    };
  }

  /* ---------- shaders (GLSL ES 3.00) ---------- */
  var VS_QUAD = '#version 300 es\nvoid main(){ vec2 p=vec2(float((gl_VertexID<<1)&2), float(gl_VertexID&2)); gl_Position=vec4(p*2.-1.,0.,1.); }';
  var FS_BACK = [
    '#version 300 es', 'precision highp float;',
    'uniform vec2 uRes; uniform float uT,uCover,uSmoke,uFlash,uEye,uDpr;',
    'uniform vec3 uHole,uSkull; uniform vec2 uShake; uniform vec4 uRing;',
    'uniform vec4 uCard[4]; uniform vec2 uCardRA[4]; uniform vec4 uCut[4]; uniform vec3 uCutA[4];',
    'out vec4 o;',
    'float h21(vec2 p){ p=fract(p*vec2(123.34,456.21)); p+=dot(p,p+45.32); return fract(p.x*p.y); }',
    'float vn(vec2 p){ vec2 i=floor(p),f=fract(p); f=f*f*(3.-2.*f); return mix(mix(h21(i),h21(i+vec2(1.,0.)),f.x),mix(h21(i+vec2(0.,1.)),h21(i+vec2(1.,1.)),f.x),f.y); }',
    'float fbm(vec2 p){ float a=.5,s=0.; for(int i=0;i<5;i++){ s+=a*vn(p); p=p*2.03+vec2(17.1,9.2); a*=.5; } return s; }',
    'float sdR(vec2 p,vec2 b,float r){ vec2 q=abs(p)-b+r; return length(max(q,0.))+min(max(q.x,q.y),0.)-r; }',
    'vec3 grad(float k){ vec3 a=vec3(.48,.30,1.),b=vec3(1.,.18,.53),c=vec3(1.,.54,.24); return k<.55?mix(a,b,k/.55):mix(b,c,(k-.55)/.45); }',
    'void main(){',
    ' vec2 R=uRes/uDpr; vec2 p=vec2(gl_FragCoord.x,uRes.y-gl_FragCoord.y)/uDpr-uShake;',
    ' float a=uCover,sn=0.;',
    // the cover leaves as smoke: an fbm field, advected upward, eaten away by a rising threshold
    ' if(uSmoke>0.){ vec2 q=p/min(R.x,R.y); float n=fbm(q*3.2+vec2(0.,uT*.35)+.6*vec2(fbm(q*2.+uT*.2),fbm(q*2.+7.3-uT*.15))); a*=smoothstep(uSmoke*1.5-.5,uSmoke*1.5,n); sn=n; }',
    ' vec3 col=vec3(.014,.011,.024); vec3 add=vec3(0.);',
    ' col+=vec3(.9,.07,.15)*uEye*.20*exp(-length(p-uSkull.xy)/max(uSkull.z,1.));',
    ' col*=.90+.10*sin(p.y*3.14159);',
    // dim field of + signs like the banner background: lit by the eyes and by every shock wave
    ' vec2 gq=fract(p/16.)-.5; float gm=smoothstep(.05,0.,min(max(abs(gq.x)-.17,abs(gq.y)-.035),max(abs(gq.y)-.17,abs(gq.x)-.035)));',
    ' float rd=abs(length(p-uRing.xy)-uRing.z);',
    ' col+=gm*(vec3(.030,.028,.045)+vec3(.9,.10,.16)*uEye*.16*exp(-length(p-uSkull.xy)/max(uSkull.z*1.6,1.))+vec3(1.,.45,.5)*uRing.w*exp(-rd/26.));',
    ' add+=vec3(1.,.3,.4)*uRing.w*.10*exp(-rd/7.)*uCover;',
    ' col=mix(col,vec3(.085,.065,.15)+vec3(.55,.17,.55)*sn*sn*.9,min(1.,uSmoke*4.));',
    ' for(int i=0;i<4;i++){ float ca=uCutA[i].x; if(ca>0.){ float d=sdR(p-uCut[i].xy,uCut[i].zw*.5,uCutA[i].z); a*=1.-ca*smoothstep(1.,-1.,d);',
    '   add+=grad(fract(.2+.27*float(i)+uT*.2))*uCutA[i].y*(exp(-abs(d)/3.)+.45*exp(-abs(d)/16.)); } }',
    ' for(int i=0;i<4;i++){ float A=uCardRA[i].y; if(A>0.){',
    '  float c=cos(uCardRA[i].x),s=sin(uCardRA[i].x); vec2 l=p-uCard[i].xy; l=vec2(c*l.x+s*l.y,-s*l.x+c*l.y);',
    '  vec2 hb=uCard[i].zw*.5; float rad=min(uCutA[i].z,min(hb.x,hb.y)),d=sdR(l,hb,rad),fill=smoothstep(1.,-1.,d)*A; vec2 uv=l/hb;',
    '  vec3 cc=mix(vec3(.17,.13,.29),vec3(.10,.08,.19),uv.y*.5+.5); cc+=vec3(.48,.30,1.)*.12*smoothstep(.2,1.,-uv.y);',
    '  cc+=step(.5,fract(l.y/14.))*step(abs(uv.x),.82)*smoothstep(1.,.7,abs(uv.y))*.05;',
    '  col=mix(col,cc,fill); a=max(a,fill);',
    '  float k=fract(atan(l.y,l.x)/6.28318+uT*.15);',
    '  add+=grad(abs(k*2.-1.))*A*(smoothstep(2.4,.2,abs(d))*1.15+exp(-max(d,0.)/18.)*.4*step(0.,d)); } }',
    ' if(uHole.z>1.){',
    '  vec2 d=p-uHole.xy; float r=length(d),an=atan(d.y,d.x);',
    '  float rr=uHole.z*(1.+.08*sin(an*5.+uT*1.3)+.05*sin(an*11.-uT*2.1)+.10*(vn(vec2(an*3.,uT*.6))-.5));',
    '  float ins=smoothstep(rr+1.5,rr-1.5,r),k=r/max(rr,1.),sw=an+(1.-k)*3.5+uT*1.6;',
    '  vec2 q=vec2(cos(sw),sin(sw))*k; float n=fbm(q*2.6+uT*.25);',
    '  vec3 vc=mix(vec3(.30,.16,.95),vec3(1.,.18,.53),n); vc=mix(vc,vec3(.13,.83,1.),min(1.,pow(fbm(q*4.+9.-uT*.4),3.)*1.6));',
    '  vc*=.22+1.4*pow(max(1.-k,0.),1.3); vc+=vec3(1.,.85,.95)*pow(max(1.-k,0.),6.)*1.3;',
    '  col=mix(col,vc,ins); a=max(a,ins);',
    '  float rim=exp(-abs(r-rr)/5.)*1.3+exp(-abs(r-rr)/28.)*.45;',
    '  add+=mix(vec3(1.,.25,.55),vec3(1.,.92,.96),exp(-abs(r-rr)/2.5))*rim;',
    '  float cr=0.,id0=0.; for(int i=0;i<3;i++){ float N=float(7+i*6),fi=float(i); float w=an/6.28318*N+fi*.37+.20*(vn(vec2(r*.03+fi*5.,fi))-.5)+.16*(h21(vec2(floor(r/24.),fi+id0))-.5);',
    '   float f=abs(fract(w)-.5),id=floor(w),len=rr*(.8+2.6*h21(vec2(id,fi+3.)));',
    '   cr+=smoothstep(1.5,.2,f*6.28318*r/N)*step(rr,r)*smoothstep(len,len*.5,r-rr)*(1.-.25*fi); }',
    '  add+=vec3(1.,.62,.82)*cr*.85*uCover;',
    ' }',
    ' add+=vec3(1.,.6,.72)*uFlash;',
    ' o=vec4(col*a+add,a);',
    '}'].join('\n');
  var VS_PT = [
    '#version 300 es', 'layout(location=0) in vec4 aP; layout(location=1) in vec4 aC;',
    'uniform vec2 uRes; uniform float uDpr; uniform vec2 uShake; out vec4 vC; out float vK;',
    'void main(){ vec2 p=(aP.xy+uShake)*uDpr; gl_Position=vec4(p.x/uRes.x*2.-1.,1.-p.y/uRes.y*2.,0.,1.); gl_PointSize=clamp(aP.z*uDpr*1.7,1.,240.); vC=aC; vK=aP.w; }'].join('\n');
  var FS_PT = [
    '#version 300 es', 'precision mediump float;', 'in vec4 vC; in float vK; out vec4 o;',
    'void main(){ vec2 q=(gl_PointCoord*2.-1.)*1.7; float m;',
    ' if(vK<.5) m=exp(-dot(q,q)*1.6);',
    ' else { float d=min(max(abs(q.x)-.86,abs(q.y)-.2),max(abs(q.y)-.86,abs(q.x)-.2)); m=smoothstep(.12,-.06,d)+.20*exp(-dot(q,q)*1.2); }',
    ' o=vec4(vC.rgb*vC.a*m,0.); }'].join('\n');

  var api = { createSim: createSim, T: T, SK: SK, VS_QUAD: VS_QUAD, FS_BACK: FS_BACK, VS_PT: VS_PT, FS_PT: FS_PT, MAXP: MAXP };
  if (typeof module !== 'undefined' && module.exports) { module.exports = api; return; }

  /* ---------- GL ---------- */
  function mkGL(cv) {
    var gl = cv.getContext('webgl2', { alpha: true, premultipliedAlpha: true, antialias: false, depth: false, stencil: false, powerPreference: 'high-performance' });
    if (!gl) throw new Error('no webgl2');
    function sh(type, src) { var s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) || 'shader'); return s; }
    function prog(vs, fs) { var p = gl.createProgram(); gl.attachShader(p, sh(gl.VERTEX_SHADER, vs)); gl.attachShader(p, sh(gl.FRAGMENT_SHADER, fs)); gl.linkProgram(p); if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p) || 'link'); return p; }
    var pb = prog(VS_QUAD, FS_BACK), pp = prog(VS_PT, FS_PT), L = {}, vaoQ = gl.createVertexArray(), vaoP = gl.createVertexArray(), vb = gl.createBuffer();
    function loc(p, n) { var k = (p === pb ? 'b' : 'p') + n; if (!(k in L)) L[k] = gl.getUniformLocation(p, n); return L[k]; }
    gl.bindVertexArray(vaoP); gl.bindBuffer(gl.ARRAY_BUFFER, vb); gl.bufferData(gl.ARRAY_BUFFER, MAXP * 32, gl.DYNAMIC_DRAW);
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 32, 0); gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 4, gl.FLOAT, false, 32, 16);
    gl.bindVertexArray(null); gl.disable(gl.DEPTH_TEST); gl.enable(gl.BLEND);
    return {
      gl: gl,
      draw: function (F, dpr) {
        var u = F.u;
        gl.viewport(0, 0, cv.width, cv.height); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
        gl.useProgram(pb); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
        gl.uniform2f(loc(pb, 'uRes'), cv.width, cv.height); gl.uniform1f(loc(pb, 'uDpr'), dpr); gl.uniform1f(loc(pb, 'uT'), F.t);
        gl.uniform1f(loc(pb, 'uCover'), u.cover); gl.uniform1f(loc(pb, 'uSmoke'), u.smoke); gl.uniform1f(loc(pb, 'uFlash'), u.flash); gl.uniform1f(loc(pb, 'uEye'), u.eye);
        gl.uniform3fv(loc(pb, 'uHole'), u.hole); gl.uniform3fv(loc(pb, 'uSkull'), u.skull); gl.uniform2fv(loc(pb, 'uShake'), u.shake); gl.uniform4fv(loc(pb, 'uRing'), u.ring);
        gl.uniform4fv(loc(pb, 'uCard[0]'), u.card); gl.uniform2fv(loc(pb, 'uCardRA[0]'), u.cardRA); gl.uniform4fv(loc(pb, 'uCut[0]'), u.cut); gl.uniform3fv(loc(pb, 'uCutA[0]'), u.cutA);
        gl.bindVertexArray(vaoQ); gl.drawArrays(gl.TRIANGLES, 0, 3);
        gl.useProgram(pp); gl.blendFuncSeparate(gl.ONE, gl.ONE, gl.ZERO, gl.ONE);
        gl.uniform2f(loc(pp, 'uRes'), cv.width, cv.height); gl.uniform1f(loc(pp, 'uDpr'), dpr); gl.uniform2fv(loc(pp, 'uShake'), u.shake);
        gl.bindVertexArray(vaoP); gl.bindBuffer(gl.ARRAY_BUFFER, vb); gl.bufferSubData(gl.ARRAY_BUFFER, 0, F.buf, 0, F.n * 8);
        gl.drawArrays(gl.POINTS, 0, F.n); gl.bindVertexArray(null);
      },
      destroy: function () { var x = gl.getExtension('WEBGL_lose_context'); if (x) x.loseContext(); }
    };
  }

  /* ---------- DOM wiring ---------- */
  var doc = root.document, legacy = root.MGIntro || null;
  var state = { playing: false, phase: 'idle', engine: null, stats: null };
  var cur = null;
  function rectOf(sel, needFly) {
    var n = doc.querySelector(sel); if (!n || (needFly && !n.hasAttribute('data-fly'))) return null;
    var b = n.getBoundingClientRect(); if (b.width < 2 || b.height < 2) return null;
    return { x: b.left, y: b.top, w: b.width, h: b.height };
  }
  function legacyPlay(opts) {
    state.engine = 'legacy'; doc.body.classList.add('intro-leg');
    if (legacy && typeof legacy.play === 'function') return legacy.play(opts);
    if (opts && opts.onDone) opts.onDone();
  }
  function finish(fade) {
    if (!cur) return; var c = cur; cur = null;
    state.playing = false; state.phase = 'done';
    if (c.sound) try { c.sound.stop(fade ? 0.2 : 0.35); } catch (e) { /* ignore */ }
    cancelAnimationFrame(c.raf); root.removeEventListener('keydown', c.onKey, true); root.removeEventListener('resize', c.onSkip); doc.removeEventListener('visibilitychange', c.onVis);
    doc.body.classList.remove('intro-pre', 'intro-gl');
    if (c.hint.parentNode) c.hint.parentNode.removeChild(c.hint);
    function rm() { try { c.g.destroy(); } catch (e) { /* context already gone */ } if (c.cv.parentNode) c.cv.parentNode.removeChild(c.cv); }
    if (fade) { c.cv.style.transition = 'opacity .3s linear'; c.cv.style.opacity = '0'; c.cv.style.pointerEvents = 'none'; setTimeout(rm, 320); } else rm();
    if (c.opts.onDone) try { c.opts.onDone(); } catch (e) { /* the app's problem */ }
  }
  function startGL(opts) {
    var body = doc.body, W = root.innerWidth, H = root.innerHeight, dpr = Math.min(root.devicePixelRatio || 1, 1.5);
    var cv = doc.createElement('canvas'); cv.id = 'mgi2'; cv.setAttribute('aria-hidden', 'true');
    cv.style.cssText = 'position:fixed;left:0;top:0;width:100vw;height:100vh;z-index:2147483000;display:block;background:transparent;cursor:pointer';
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
    var g = mkGL(cv);                       // throws -> caller falls back to the old intro
    body.classList.add('intro-gl');         // panels keep their real place while hidden, so the rects are true
    var R = { hdr: rectOf('#hdr', true), rail: rectOf('#rail', true), pill: rectOf('#pill', true), ct: rectOf('#ct'), emblem: rectOf('#emblem') };
    var sim = createSim(W, H, R, 7), hint = doc.createElement('div');
    hint.textContent = 'Esc'; hint.style.cssText = 'position:fixed;right:18px;bottom:14px;z-index:2147483001;font:600 12px/1 ui-monospace,monospace;letter-spacing:.08em;color:rgba(255,255,255,.38);pointer-events:none;border:1px solid rgba(255,255,255,.18);border-radius:6px;padding:5px 7px';
    var c = cur = { cv: cv, g: g, opts: opts, hint: hint, raf: 0, last: 0, revealed: false };
    try { c.sound = root.MGIntroSound && root.MGIntroSound.start(T, sim.sched); state.sound = c.sound; } catch (e) { c.sound = null; }   // Ton ist Zugabe, nie Pflicht
    var st = state.stats = { frames: 0, avgMs: 0, maxMs: 0, points: 0, dpr: dpr };
    state.playing = true; state.engine = 'gl'; state.phase = 'print';
    g.draw(sim.frame(), dpr); body.appendChild(cv); body.appendChild(hint);
    c.onSkip = function () { skip(); };
    c.onKey = function (e) { if (e.key === 'Escape' || e.key === ' ' || e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); skip(); } };
    c.onVis = function () { c.last = 0; };
    cv.addEventListener('click', c.onSkip); root.addEventListener('keydown', c.onKey, true); root.addEventListener('resize', c.onSkip); doc.addEventListener('visibilitychange', c.onVis);
    function tick(now) {
      if (cur !== c) return;
      var dt = c.last ? Math.min(0.1, (now - c.last) / 1000) : 0; c.last = now;
      var t0 = root.performance.now(); if (dt > 0.05) { sim.step(dt / 2); sim.step(dt / 2); } else sim.step(dt); var F = sim.frame(); g.draw(F, dpr);
      var ms = root.performance.now() - t0; st.frames++; st.avgMs += (ms - st.avgMs) / st.frames; if (ms > st.maxMs) st.maxMs = ms; if (F.n > st.points) st.points = F.n;
      if (F.phase !== state.phase) { state.phase = F.phase; if (opts.onPhase) try { opts.onPhase(F.phase); } catch (e) { /* ignore */ } }
      if (!c.revealed && F.reveal) { c.revealed = true; body.classList.remove('intro-pre'); if (opts.onPhase) try { opts.onPhase('reveal'); } catch (e) { /* ignore */ } }
      if (F.done) return finish(false);
      c.raf = root.requestAnimationFrame(tick);
    }
    c.raf = root.requestAnimationFrame(tick);
  }
  function play(opts) {
    opts = opts || {};
    if (state.playing) return;
    var off = false;
    try { off = /nointro/.test(root.location.hash) || !!root.localStorage.getItem('mgdesk.nointro'); } catch (e) { /* storage blocked */ }
    if (/legacyintro/.test(root.location.hash)) off = true;
    if (off || (root.matchMedia && root.matchMedia('(prefers-reduced-motion: reduce)').matches)) return legacyPlay(opts);
    try { startGL(opts); } catch (e) {
      if (cur) { var c = cur; cur = null; state.playing = false; if (c.cv.parentNode) c.cv.parentNode.removeChild(c.cv); if (c.hint.parentNode) c.hint.parentNode.removeChild(c.hint); }
      doc.body.classList.remove('intro-gl'); state.error = String(e && e.message || e);
      legacyPlay(opts);
    }
  }
  function skip() {
    if (state.engine === 'gl') { if (cur) finish(true); return; }
    if (legacy && typeof legacy.skip === 'function') legacy.skip();
  }
  root.MGIntro = { play: play, skip: skip, state: state, legacy: legacy, v2: api };
})(typeof window !== 'undefined' ? window : globalThis);
