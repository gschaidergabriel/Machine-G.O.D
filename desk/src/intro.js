/* Machine God Desk - INTRO ENGINE (design/SYSTEM.md section 2 + 4).
 * Plain ES2019, no dependencies, no eval, no external requests (assets only from opts.assetBase,
 * every failure tolerated). Works inlined in a browser <script> (window.MGIntro) and via node require
 * (module.exports) for tests.
 *
 *   MGIntro.play({assetBase:'/ui-assets/', onPhase(name), onDone()})
 *   MGIntro.skip()
 *   MGIntro.state   live object {status, phase, t, particles, avgFrameMs, frames, reduced, backdrop}
 *
 * Phases emitted in order: black heartbeat silhouette crack shatter burst smoke throw done.
 * Body classes: intro-pre (immediately), intro-throw (at 'throw'), intro-done (end, intro-pre removed).
 * Extra: CSS vars --mg-burst-x / --mg-burst-y (px) on <html> = burst centre for the panel throw.
 */
(function (root) {
  'use strict';

  // ------------------------------------------------------------------ CONFIG (all constants here)
  const CONFIG = {
    times: { black: 0, heartbeat: 0, silhouette: 1200, crack: 2600, shatter: 3000, burst: 3000, smoke: 3000, throw: 3200, done: 8000 },
    reducedTimes: { black: 0, heartbeat: 0, silhouette: 0, crack: 0, shatter: 0, burst: 0, smoke: 0, throw: 0, done: 400 },
    order: ['black', 'heartbeat', 'silhouette', 'crack', 'shatter', 'burst', 'smoke', 'throw', 'done'],
    skipFadeMs: 400,
    maxWallMs: 16000,                            // safety net: very slow machine -> auto skip after 2x the intro length of visible time
    dtClampMs: 50,
    dprCap: 2,
    zIndex: 9999,
    center: { x: 0.5, y: 0.5 },                  // burst / crack centre as screen fraction (= centre of screen-crack.png)
    heartbeat: { beats: [{ t: 150, a: 0.85, w: 95 }, { t: 430, a: 0.6, w: 95 }], ambient: 0.06, ambientRise: 0.2 },
    silhouette: {
      fadeMs: 800, heightFrac: 1.0, procAspect: 0.9, growth: 0.07,   // 'contain': image box is as tall as the screen, centred
      // eyes measured on monster-silhouette.png (768x768, red pixel blobs): centres + half sizes as fractions of the image box
      eyes: [{ x: 0.4816, y: 0.0745, rx: 0.0072, ry: 0.0033 }, { x: 0.5160, y: 0.0745, rx: 0.0072, ry: 0.0033 }],
      eyesProc: [{ x: 0.462, y: 0.175, rx: 0.016, ry: 0.0065 }, { x: 0.538, y: 0.175, rx: 0.016, ry: 0.0065 }],   // procedural fallback shape
      eyeGlow: 0.075, eyeIgniteAt: 1800, eyeIgniteMs: 500
    },
    crack: { rays: 18, growMs: 320, flashPeak: 0.95, flashDecayMs: 140, slamMs: 140 },
    shatter: { target: 75, min: 60, max: 90, gravity: 1800, spinMax: 10, fadeStartMs: 500, fadeMs: 1400, seed: 4242 },
    burst: { durMs: 1300, from: 0.4, to: 1.6, flashPeak: 0.35, flashDecayMs: 120, featherInner: 0.72 },   // elliptical alpha feather hides the PNG's rectangular edges
    shake: { silhouettePx: 3, crackPx: 10, crackDecayMs: 120, burstPx: 16, burstDecayMs: 350 },
    backdrop: { holdUntil: 3100, fadeMs: 400 },
    smoke: {
      start: 1200, count: 2400, min: 400, max: 3200,   // start low, ramp up to `count` (the >=2000 target) while frames stay fast
      slowMs: 20, fastMs: 12, panicMs: 60, reduceStep: 0.25, growStep: 0.25, evalFrames: 10,
      cloudShare: 0.58, fogShare: 0.06,                // shape mix: puff3 (cloud) / puff1 (wisp) carry the volume, puff2 = sparse ground fog
      layerScale: 0.3,                          // smoke layer is rendered at 30% resolution then upscaled (fill rate is the cost)
      inMs: 350, densityK: 3.6, tau0: 7,        // optical depth of the opaque mass
      sizeMin: 200, sizeMax: 420, sizeRef: 1400, sizeScaleMin: 0.6, sizeScaleMax: 1.3,
      blastMin: 60, blastMax: 440, buoy0: 70, buoy1: 8, buoyTau: 4,
      drag1: 1.3, drag2: 0.0025, turb: 40,
      curlK: 95, curlLen: 300, curlOct2: 2.3, curlTime: 0.2,
      lifeMin: 5, lifeMax: 9, glowShare: 0.1, glowAlpha: 0.5,
      pointerRadius: 150, pointerK: 12, pointerMaxImpulse: 900,
      baseFill: 0.9, maxParticleAlpha: 0.85,
      tones: [[24, 22, 30], [36, 28, 48], [54, 30, 58]], toneWeights: [0.55, 0.3, 0.15],
      spriteSize: 128, shapes: 3
    },
    assets: { silhouette: 'monster-silhouette.png', crack: 'screen-crack.png', burst: 'monster-burst.png', puffs: ['smoke-puff-1.png', 'smoke-puff-2.png', 'smoke-puff-3.png'] }
  };

  // ------------------------------------------------------------------ pure helpers
  const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
  const smooth = p => { p = clamp(p, 0, 1); return p * p * (3 - 2 * p); };
  const easeOut3 = p => { p = clamp(p, 0, 1); return 1 - Math.pow(1 - p, 3); };
  const easeIn3 = p => { p = clamp(p, 0, 1); return p * p * p; };

  function mulberry32(seed) {
    let a = seed >>> 0;
    return function () {
      a = (a + 0x6D2B79F5) >>> 0;
      let t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function createTimeline(config) {
    const cfg = config || CONFIG;
    const T = cfg.times || CONFIG.times;
    const order = cfg.order || CONFIG.order;
    const events = order.map((name, i) => ({ name: name, t: T[name], i: i }))
      .sort((a, b) => (a.t - b.t) || (a.i - b.i))
      .map(e => ({ name: e.name, t: e.t }));
    const total = T.done;
    return {
      events: events,
      duration: total,
      // last phase that has started at time t (ties: later in the canonical order wins)
      phaseAt: function (t) {
        let cur = events[0].name;
        for (let i = 0; i < events.length; i++) { if (events[i].t <= t) cur = events[i].name; else break; }
        return cur;
      },
      progress: function (t) { return clamp(t / total, 0, 1); },
      // events with prev < t_event <= t, in order
      eventsBetween: function (prev, t) { return events.filter(e => e.t > prev && e.t <= t); }
    };
  }

  // 3D value noise (2D + time), deterministic permutation table
  const PERM = (function () {
    const p = new Uint8Array(512);
    const a = [];
    for (let i = 0; i < 256; i++) a[i] = i;
    let s = 1337;
    for (let i = 255; i > 0; i--) {
      s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
      const j = s % (i + 1);
      const tmp = a[i]; a[i] = a[j]; a[j] = tmp;
    }
    for (let i = 0; i < 512; i++) p[i] = a[i & 255];
    return p;
  })();
  const lat = (ix, iy, iz) => PERM[PERM[PERM[ix & 255] + (iy & 255)] + (iz & 255)] / 127.5 - 1;
  const fade = t => t * t * t * (t * (t * 6 - 15) + 10);
  function noise3(x, y, z) {
    const fx = Math.floor(x), fy = Math.floor(y), fz = Math.floor(z);
    const ix = fx | 0, iy = fy | 0, iz = fz | 0;
    const tx = fade(x - fx), ty = fade(y - fy), tz = fade(z - fz);
    const l = (a, b, t) => a + (b - a) * t;
    return l(
      l(l(lat(ix, iy, iz), lat(ix + 1, iy, iz), tx), l(lat(ix, iy + 1, iz), lat(ix + 1, iy + 1, iz), tx), ty),
      l(l(lat(ix, iy, iz + 1), lat(ix + 1, iy, iz + 1), tx), l(lat(ix, iy + 1, iz + 1), lat(ix + 1, iy + 1, iz + 1), tx), ty),
      tz);
  }
  // potential psi(x,y,t) = two octaves; curl = (dpsi/dy, -dpsi/dx) is divergence free
  function psi(x, y, t) { return noise3(x, y, t) + 0.5 * noise3(x * 2.3 + 17.3, y * 2.3 - 9.1, t * 1.7 + 3.3); }
  const EPS = 0.05;
  function curlInto(x, y, t, out) {
    out[0] = (psi(x, y + EPS, t) - psi(x, y - EPS, t)) / (2 * EPS);
    out[1] = -(psi(x + EPS, y, t) - psi(x - EPS, y, t)) / (2 * EPS);
    return out;
  }
  function curl(x, y, t) { return curlInto(x, y, t, [0, 0]); }

  // adaptive particle count: avg frame time > slowMs -> -25% (min), < fastMs -> +10% (max)
  function adaptiveCount(current, avgFrameMs, cfg) {
    const c = cfg || CONFIG.smoke;
    let n = current;
    if (avgFrameMs > c.slowMs) n = Math.floor(current * (1 - c.reduceStep));
    else if (avgFrameMs < c.fastMs && avgFrameMs > 0) n = Math.ceil(current * (1 + c.growStep));
    return clamp(n, c.min, c.max);
  }

  // smoke density: 0 before the burst, 1 at smoke start, monotone non-increasing, exactly 0 at done
  function smokeDensity(t, config) {
    const cfg = config || CONFIG;
    const t0 = cfg.times.smoke, t1 = cfg.times.done;
    if (t < t0) return 0;
    if (t >= t1) return 0;
    const k = cfg.smoke.densityK, s = (t - t0) / (t1 - t0);
    return (Math.exp(-k * s) - Math.exp(-k)) / (1 - Math.exp(-k));
  }
  function backdropAlpha(t, config) {
    const b = (config || CONFIG).backdrop;
    return t < b.holdUntil ? 1 : 1 - smooth((t - b.holdUntil) / b.fadeMs);
  }

  // glass shards: jittered grid, each cell cut into 2 triangles; count within [min,max]
  function makeShards(W, H, rng, target, cfg) {
    const c = cfg || CONFIG.shatter;
    const half = (target || c.target) / 2;
    let cols = Math.max(2, Math.round(Math.sqrt(half * W / H)));
    let rows = Math.max(2, Math.round(half / cols));
    while (cols * rows * 2 > c.max && (cols > 2 || rows > 2)) { if (cols >= rows && cols > 2) cols--; else rows--; }
    while (cols * rows * 2 < c.min) { if (cols / rows < W / H) cols++; else rows++; }
    const cw = W / cols, ch = H / rows, pts = [];
    for (let j = 0; j <= rows; j++) {
      pts[j] = [];
      for (let i = 0; i <= cols; i++) {
        let x = i * cw, y = j * ch;
        if (i > 0 && i < cols) x += (rng() - 0.5) * cw * 0.7;
        if (j > 0 && j < rows) y += (rng() - 0.5) * ch * 0.7;
        pts[j][i] = [x, y];
      }
    }
    const out = [];
    for (let j = 0; j < rows; j++) {
      for (let i = 0; i < cols; i++) {
        const a = pts[j][i], b = pts[j][i + 1], d = pts[j + 1][i], e = pts[j + 1][i + 1];
        const tris = rng() < 0.5 ? [[a, b, e], [a, e, d]] : [[a, b, d], [b, e, d]];
        for (let k = 0; k < 2; k++) {
          const t = tris[k];
          out.push({ pts: t, cx: (t[0][0] + t[1][0] + t[2][0]) / 3, cy: (t[0][1] + t[1][1] + t[2][1]) / 3 });
        }
      }
    }
    return out;
  }

  // multiply the canvas alpha with an elliptical feather (1 inside `inner` of the radius, 0 at the box border):
  // a full-colour PNG with hard rectangular edges then never shows a rectangle
  function applyFeather(g, w, h, inner) {
    const r = w / 2, gr = (g.translate(w / 2, h / 2), g.scale(1, h / w), g.createRadialGradient(0, 0, 0, 0, 0, r));
    gr.addColorStop(0, 'rgba(0,0,0,1)'); gr.addColorStop(inner, 'rgba(0,0,0,1)'); gr.addColorStop(1, 'rgba(0,0,0,0)');
    g.globalCompositeOperation = 'destination-in';
    g.fillStyle = gr; g.fillRect(-r, -r, 2 * r, 2 * r);
    g.globalCompositeOperation = 'source-over';
    if (g.setTransform) g.setTransform(1, 0, 0, 1, 0, 0);
  }

  // procedural radial cracks (polylines), deterministic for a seed
  function makeCracks(W, H, cx, cy, rng, cfg) {
    const c = cfg || CONFIG.crack;
    const maxR = Math.hypot(W, H) * 0.6, lines = [];
    for (let i = 0; i < c.rays; i++) {
      let ang = (i / c.rays) * Math.PI * 2 + (rng() - 0.5) * 0.3;
      const len = maxR * (0.45 + 0.55 * rng());
      let x = cx, y = cy, d = 0;
      const poly = [[x, y]];
      const delay = rng() * 0.25;
      while (d < len) {
        const seg = 40 + rng() * 55;
        ang += (rng() - 0.5) * 0.36;
        x += Math.cos(ang) * seg; y += Math.sin(ang) * seg; d += seg;
        poly.push([x, y]);
        if (rng() < 0.22 && poly.length > 2) {
          let bx = x, by = y, ba = ang + (rng() < 0.5 ? -1 : 1) * (0.4 + rng() * 0.5);
          const bp = [[bx, by]], bn = 3 + Math.floor(rng() * 4);
          for (let k = 0; k < bn; k++) {
            const s2 = 25 + rng() * 40;
            ba += (rng() - 0.5) * 0.5;
            bx += Math.cos(ba) * s2; by += Math.sin(ba) * s2; bp.push([bx, by]);
          }
          lines.push({ pts: bp, delay: Math.min(0.6, delay + 0.2 + rng() * 0.15), w: 0.6 });
        }
      }
      lines.push({ pts: poly, delay: delay, w: 1 });
    }
    return lines;
  }

  // ------------------------------------------------------------------ real environment
  const sharedFlags = {};   // once-per-page-load flag for the real window
  let current = null;       // active run (skip() acts on it)

  function realEnv() {
    const w = root;
    let ls = null;
    try { ls = w.localStorage; } catch (e) { ls = null; }
    return {
      window: w, document: w.document, performance: w.performance || Date,
      requestAnimationFrame: function (cb) { return w.requestAnimationFrame(cb); },
      cancelAnimationFrame: function (id) { return w.cancelAnimationFrame(id); },
      localStorage: ls, location: w.location, Image: w.Image,
      matchMedia: w.matchMedia ? w.matchMedia.bind(w) : null,
      flags: sharedFlags
    };
  }

  // ------------------------------------------------------------------ the engine
  const state = {
    status: 'idle', phase: null, t: 0, particles: 0, avgFrameMs: 0, frames: 0,
    reduced: false, backdrop: 0, shards: 0, texturedSmoke: false, images: {}, stats: {}
  };

  function skip() { if (current) current.skip(); }

  function play(opts, envIn) {
    opts = opts || {};
    const env = envIn || realEnv();
    if (!env.flags) env.flags = {};
    const doc = env.document, win = env.window;
    const body = doc && doc.body;
    if (!body) {   // script ran before <body> exists: retry once the DOM is there
      if (doc && doc.addEventListener) doc.addEventListener('DOMContentLoaded', function () { play(opts, envIn); });
      return;
    }
    const cls = body.classList;
    const callPhase = name => { try { if (typeof opts.onPhase === 'function') opts.onPhase(name); } catch (e) { /* consumer errors must not break the intro */ } };
    const callDone = () => { try { if (typeof opts.onDone === 'function') opts.onDone(); } catch (e) { /* ignore */ } };

    if (current) return;                                  // already running
    let noIntro = false;
    try { if (env.location && env.location.hash === '#nointro') noIntro = true; } catch (e) { /* ignore */ }
    try { if (env.localStorage && env.localStorage.getItem('mgdesk.nointro') === '1') noIntro = true; } catch (e) { /* ignore */ }
    if (env.flags.played || noIntro) {                    // once per page load / opt-out
      env.flags.played = true;
      cls.remove('intro-pre');
      cls.add('intro-done');
      state.status = 'done';
      state.phase = 'done';
      callPhase('done');
      callDone();
      return;
    }
    env.flags.played = true;

    const assetBase = typeof opts.assetBase === 'string' ? opts.assetBase : '/ui-assets/';
    let reduced = false;
    try { reduced = !!(env.matchMedia && env.matchMedia('(prefers-reduced-motion: reduce)').matches); } catch (e) { reduced = false; }

    const C = CONFIG, SC = C.smoke;
    const tl = createTimeline(reduced ? { times: C.reducedTimes, order: C.order } : C);
    const T = C.times;
    const raf = env.requestAnimationFrame, caf = env.cancelAnimationFrame;
    const now = () => env.performance.now();

    let W = 1280, H = 720, dpr = 1;
    function measure() {
      W = (win && win.innerWidth) || 1280; H = (win && win.innerHeight) || 720;
      dpr = Math.min(C.dprCap, (win && win.devicePixelRatio) || 1);
    }
    measure();

    // --- DOM
    const backdrop = doc.createElement('div');
    backdrop.id = 'mg-intro-bg';
    const bs = backdrop.style;
    bs.position = 'fixed'; bs.top = '0'; bs.left = '0'; bs.right = '0'; bs.bottom = '0';
    bs.width = '100%'; bs.height = '100%';
    bs.background = '#000'; bs.zIndex = String(C.zIndex - 1); bs.opacity = '1'; bs.pointerEvents = reduced ? 'auto' : 'none';
    body.appendChild(backdrop);

    let canvas = null, ctx = null;
    if (!reduced) {
      canvas = doc.createElement('canvas');
      canvas.id = 'mg-intro';
      const cs = canvas.style;
      cs.position = 'fixed'; cs.top = '0'; cs.left = '0'; cs.right = '0'; cs.bottom = '0';
      cs.width = '100%'; cs.height = '100%'; cs.zIndex = String(C.zIndex); cs.pointerEvents = 'auto'; cs.opacity = '1';
      body.appendChild(canvas);
      ctx = canvas.getContext('2d');
    }
    function sizeCanvas() {
      if (!canvas) return;
      canvas.width = Math.max(1, Math.round(W * dpr));
      canvas.height = Math.max(1, Math.round(H * dpr));
    }
    sizeCanvas();
    const bx = Math.round(W * C.center.x), by = Math.round(H * C.center.y);
    try {
      doc.documentElement.style.setProperty('--mg-burst-x', bx + 'px');
      doc.documentElement.style.setProperty('--mg-burst-y', by + 'px');
    } catch (e) { /* ignore */ }

    cls.add('intro-pre');
    state.status = 'playing'; state.phase = null; state.t = 0; state.frames = 0; state.reduced = reduced;
    state.particles = 0; state.avgFrameMs = 0; state.shards = 0; state.backdrop = 1; state.stats = {};

    // --- assets (all optional)
    const imgs = {};
    let burstCv = null;      // burst PNG with the elliptical alpha feather applied (built once, right after decode)
    function loadImg(key, file) {
      if (!env.Image) return;
      try {
        const im = new env.Image();
        const ok = function () { imgs[key] = im; state.images[key] = true; if (key === 'burst') buildBurstMask(im); };
        const bad = function () { state.images[key] = false; };
        im.src = assetBase + file;
        if (typeof im.decode === 'function') im.decode().then(ok, bad);   // pre-decode: no decode hitch mid-animation
        else { im.onload = ok; im.onerror = bad; }
      } catch (e) { /* ignore */ }
    }
    if (!reduced) {
      loadImg('silhouette', C.assets.silhouette); loadImg('crack', C.assets.crack); loadImg('burst', C.assets.burst);
      C.assets.puffs.forEach((f, i) => loadImg('puff' + i, f));
    }
    const imgOk = k => { const im = imgs[k]; return !!(im && im.naturalWidth > 0); };
    function buildBurstMask(im) {
      try {
        const c = doc.createElement('canvas'); c.width = im.naturalWidth; c.height = im.naturalHeight;
        const g = c.getContext('2d'); g.drawImage(im, 0, 0);
        applyFeather(g, c.width, c.height, C.burst.featherInner);
        burstCv = c;
      } catch (e) { burstCv = null; }
    }
    let burstSc = null, burstKey = '';
    function burstScaled() {   // feathered burst pre-scaled to 'contain' size (never larger than the viewport): one drawImage per frame
      const key = W + 'x' + H + 'x' + dpr;
      if (burstSc && burstKey === key) return burstSc;
      const k = Math.min(W / burstCv.width, H / burstCv.height), c = doc.createElement('canvas');
      c.width = Math.max(1, Math.round(burstCv.width * k * dpr)); c.height = Math.max(1, Math.round(burstCv.height * k * dpr));
      c.getContext('2d').drawImage(burstCv, 0, 0, c.width, c.height);
      burstKey = key; return (burstSc = c);
    }
    // an asset counts as usable only if it was decoded when its phase starts (latched then, so no mid-phase pop)
    const use = { sil: false, crack: false, burst: false, puff: [false, false, false] };
    state.use = use;

    // --- run bookkeeping
    let t = 0, last = now(), evIdx = 0, mode = reduced ? 'reduced' : 'full', skipT = 0, finished = false, rafId = null, paused = false;
    const ring = []; let ringSum = 0, sinceEval = 0, wallMs = 0;
    const run = { skip: doSkip };
    current = run;

    // --- smoke / shards / cracks / procedural shapes (created lazily)
    const rng = mulberry32(C.shatter.seed);
    let cracks = null, shards = null, cap = null, shapeStar = null;
    let sm = null;   // smoke state
    let sprites = null, glowSprite = null, spritesRot = false, sctxLayer = null, layer = null;

    const ptr = { x: 0, y: 0, has: false, dx: 0, dy: 0 };

    function emit(name, real) {
      state.phase = name;
      if (name === 'throw') cls.add('intro-throw');
      if (real) {
        if (name === 'silhouette') use.sil = imgOk('silhouette');
        else if (name === 'crack') use.crack = imgOk('crack');
        else if (name === 'shatter') startShatter();
        else if (name === 'burst') { use.burst = !!burstCv; if (use.burst) burstScaled(); }
        else if (name === 'smoke') { use.puff = [imgOk('puff0'), imgOk('puff1'), imgOk('puff2')]; startSmoke(); }
      }
      if (name !== 'done') callPhase(name);
    }

    function finish() {
      if (finished) return;
      finished = true;
      if (rafId !== null && caf) { try { caf(rafId); } catch (e) { /* ignore */ } }
      rafId = null;
      try { win.removeEventListener('pointermove', onPointer); win.removeEventListener('resize', onResize); } catch (e) { /* ignore */ }
      try { doc.removeEventListener('keydown', onKey, true); doc.removeEventListener('visibilitychange', onVis); } catch (e) { /* ignore */ }
      if (canvas) { canvas.style.pointerEvents = 'none'; if (canvas.parentNode) canvas.parentNode.removeChild(canvas); }
      if (backdrop.parentNode) backdrop.parentNode.removeChild(backdrop);
      canvas = null; ctx = null; sm = null; shards = null; cap = null; burstSc = null; layer = null; sctxLayer = null; sprites = null; cracks = null;
      cls.remove('intro-pre');
      cls.add('intro-done');
      current = null;
      state.status = 'done'; state.phase = 'done'; state.particles = 0; state.backdrop = 0; state.shards = 0;
      callPhase('done');
      callDone();
    }

    function doSkip() {
      if (finished || mode === 'skipping' || mode === 'reduced') return;
      // emit every phase not yet emitted (except done), compressed, then fade out
      while (evIdx < tl.events.length && tl.events[evIdx].name !== 'done') { emit(tl.events[evIdx].name, false); evIdx++; }
      mode = 'skipping'; skipT = 0; state.status = 'skipping';
      if (canvas) canvas.style.pointerEvents = 'none';
      backdrop.style.pointerEvents = 'none';
      schedule();
    }

    // --- events
    function onPointer(e) {
      const x = e.clientX, y = e.clientY;
      if (ptr.has) { ptr.dx += x - ptr.x; ptr.dy += y - ptr.y; }
      ptr.x = x; ptr.y = y; ptr.has = true;
    }
    function onKey(e) {
      const k = e.key;
      if (k === 'Escape' || k === ' ' || k === 'Spacebar' || e.code === 'Space') {
        if (e.preventDefault) e.preventDefault();
        if (e.stopPropagation) e.stopPropagation();
        doSkip();
      }
    }
    function onClick() { doSkip(); }
    function onResize() {
      measure(); sizeCanvas(); cracks = null;
      if (layer) { layer.width = Math.ceil(W * SC.layerScale); layer.height = Math.ceil(H * SC.layerScale); }
    }
    function onVis() {
      if (finished) return;
      if (doc.hidden) {
        paused = true;
        if (rafId !== null && caf) { try { caf(rafId); } catch (e) { /* ignore */ } }
        rafId = null;
      } else {   // visible again (also when the page was hidden from the very start: nothing was paused yet, but nothing is scheduled either)
        paused = false; last = now(); schedule();
      }
    }
    try { win.addEventListener('pointermove', onPointer); win.addEventListener('resize', onResize); } catch (e) { /* ignore */ }
    try { doc.addEventListener('keydown', onKey, true); doc.addEventListener('visibilitychange', onVis); } catch (e) { /* ignore */ }
    try { (canvas || backdrop).addEventListener('click', onClick); backdrop.addEventListener('click', onClick); } catch (e) { /* ignore */ }

    function schedule() {
      if (finished || rafId !== null || paused || (doc && doc.hidden)) return;
      rafId = raf(frame);
    }

    // ---------------------------------------------------------------- drawing: pre-3000
    function shakeAt(tt) {
      const S = C.shake;
      let a = S.silhouettePx * smooth((tt - T.silhouette) / (T.crack - T.silhouette));
      if (tt >= T.crack) a += S.crackPx * Math.exp(-(tt - T.crack) / S.crackDecayMs);
      if (tt >= T.burst) a += S.burstPx * Math.exp(-(tt - T.burst) / S.burstDecayMs);
      if (tt < T.silhouette) a = 0;
      return { x: a * (Math.sin(tt * 0.093) + 0.7 * Math.sin(tt * 0.171 + 1)), y: a * (Math.sin(tt * 0.117 + 2) + 0.6 * Math.sin(tt * 0.211)) };
    }

    function drawHeartbeat(tt) {
      const H0 = C.heartbeat;
      let pulse = 0;
      if (tt < T.silhouette) for (let i = 0; i < H0.beats.length; i++) { const b = H0.beats[i]; pulse += b.a * Math.exp(-Math.pow((tt - b.t) / b.w, 2)); }
      const base = H0.ambient + (tt < T.silhouette ? 0 : H0.ambientRise * smooth((tt - T.silhouette) / (T.crack - T.silhouette)));
      const I = base + pulse;
      if (I < 0.01) return;
      const r = Math.min(W, H) * (0.35 + 0.25 * I) * 1.4;
      const g = ctx.createRadialGradient(bx, by, 0, bx, by, r);
      g.addColorStop(0, 'rgba(255,77,94,' + clamp(0.6 * I, 0, 1).toFixed(3) + ')');
      g.addColorStop(0.45, 'rgba(122,77,255,' + clamp(0.28 * I, 0, 1).toFixed(3) + ')');
      g.addColorStop(1, 'rgba(60,30,140,0)');
      ctx.globalCompositeOperation = 'lighter';
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, W, H);
      ctx.globalCompositeOperation = 'source-over';
    }

    function silBox(tt) {
      const S = C.silhouette, p = smooth((tt - T.silhouette) / (T.crack - T.silhouette));
      const bh = H * S.heightFrac * (1 + S.growth * p);
      const im = use.sil ? imgs.silhouette : null;
      const bw = im ? bh * im.naturalWidth / im.naturalHeight : bh * S.procAspect;
      return { x: (W - bw) / 2, y: (H - bh) / 2, w: bw, h: bh, im: im };   // 'contain', centred
    }

    function drawSilhouette(tt) {
      if (tt < T.silhouette) return;
      const S = C.silhouette, a = smooth((tt - T.silhouette) / S.fadeMs), b = silBox(tt);
      ctx.globalAlpha = a;
      if (b.im) {
        ctx.drawImage(b.im, b.x, b.y, b.w, b.h);
      } else {
        const poly = silPoly();
        ctx.beginPath();
        for (let i = 0; i < poly.length; i++) { const x = b.x + poly[i][0] * b.w, y = b.y + poly[i][1] * b.h; if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y); }
        ctx.closePath();
        const g = ctx.createLinearGradient(0, b.y, 0, b.y + b.h);
        g.addColorStop(0, '#0d0614'); g.addColorStop(1, '#030106');
        ctx.fillStyle = g; ctx.fill();
        ctx.lineJoin = 'round';   // rim light: two strokes instead of shadowBlur
        ctx.lineWidth = 9; ctx.strokeStyle = 'rgba(255,77,94,' + (0.12 * a).toFixed(3) + ')'; ctx.stroke();
        ctx.lineWidth = 2; ctx.strokeStyle = 'rgba(160,110,255,' + (0.55 * a).toFixed(3) + ')'; ctx.stroke();
      }
      ctx.globalAlpha = 1;
      // eyes ignite
      const ig = smooth((tt - S.eyeIgniteAt) / S.eyeIgniteMs) * (0.88 + 0.12 * Math.sin(tt * 0.031) * Math.sin(tt * 0.0173));
      if (ig > 0.01) {
        ctx.globalCompositeOperation = 'lighter';
        const E = b.im ? S.eyes : S.eyesProc;
        for (let i = 0; i < E.length; i++) {
          const ex = b.x + E[i].x * b.w, ey = b.y + E[i].y * b.h, gr = b.w * S.eyeGlow * (0.6 + ig);
          const g = ctx.createRadialGradient(ex, ey, 0, ex, ey, gr);
          g.addColorStop(0, 'rgba(255,200,170,' + (0.95 * ig).toFixed(3) + ')');
          g.addColorStop(0.25, 'rgba(255,77,94,' + (0.6 * ig).toFixed(3) + ')');
          g.addColorStop(1, 'rgba(122,77,255,0)');
          ctx.fillStyle = g; ctx.fillRect(ex - gr, ey - gr, gr * 2, gr * 2);
          ctx.fillStyle = 'rgba(255,235,210,' + ig.toFixed(3) + ')';
          ctx.beginPath(); ctx.ellipse(ex, ey, b.w * E[i].rx, b.w * E[i].ry, b.im ? 0 : (i ? -0.25 : 0.25), 0, Math.PI * 2); ctx.fill();
        }
        ctx.globalCompositeOperation = 'source-over';
      }
    }
    function silPoly() {
      if (shapeStar && shapeStar.sil) return shapeStar.sil;
      // right half, top-centre going clockwise; mirrored for the left half
      const R = [[0.50, 0.08], [0.545, 0.05], [0.60, 0.0], [0.585, 0.09], [0.60, 0.15], [0.58, 0.24], [0.56, 0.29], [0.60, 0.33],
        [0.72, 0.36], [0.86, 0.34], [0.97, 0.42], [0.93, 0.55], [0.98, 0.70], [0.90, 0.82], [0.80, 0.78], [0.76, 0.95], [0.70, 1.0], [0.5, 1.0]];
      const left = R.slice(0, R.length - 1).reverse().map(p => [1 - p[0], p[1]]);   // back up the left side
      shapeStar = shapeStar || {};
      shapeStar.sil = R.concat(left);
      return shapeStar.sil;
    }

    function drawCracks(tt) {
      if (tt < T.crack) return;
      const K = C.crack, since = tt - T.crack;
      if (use.crack) {
        const im = imgs.crack, sl = 1 + 0.2 * (1 - easeOut3(since / K.slamMs));
        const s = Math.max(W / im.naturalWidth, H / im.naturalHeight) * sl;
        ctx.drawImage(im, W / 2 - im.naturalWidth * s / 2, H / 2 - im.naturalHeight * s / 2, im.naturalWidth * s, im.naturalHeight * s);
      } else {
        if (!cracks) cracks = makeCracks(W, H, bx, by, mulberry32(777), K);
        const p = easeOut3(since / K.growMs);
        ctx.lineCap = 'round'; ctx.lineJoin = 'round';
        for (let pass = 0; pass < 2; pass++) {
          ctx.strokeStyle = pass === 0 ? 'rgba(0,0,0,0.65)' : 'rgba(232,242,255,0.95)';
          for (let i = 0; i < cracks.length; i++) {
            const L = cracks[i], f = clamp((p - L.delay) / (1 - L.delay), 0, 1);
            if (f <= 0) continue;
            ctx.lineWidth = (pass === 0 ? 4 : 1.5) * L.w;
            const n = Math.max(1, Math.floor(f * (L.pts.length - 1)));
            ctx.beginPath(); ctx.moveTo(L.pts[0][0], L.pts[0][1]);
            for (let k = 1; k <= n; k++) ctx.lineTo(L.pts[k][0], L.pts[k][1]);
            ctx.stroke();
          }
        }
        const g = ctx.createRadialGradient(bx, by, 0, bx, by, 90);
        g.addColorStop(0, 'rgba(255,255,255,' + (0.7 * p).toFixed(3) + ')'); g.addColorStop(1, 'rgba(255,255,255,0)');
        ctx.fillStyle = g; ctx.fillRect(bx - 90, by - 90, 180, 180);
      }
    }

    function flashAlpha(tt) {
      let a = 0;
      if (tt >= T.crack) a = Math.max(a, C.crack.flashPeak * Math.exp(-(tt - T.crack) / C.crack.flashDecayMs));
      if (tt >= T.burst) a = Math.max(a, C.burst.flashPeak * Math.exp(-(tt - T.burst) / C.burst.flashDecayMs));
      return a < 0.01 ? 0 : a;
    }

    // ---------------------------------------------------------------- shatter
    function startShatter() {
      if (!ctx) return;
      try {
        cap = doc.createElement('canvas'); cap.width = canvas.width; cap.height = canvas.height;
        cap.getContext('2d').drawImage(canvas, 0, 0);
      } catch (e) { cap = null; }
      const geo = makeShards(W, H, rng, C.shatter.target, C.shatter);
      const diag = Math.hypot(W, H), SH = C.shatter;
      shards = geo.map(g => {
        const dx = g.cx - bx, dy = g.cy - by, d = Math.hypot(dx, dy) || 1, z = rng();
        const sp = (200 + 700 * rng()) * (1.25 - Math.min(1, d / diag));
        let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
        g.pts.forEach(p => { x0 = Math.min(x0, p[0]); y0 = Math.min(y0, p[1]); x1 = Math.max(x1, p[0]); y1 = Math.max(y1, p[1]); });
        return {
          g: g, z: z, ox: 0, oy: 0, vx: dx / d * sp * 0.7, vy: dy / d * sp * 0.5 - 150 * rng(),
          gr: SH.gravity * (0.7 + 0.6 * z), ang: 0, spin: (rng() - 0.5) * SH.spinMax,
          bb: [x0, y0, x1 - x0, y1 - y0]
        };
      });
      shards.forEach(bakeShard);
      if (cap) { cap.width = cap.height = 1; }   // pixels now live in the shard canvases
      cap = null;
      state.shards = shards.length;
    }

    // each shard is rasterised ONCE into its own small canvas (clip, captured pixels, bevel and glass edge baked in);
    // per frame it is only a transform + drawImage + globalAlpha (no clip, no path, no gradient)
    function bakeShard(s) {
      const g = s.g, PAD = 2, x0 = s.bb[0] - PAD, y0 = s.bb[1] - PAD, w = s.bb[2] + 2 * PAD, h = s.bb[3] + 2 * PAD;
      s.dx = x0 - g.cx; s.dy = y0 - g.cy; s.dw = w; s.dh = h; s.img = null;
      try {
        const c = doc.createElement('canvas'); c.width = Math.max(1, Math.ceil(w * dpr)); c.height = Math.max(1, Math.ceil(h * dpr));
        const k = c.getContext('2d'); k.scale(dpr, dpr); k.translate(-x0, -y0);
        k.beginPath(); k.moveTo(g.pts[0][0], g.pts[0][1]); k.lineTo(g.pts[1][0], g.pts[1][1]); k.lineTo(g.pts[2][0], g.pts[2][1]); k.closePath();
        k.fillStyle = 'rgba(4,2,8,0.94)'; k.fill(); k.save(); k.clip();
        if (cap) k.drawImage(cap, s.bb[0] * dpr, s.bb[1] * dpr, s.bb[2] * dpr, s.bb[3] * dpr, s.bb[0], s.bb[1], s.bb[2], s.bb[3]);
        const hl = k.createLinearGradient(s.bb[0], s.bb[1], s.bb[0] + s.bb[2], s.bb[1] + s.bb[3]);   // bevel: light from the top left
        hl.addColorStop(0, 'rgba(255,255,255,0.16)'); hl.addColorStop(0.5, 'rgba(255,255,255,0)'); hl.addColorStop(1, 'rgba(0,0,0,0.22)');
        k.fillStyle = hl; k.fillRect(x0, y0, w, h);
        k.strokeStyle = 'rgba(210,225,255,0.35)'; k.lineWidth = 2; k.stroke();   // glass edge (inner half visible: clip)
        k.restore(); s.img = c;
      } catch (e) { s.img = null; }
    }

    function drawShards(tt) {
      if (!shards) return;
      const SH = C.shatter, age = (tt - T.shatter) / 1000, dtS = lastDt / 1000;
      const alpha = 1 - smooth((tt - T.shatter - SH.fadeStartMs) / SH.fadeMs);
      if (alpha <= 0.002) return;
      ctx.globalAlpha = alpha;
      for (let i = 0; i < shards.length; i++) {
        const s = shards[i], g = s.g;
        if (dtS > 0) {
          s.vy += s.gr * dtS; s.vx *= Math.exp(-0.6 * dtS);
          s.ox += s.vx * dtS; s.oy += s.vy * dtS; s.ang += s.spin * dtS;
        }
        if (!s.img || g.cy + s.oy > H + 600) continue;   // not baked, or fallen far below the screen
        const sc = (1 + s.z * 0.9 * age) * dpr, co = Math.cos(s.ang) * sc, si = Math.sin(s.ang) * sc;
        ctx.setTransform(co, si, -si, co, (g.cx + s.ox) * dpr, (g.cy + s.oy) * dpr);
        ctx.drawImage(s.img, s.dx, s.dy, s.dw, s.dh);
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.globalAlpha = 1;
    }

    // ---------------------------------------------------------------- burst
    function drawBurst(tt) {
      const B = C.burst, p = (tt - T.burst) / B.durMs;
      if (p <= 0 || p >= 1) return;
      const s = B.from + (B.to - B.from) * easeIn3(p);
      const a = smooth(p / 0.15) * (1 - smooth((p - 0.65) / 0.35));
      const sh = shakeAt(tt);
      ctx.save();
      ctx.translate(sh.x, sh.y);
      ctx.globalAlpha = a;
      if (use.burst) {   // 'contain' (fits the screen at s=1), feathered so no rectangular edge shows
        const cv = burstScaled(), w = cv.width / dpr * s, h = cv.height / dpr * s;
        ctx.drawImage(cv, bx - w / 2, by - h / 2, w, h);
      } else {
        const R = Math.min(W, H) * 0.35 * s;
        if (!shapeStar || !shapeStar.burst) {
          shapeStar = shapeStar || {};
          const r2 = mulberry32(99), n = 28, arr = [];
          for (let i = 0; i < n * 2; i++) arr.push(i % 2 ? 0.45 + 0.1 * r2() : 0.8 + 0.4 * r2());
          shapeStar.burst = arr;
        }
        ctx.globalCompositeOperation = 'lighter';
        const g = ctx.createRadialGradient(bx, by, 0, bx, by, R * 1.5);
        g.addColorStop(0, 'rgba(255,230,230,0.9)'); g.addColorStop(0.3, 'rgba(255,77,94,0.6)'); g.addColorStop(0.7, 'rgba(122,77,255,0.3)'); g.addColorStop(1, 'rgba(60,30,140,0)');
        ctx.fillStyle = g; ctx.fillRect(bx - R * 1.5, by - R * 1.5, R * 3, R * 3);
        ctx.globalCompositeOperation = 'source-over';
        const arr = shapeStar.burst;
        ctx.beginPath();
        for (let i = 0; i < arr.length; i++) {
          const ang = (i / arr.length) * Math.PI * 2 - Math.PI / 2, r = R * arr[i] * 0.75;
          const x = bx + Math.cos(ang) * r, y = by + Math.sin(ang) * r * 1.1;
          if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
        }
        ctx.closePath(); ctx.fillStyle = '#07030c'; ctx.fill();
        ctx.globalCompositeOperation = 'lighter';
        ctx.fillStyle = 'rgba(255,90,70,0.95)';
        [-1, 1].forEach(sg => { ctx.beginPath(); ctx.ellipse(bx + sg * R * 0.2, by - R * 0.12, R * 0.09, R * 0.035, sg * -0.3, 0, Math.PI * 2); ctx.fill(); });
        ctx.globalCompositeOperation = 'source-over';
      }
      ctx.restore();
      ctx.globalAlpha = 1;
    }

    // ---------------------------------------------------------------- smoke
    function makeSprites() {
      const size = SC.spriteSize, doc2 = doc, out = [], tones = SC.tones;
      const PUFF = [2, 0, 1];   // shape 0 = puff3 (round cloud), 1 = puff1 (wisp), 2 = puff2 (fog band)
      const useTex = use.puff.some(Boolean);
      spritesRot = false;
      for (let sh = 0; sh < SC.shapes; sh++) {
        out[sh] = [];
        for (let tn = 0; tn < tones.length; tn++) {
          const c = doc2.createElement('canvas'); c.width = size; c.height = size;
          const g = c.getContext('2d'), col = tones[tn], r = mulberry32(31 * sh + 7 * tn + 5);
          const rgba = (cc, a) => 'rgba(' + (cc[0] | 0) + ',' + (cc[1] | 0) + ',' + (cc[2] | 0) + ',' + a + ')';
          if (use.puff[PUFF[sh]]) {
            g.drawImage(imgs['puff' + PUFF[sh]], 0, 0, size, size);   // the PNGs carry real alpha: used directly
            try {   // only an image WITHOUT alpha (opaque corners) gets luminance-as-alpha
              const d = g.getImageData(0, 0, size, size), px = d.data;
              if (px[3] > 200 && px[(size * size - 1) * 4 + 3] > 200) {
                for (let k = 0; k < px.length; k += 4) { px[k + 3] = Math.round((px[k] + px[k + 1] + px[k + 2]) / 3); }
                g.putImageData(d, 0, 0);
              }
            } catch (e) { /* tainted canvas: use alpha as is */ }
            g.globalCompositeOperation = 'source-atop';   // tint charcoal/violet, keep a little of the PNG's own shading
            g.fillStyle = rgba(col, 0.82); g.fillRect(0, 0, size, size);
            g.globalCompositeOperation = 'source-over';
            if (sh !== 2) spritesRot = true;
          } else {
            const blob = (x, y, rad, cc, a) => {
              const gr = g.createRadialGradient(x, y, 0, x, y, rad);
              gr.addColorStop(0, rgba(cc, a)); gr.addColorStop(0.55, rgba(cc, a * 0.45)); gr.addColorStop(1, rgba(cc, 0));
              g.fillStyle = gr; g.fillRect(x - rad, y - rad, rad * 2, rad * 2);
            };
            blob(size / 2, size / 2, size * 0.5, col, 0.9);
            for (let k = 0; k < 7; k++) {
              const a = r() * Math.PI * 2, d = r() * size * 0.12, j = (r() - 0.5) * 24;
              blob(size / 2 + Math.cos(a) * d, size / 2 + Math.sin(a) * d, size * (0.18 + 0.12 * r()), [col[0] + j, col[1] + j, col[2] + j], 0.5);
            }
          }
          out[sh][tn] = c;
        }
      }
      sprites = out;
      state.texturedSmoke = useTex;
      // glow sprite (additive)
      const gs = doc2.createElement('canvas'); gs.width = gs.height = size;
      const g2 = gs.getContext('2d'), gg = g2.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
      gg.addColorStop(0, 'rgba(255,170,185,0.9)'); gg.addColorStop(0.35, 'rgba(255,77,94,0.5)'); gg.addColorStop(0.7, 'rgba(122,77,255,0.2)'); gg.addColorStop(1, 'rgba(122,77,255,0)');
      g2.fillStyle = gg; g2.fillRect(0, 0, size, size);
      glowSprite = gs;
    }

    function spawn(i, init) {
      const S = sm, r = Math.random;
      const sizeScale = clamp(Math.sqrt(W * H) / SC.sizeRef, SC.sizeScaleMin, SC.sizeScaleMax);
      const sr = r(), shape = sr < SC.fogShare ? 2 : (sr < SC.fogShare + SC.cloudShare ? 0 : 1);
      const glow = shape !== 2 && r() < SC.glowShare;
      S.glow[i] = glow ? 1 : 0;
      S.size[i] = (SC.sizeMin + (SC.sizeMax - SC.sizeMin) * r()) * sizeScale * (glow ? 0.6 : 1);
      S.shape[i] = shape;
      const tr = r(); let acc = 0, tone = 0;
      for (let k = 0; k < SC.toneWeights.length; k++) { acc += SC.toneWeights[k]; if (tr <= acc) { tone = k; break; } tone = k; }
      S.tone[i] = tone;
      S.rot[i] = r() * 6.283; S.rotV[i] = (r() - 0.5) * 0.6;
      S.invTau[i] = 1 / (SC.lifeMin + (SC.lifeMax - SC.lifeMin) * r());
      if (shape === 2) {   // low ground fog: stays in the lower quarter, drifts sideways
        S.x[i] = W * r(); S.y[i] = H * (0.72 + 0.3 * r()); S.vx[i] = (r() - 0.5) * 60; S.vy[i] = 0; S.age[i] = init === 'blast' ? r() * 0.6 : 1;
      } else if (init === 'blast') {
        S.x[i] = -80 + (W + 160) * r(); S.y[i] = -80 + (H + 160) * r();
        const dx = S.x[i] - bx, dy = S.y[i] - by, d = Math.hypot(dx, dy) || 1, sp = SC.blastMin + (SC.blastMax - SC.blastMin) * r();
        S.vx[i] = dx / d * sp; S.vy[i] = dy / d * sp; S.age[i] = r() * 0.6;
      } else if (init === 'recycle') {
        S.x[i] = W * r(); S.y[i] = H + S.size[i] * 0.4 * r();
        S.vx[i] = (r() - 0.5) * 40; S.vy[i] = r() * 30; S.age[i] = S.age[i] * 0.5;
      } else {   // 'fill' (count grew): anywhere on screen
        S.x[i] = W * r(); S.y[i] = H * r(); S.vx[i] = (r() - 0.5) * 30; S.vy[i] = (r() - 0.5) * 30; S.age[i] = 1;
      }
    }

    function startSmoke() {
      if (!ctx) return;
      makeSprites();
      const N = SC.max;
      sm = {
        count: SC.start,
        x: new Float32Array(N), y: new Float32Array(N), vx: new Float32Array(N), vy: new Float32Array(N), age: new Float32Array(N),
        size: new Float32Array(N), rot: new Float32Array(N), rotV: new Float32Array(N), invTau: new Float32Array(N),
        shape: new Uint8Array(N), tone: new Uint8Array(N), glow: new Uint8Array(N)
      };
      for (let i = 0; i < N; i++) spawn(i, 'blast');
      layer = doc.createElement('canvas');
      layer.width = Math.ceil(W * SC.layerScale); layer.height = Math.ceil(H * SC.layerScale);
      sctxLayer = layer.getContext('2d');
      state.particles = sm.count;
    }

    const cv = [0, 0];
    function stepSmoke(dtS, tt) {
      const S = sm, n = S.count, ts = tt / 1000;
      const L1 = 1 / SC.curlLen, tz = ts * SC.curlTime;
      const hasPush = (ptr.dx !== 0 || ptr.dy !== 0) && ptr.has;
      const R = SC.pointerRadius, R2 = R * R;
      const d1 = Math.exp(-SC.drag1 * dtS);
      for (let i = 0; i < n; i++) {
        let x = S.x[i], y = S.y[i], vx = S.vx[i], vy = S.vy[i];
        // curl-noise advection (field units are lattice cells)
        curlInto(x * L1 + ts * 0.05, y * L1, tz, cv);
        const cu = cv[0] * SC.curlK, cw = cv[1] * SC.curlK;
        // buoyancy (up = -y), decaying with the particle's age
        const age = S.age[i];
        vy -= (SC.buoy0 * Math.exp(-age / SC.buoyTau) + SC.buoy1) * dtS * (S.shape[i] === 2 ? 0.15 : 1);   // fog barely rises
        // turbulence
        vx += (Math.random() - 0.5) * SC.turb * dtS * 2; vy += (Math.random() - 0.5) * SC.turb * dtS * 2;
        // pointer push
        if (hasPush) {
          const dx = x - ptr.x, dy = y - ptr.y, d2 = dx * dx + dy * dy;
          if (d2 < R2) {
            const f = 1 - Math.sqrt(d2) / R, f2 = f * f * SC.pointerK;
            vx += ptr.dx * f2; vy += ptr.dy * f2;
            const v = Math.hypot(vx, vy);
            if (v > SC.pointerMaxImpulse) { vx *= SC.pointerMaxImpulse / v; vy *= SC.pointerMaxImpulse / v; }
          }
        }
        // linear + quadratic drag
        const sp = Math.hypot(vx, vy), q = Math.exp(-SC.drag2 * sp * dtS);
        vx *= d1 * q; vy *= d1 * q;
        x += (vx + cu) * dtS; y += (vy + cw) * dtS;
        S.age[i] = age + dtS; S.rot[i] += S.rotV[i] * dtS;
        // recycle / wrap
        const m = S.size[i] * 0.6;
        if (y < -m) { S.x[i] = x; S.y[i] = y; S.vx[i] = vx; S.vy[i] = vy; spawn(i, 'recycle'); continue; }
        if (x < -m) x += W + 2 * m; else if (x > W + m) x -= W + 2 * m;
        if (y > H + m * 2) y -= H + 3 * m;
        S.x[i] = x; S.y[i] = y; S.vx[i] = vx; S.vy[i] = vy;
      }
      ptr.dx = 0; ptr.dy = 0;
    }

    function drawSmoke(tt) {
      const S = sm; if (!S) return;
      const dens = smokeDensity(tt), inA = smooth((tt - T.smoke) / SC.inMs), n = S.count;
      const sl = SC.layerScale, g = sctxLayer;
      g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, layer.width, layer.height);
      g.setTransform(sl, 0, 0, sl, 0, 0);
      const fillA = SC.baseFill * dens * dens * inA;
      if (fillA > 0.003) { g.globalAlpha = 1; g.fillStyle = 'rgba(20,18,26,' + fillA.toFixed(3) + ')'; g.fillRect(0, 0, W, H); }
      // alpha per particle so that (overlap x alpha) ~ optical depth tau0, independent of count
      const meanSize = (SC.sizeMin + SC.sizeMax) / 2 * clamp(Math.sqrt(W * H) / SC.sizeRef, SC.sizeScaleMin, SC.sizeScaleMax);
      const nEff = n * Math.PI * (meanSize / 2) * (meanSize / 2) * 0.4 / (W * H);
      const a0 = clamp(SC.tau0 / Math.max(1, nEff), 0.02, SC.maxParticleAlpha);
      const base = a0 * dens * inA;
      g.globalCompositeOperation = 'source-over';
      if (base > 0.0015) {
        let rotated = false;
        for (let i = 0; i < n; i++) {
          if (S.glow[i]) continue;
          const a = base * Math.exp(-S.age[i] * S.invTau[i]);
          if (a < 0.003) continue;
          g.globalAlpha = a > SC.maxParticleAlpha ? SC.maxParticleAlpha : a;
          const shp = S.shape[i], sp = sprites[shp][S.tone[i]], s = S.size[i];
          if (shp === 2) {   // fog band: wide, flat, never rotated
            if (rotated) { g.setTransform(sl, 0, 0, sl, 0, 0); rotated = false; }
            g.drawImage(sp, S.x[i] - s * 0.9, S.y[i] - s * 0.25, s * 1.8, s * 0.5);
          } else if (spritesRot) {
            const c = Math.cos(S.rot[i]) * sl, sn = Math.sin(S.rot[i]) * sl;
            g.setTransform(c, sn, -sn, c, S.x[i] * sl, S.y[i] * sl); rotated = true;
            g.drawImage(sp, -s / 2, -s / 2, s, s);
          } else {
            g.drawImage(sp, S.x[i] - s / 2, S.y[i] - s / 2, s, s);
          }
        }
        if (spritesRot) g.setTransform(sl, 0, 0, sl, 0, 0);
        const lit = 0.32 * dens * dens * inA;   // violet/magenta light from the burst centre, one gradient per frame
        if (lit > 0.01) {
          const lr = Math.max(W, H) * 0.7, lg = g.createRadialGradient(bx, by, 0, bx, by, lr);
          lg.addColorStop(0, 'rgba(255,77,150,' + lit.toFixed(3) + ')'); lg.addColorStop(0.5, 'rgba(122,77,255,' + (lit * 0.5).toFixed(3) + ')'); lg.addColorStop(1, 'rgba(122,77,255,0)');
          g.globalCompositeOperation = 'lighter'; g.globalAlpha = 1; g.fillStyle = lg; g.fillRect(0, 0, W, H);
          g.globalCompositeOperation = 'source-over';
        }
        g.globalCompositeOperation = 'lighter';
        const ga = SC.glowAlpha * dens * dens * inA;
        if (ga > 0.004) {
          for (let i = 0; i < n; i++) {
            if (!S.glow[i]) continue;
            const a = ga * Math.exp(-S.age[i] * S.invTau[i]) * 0.5;
            if (a < 0.004) continue;
            g.globalAlpha = a > 1 ? 1 : a;
            const s = S.size[i] * 1.2;
            g.drawImage(glowSprite, S.x[i] - s / 2, S.y[i] - s / 2, s, s);
          }
        }
        g.globalCompositeOperation = 'source-over'; g.globalAlpha = 1;
      }
      ctx.imageSmoothingEnabled = true;
      ctx.drawImage(layer, 0, 0, W, H);
    }

    // ---------------------------------------------------------------- frame loop
    let lastDt = 0;
    function render(tt) {
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.globalAlpha = 1; ctx.globalCompositeOperation = 'source-over';
      ctx.clearRect(0, 0, W, H);
      if (tt < T.shatter) {
        const sh = shakeAt(tt);
        ctx.save(); ctx.translate(sh.x, sh.y);
        drawHeartbeat(tt); drawSilhouette(tt); drawCracks(tt);
        ctx.restore();
      } else {
        drawSmoke(tt); drawShards(tt); drawBurst(tt);
      }
      const fa = flashAlpha(tt);
      if (fa > 0) { ctx.globalAlpha = fa; ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, W, H); ctx.globalAlpha = 1; }
    }

    const rampCfg = Object.assign({}, SC, { max: SC.count });   // ramp up to the target, never beyond
    // frame cost: the frame interval when frames are dropped (> slowMs), otherwise our own CPU time in the frame
    // (a vsync-locked 16.7 ms interval says nothing about headroom)
    function adapt(rawMs, workMs) {
      if (rawMs > 250 || rawMs <= 0) return;           // tab was away, not a frame time
      const eff = rawMs > SC.slowMs ? rawMs : workMs;
      ring.push(eff); ringSum += eff;
      if (ring.length > SC.evalFrames) ringSum -= ring.shift();
      state.avgFrameMs = ringSum / ring.length;
      // panic: three frames in a row far over budget -> halve at once (the look is count-independent, see a0 in drawSmoke)
      const nr = ring.length, m3 = nr >= 3 ? (ring[nr - 1] + ring[nr - 2] + ring[nr - 3]) / 3 : 0;
      if (sm && m3 > SC.panicMs && sm.count > SC.min) {
        sm.count = Math.max(SC.min, Math.floor(sm.count * 0.5)); state.particles = sm.count;
        ring.length = 0; ringSum = 0; sinceEval = 0; return;
      }
      if (!sm || ring.length < SC.evalFrames || ++sinceEval < SC.evalFrames) return;
      sinceEval = 0;
      const next = adaptiveCount(sm.count, state.avgFrameMs, rampCfg);
      if (next !== sm.count) {
        for (let i = sm.count; i < next; i++) spawn(i, 'fill');
        sm.count = next; state.particles = next;
        ring.length = 0; ringSum = 0; sinceEval = 0;   // measure again at the new load
      }
    }

    // per-phase frame statistics for measuring in a real browser: work = our own CPU time per frame, interval = time between frames
    function recordStat(ph, raw, work) {
      if (!ph || raw <= 0 || raw > 250) return;
      const a = state.stats[ph] || (state.stats[ph] = { frames: 0, avgWorkMs: 0, avgIntervalMs: 0, maxWorkMs: 0, maxIntervalMs: 0, particles: 0 });
      a.frames++; a.avgWorkMs += (work - a.avgWorkMs) / a.frames; a.avgIntervalMs += (raw - a.avgIntervalMs) / a.frames;
      if (work > a.maxWorkMs) a.maxWorkMs = work;
      if (raw > a.maxIntervalMs) a.maxIntervalMs = raw;
      if (state.particles > a.particles) a.particles = state.particles;
    }

    function frame() {
      rafId = null;
      if (finished) return;
      if (doc.hidden) { paused = true; return; }
      const tNow = now(), raw = tNow - last; last = tNow;
      const dt = clamp(raw, 0, C.dtClampMs);
      lastDt = dt; state.frames++;
      wallMs += Math.min(raw, 250);
      if (wallMs > C.maxWallMs && mode === 'full') doSkip();

      if (mode === 'skipping') {
        skipT += dt;
        const k = clamp(1 - skipT / C.skipFadeMs, 0, 1);
        if (canvas) canvas.style.opacity = String(k);
        backdrop.style.opacity = String(k); state.backdrop = k;
        if (skipT >= C.skipFadeMs) { finish(); return; }
        schedule(); return;
      }
      const prev = state.frames === 1 ? -1 : t;
      t += dt;
      state.t = t;
      const evs = tl.eventsBetween(prev, t);
      for (let i = 0; i < evs.length; i++) {
        if (evs[i].name === 'done') { evIdx = tl.events.length; finish(); return; }
        emit(evs[i].name, mode === 'full'); evIdx++;
      }
      if (mode === 'reduced') {
        const k = clamp(1 - t / tl.duration, 0, 1);
        backdrop.style.opacity = String(k); state.backdrop = k;
      } else {
        const b = backdropAlpha(t);
        if (b !== state.backdrop) { backdrop.style.opacity = String(b); state.backdrop = b; }
        if (sm && t >= T.smoke) stepSmoke(dt / 1000, t);
        render(t);
        recordStat(state.phase, raw, now() - tNow);
        if (sm && t >= T.smoke) adapt(raw, now() - tNow);
      }
      schedule();
    }

    schedule();
    return run;
  }

  const api = { play: play, skip: skip, state: state };
  if (root && typeof root === 'object') root.MGIntro = api;
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = {
      CONFIG: CONFIG, createTimeline: createTimeline, curl: curl, adaptiveCount: adaptiveCount, smokeDensity: smokeDensity,
      backdropAlpha: backdropAlpha, makeShards: makeShards, makeCracks: makeCracks, mulberry32: mulberry32, applyFeather: applyFeather,
      play: play, skip: skip, state: state
    };
  }
})(typeof window !== 'undefined' ? window : null);
