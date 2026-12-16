const assert = require("assert");
const intro = require("./intro.js");
const { CONFIG, createTimeline, curl, adaptiveCount, smokeDensity, backdropAlpha, makeShards, makeCracks, mulberry32 } = intro;

const ORDER = ["black", "heartbeat", "silhouette", "crack", "shatter", "burst", "smoke", "throw", "done"];

// ---------------------------------------------------------------- fake DOM/env (no real browser needed)
function stubCtx(counters) {
  const grad = { addColorStop() {} };
  return new Proxy({}, {
    get(t, k) {
      if (k in t) return t[k];
      return function () {
        if (counters) counters[k] = (counters[k] || 0) + 1;
        if (/^create/.test(String(k))) return grad;
        return undefined;
      };
    },
    set(t, k, v) { t[k] = v; return true; }
  });
}

function makeEnv(o) {
  o = Object.assign({ w: 1280, h: 720, dpr: 3, reduced: false, hash: "", ls: {}, work: 0, images: false }, o || {});
  const counters = {};
  let nowMs = 1000, seq = 0, calls = 0;   // calls: the 2nd+ now() inside one frame returns + o.work (simulated CPU time per frame)
  const rafQ = new Map();
  const bodyClasses = new Set();
  const bodyChildren = [];
  const docL = {}, winL = {};
  const addL = (store) => (type, fn) => { (store[type] = store[type] || []).push(fn); };
  const rmL = (store) => (type, fn) => { store[type] = (store[type] || []).filter(f => f !== fn); };
  const mkEl = (tag) => {
    const el = { tag, style: {}, id: "", width: 0, height: 0, parentNode: null, _l: {} };
    el.addEventListener = addL(el._l); el.removeEventListener = rmL(el._l);
    el.getContext = () => stubCtx(counters);
    return el;
  };
  const body = {
    classList: { add: c => bodyClasses.add(c), remove: c => bodyClasses.delete(c), contains: c => bodyClasses.has(c) },
    appendChild(el) { el.parentNode = body; bodyChildren.push(el); },
    removeChild(el) { const i = bodyChildren.indexOf(el); if (i >= 0) bodyChildren.splice(i, 1); el.parentNode = null; }
  };
  const document = {
    body, hidden: false, documentElement: { style: { setProperty() {} } },
    createElement: mkEl, addEventListener: addL(docL), removeEventListener: rmL(docL)
  };
  const window = { innerWidth: o.w, innerHeight: o.h, devicePixelRatio: o.dpr, addEventListener: addL(winL), removeEventListener: rmL(winL) };
  class FakeImage { set src(v) { this._src = v; } }
  // decodable asset: PNG sizes from the real files, decode() is a synchronous thenable (the fake clock never yields to microtasks)
  const SIZES = { "monster-silhouette": [768, 768], "monster-burst": [1152, 768], "screen-crack": [1152, 768], "smoke-puff": [384, 384] };
  class DecImage extends FakeImage {
    set src(v) { const k = Object.keys(SIZES).find(n => v.includes(n)); [this.naturalWidth, this.naturalHeight] = SIZES[k] || [0, 0]; this._src = v; }
    decode() { const ok = this.naturalWidth > 0; return { then: (res, rej) => (ok ? res() : rej(new Error("x"))) }; }
  }
  const env = {
    window, document, performance: { now: () => nowMs + (calls++ ? o.work : 0) },
    requestAnimationFrame(cb) { const id = ++seq; rafQ.set(id, cb); return id; },
    cancelAnimationFrame(id) { rafQ.delete(id); },
    localStorage: { getItem: k => (k in o.ls ? o.ls[k] : null) },
    location: { hash: o.hash },
    Image: o.images ? DecImage : FakeImage,
    matchMedia: q => ({ matches: o.reduced && /reduced-motion/.test(q) }),
    flags: {}
  };
  const api = {
    env, counters, bodyClasses, bodyChildren,
    ids: () => bodyChildren.map(e => e.id),
    pending: () => rafQ.size,
    step(dt) { nowMs += dt; calls = 0; const cbs = Array.from(rafQ.values()); rafQ.clear(); cbs.forEach(cb => cb(nowMs)); },
    // advance the wall clock without running frames (e.g. hidden tab)
    skipClock(ms) { nowMs += ms; },
    run(ms, dt, each) {
      const end = nowMs + ms;
      while (nowMs < end && rafQ.size) { api.step(dt || 32); if (each) each(); }
    },
    fire(target, type, ev) { ((target === "doc" ? docL : winL)[type] || []).slice().forEach(f => f(ev || {})); },
    click(id) { const el = bodyChildren.find(e => e.id === id); ((el && el._l.click) || []).slice().forEach(f => f({})); }
  };
  return api;
}

function recorder(fx) {
  const rec = { phases: [], times: [], cls: [], done: 0 };
  rec.opts = {
    assetBase: "/ui-assets/",
    onPhase(name) {
      rec.phases.push(name); rec.times.push(fx.env.performance.now());
      rec.cls.push({ pre: fx.bodyClasses.has("intro-pre"), thr: fx.bodyClasses.has("intro-throw"), done: fx.bodyClasses.has("intro-done") });
    },
    onDone() { rec.done++; }
  };
  return rec;
}

function runTests() {
  // ---------------------------------------------------------------- timeline
  const tl = createTimeline(CONFIG);
  assert.deepStrictEqual(tl.events.map(e => e.name), ORDER, "timeline: canonical phase order");
  const T = CONFIG.times;
  assert.strictEqual(T.heartbeat, 0); assert.strictEqual(T.silhouette, 1200); assert.strictEqual(T.crack, 2600);
  assert.strictEqual(T.shatter, 3000); assert.strictEqual(T.burst, 3000); assert.strictEqual(T.throw, 3200); assert.strictEqual(T.done, 8000);
  assert.strictEqual(tl.phaseAt(0), "heartbeat");
  assert.strictEqual(tl.phaseAt(1199), "heartbeat");
  assert.strictEqual(tl.phaseAt(1200), "silhouette");
  assert.strictEqual(tl.phaseAt(2599), "silhouette");
  assert.strictEqual(tl.phaseAt(2600), "crack");
  assert.strictEqual(tl.phaseAt(3199), "smoke");
  assert.strictEqual(tl.phaseAt(3200), "throw");
  assert.strictEqual(tl.phaseAt(7999), "throw");
  assert.strictEqual(tl.phaseAt(8000), "done");
  assert.strictEqual(tl.progress(0), 0); assert.strictEqual(tl.progress(4000), 0.5); assert.strictEqual(tl.progress(99999), 1);
  assert.deepStrictEqual(tl.eventsBetween(-1, 0).map(e => e.name), ["black", "heartbeat"], "events at t=0 fire on the first frame");
  const seen = [];
  for (let a = -1, t = 0; t <= 9000; a = t, t += 7) tl.eventsBetween(a, t).forEach(e => seen.push(e.name));
  assert.deepStrictEqual(seen, ORDER, "sweeping time emits every phase exactly once, in order");
  const rt = createTimeline({ times: CONFIG.reducedTimes, order: CONFIG.order });
  assert.strictEqual(rt.duration, 400, "reduced timeline lasts 400 ms");

  // ---------------------------------------------------------------- curl noise
  const c1 = curl(1.23, 4.56, 0.7), c2 = curl(1.23, 4.56, 0.7);
  assert.deepStrictEqual(c1, c2, "curl is deterministic");
  assert.ok(c1.every(Number.isFinite), "curl finite");
  let maxMag = 0, maxDiv = 0, nonZero = 0;
  for (let i = 0; i < 400; i++) {
    const x = (i * 0.37) % 17 - 8, y = (i * 0.91) % 13 - 6, t = i * 0.05, h = 0.05;   // h equals the internal finite-difference step -> mixed differences cancel exactly
    const c = curl(x, y, t); maxMag = Math.max(maxMag, Math.hypot(c[0], c[1])); if (Math.hypot(c[0], c[1]) > 1e-6) nonZero++;
    const div = (curl(x + h, y, t)[0] - curl(x - h, y, t)[0]) / (2 * h) + (curl(x, y + h, t)[1] - curl(x, y - h, t)[1]) / (2 * h);
    maxDiv = Math.max(maxDiv, Math.abs(div));
  }
  assert.ok(nonZero > 380, "curl field is not degenerate");
  assert.ok(maxMag < 20, "curl magnitude bounded: " + maxMag);
  assert.ok(maxDiv < 1e-6, "curl is divergence free (numerically): " + maxDiv);
  assert.notDeepStrictEqual(curl(1, 1, 0), curl(1, 1, 1.5), "curl changes with time");

  // ---------------------------------------------------------------- smoke density
  assert.strictEqual(smokeDensity(3000), 1, "density 1 at burst start");
  assert.ok(smokeDensity(7999) < 0.002, "density ~0 just before the end: " + smokeDensity(7999));
  assert.strictEqual(smokeDensity(8000), 0);
  assert.strictEqual(smokeDensity(12000), 0);
  let prev = 1;
  for (let t = 3000; t <= 8200; t += 25) {
    const d = smokeDensity(t);
    assert.ok(d >= 0 && d <= 1, "density within [0,1] at " + t);
    assert.ok(d <= prev + 1e-12, "density monotone non-increasing at " + t);
    prev = d;
  }
  assert.ok(smokeDensity(4000) > smokeDensity(6000), "density decays");
  assert.strictEqual(backdropAlpha(0), 1); assert.strictEqual(backdropAlpha(3100), 1); assert.strictEqual(backdropAlpha(3500), 0);
  prev = 1;
  for (let t = 0; t <= 4000; t += 20) { const b = backdropAlpha(t); assert.ok(b <= prev && b >= 0 && b <= 1, "backdrop monotone"); prev = b; }

  // ---------------------------------------------------------------- adaptive particle count
  const S = CONFIG.smoke;
  assert.ok(S.count >= 2000, "initial count is at least 2000");
  assert.strictEqual(adaptiveCount(2400, 25), 1800, "slow frames: -25%");
  assert.strictEqual(adaptiveCount(2400, 16.7), 2400, "normal frames: unchanged");
  assert.ok(adaptiveCount(2400, 8) > 2400 && adaptiveCount(2400, 8) <= S.max, "fast frames: may add");
  assert.strictEqual(adaptiveCount(S.max, 5), S.max, "never above max");
  let n = 2400;
  for (let i = 0; i < 40; i++) { n = adaptiveCount(n, 50); assert.ok(n >= S.min && n <= S.max); }
  assert.strictEqual(n, S.min, "repeated slow frames settle on the minimum");
  assert.strictEqual(adaptiveCount(S.min, 99), S.min);
  for (let i = 0; i < 80; i++) n = adaptiveCount(n, 4);
  assert.strictEqual(n, S.max, "repeated fast frames settle on the maximum");

  // ---------------------------------------------------------------- shards and cracks
  [[1920, 1080], [1280, 720], [800, 600], [3440, 1440], [5120, 1440], [1080, 1920], [400, 800]].forEach(wh => {
    const sh = makeShards(wh[0], wh[1], mulberry32(5), CONFIG.shatter.target, CONFIG.shatter);
    assert.ok(sh.length >= 60 && sh.length <= 90, "shard count in 60..90 for " + wh + ": " + sh.length);
    assert.ok(sh.every(s => s.pts.length === 3 && Number.isFinite(s.cx) && Number.isFinite(s.cy)), "shards are triangles");
  });
  assert.deepStrictEqual(makeShards(800, 600, mulberry32(9)).map(s => s.cx), makeShards(800, 600, mulberry32(9)).map(s => s.cx), "shards deterministic per seed");
  const cr = makeCracks(1280, 720, 640, 320, mulberry32(1), CONFIG.crack);
  assert.ok(cr.length >= CONFIG.crack.rays && cr.every(l => l.pts.length >= 2 && l.delay >= 0 && l.delay < 1), "cracks generated");

  // ---------------------------------------------------------------- full play, fake clock
  {
    const fx = makeEnv({ work: 2 }), rec = recorder(fx);
    intro.play(rec.opts, fx.env);
    assert.ok(fx.bodyClasses.has("intro-pre"), "intro-pre set immediately");
    assert.deepStrictEqual(fx.ids().sort(), ["mg-intro", "mg-intro-bg"], "creates canvas + backdrop");
    const cv = fx.bodyChildren.find(e => e.id === "mg-intro");
    assert.strictEqual(cv.style.position, "fixed"); assert.strictEqual(cv.style.zIndex, "9999"); assert.strictEqual(cv.style.pointerEvents, "auto");
    assert.strictEqual(cv.width, 1280 * 2, "DPR capped at 2 (device DPR 3)"); assert.strictEqual(cv.height, 720 * 2);
    let minP = 1e9, maxP = 0, maxCount = 0, sawShards = 0, firstP = 0;
    fx.run(12000, 16, () => {
      const st = intro.state;
      if (st.particles && !firstP) firstP = st.particles;
      if (st.particles) { minP = Math.min(minP, st.particles); maxP = Math.max(maxP, st.particles); }
      sawShards = Math.max(sawShards, st.shards);
      maxCount = Math.max(maxCount, fx.bodyChildren.length);
    });
    assert.deepStrictEqual(rec.phases, ORDER, "full run emits every phase once, in order");
    assert.strictEqual(rec.done, 1, "onDone once");
    assert.ok(rec.cls[0].pre && !rec.cls[0].thr && !rec.cls[0].done, "at black: pre only");
    const ti = ORDER.indexOf("throw");
    assert.ok(rec.cls[ti].thr && rec.cls[ti].pre, "intro-throw is set when 'throw' fires");
    assert.ok(!rec.cls[ti - 1].thr, "not before throw");
    assert.ok(rec.cls[8].done && !rec.cls[8].pre, "done: intro-done set, intro-pre removed");
    const rel = i => rec.times[i] - 1000;
    assert.ok(rel(2) >= 1200 && rel(2) < 1264, "silhouette ~1200 (" + rel(2) + ")");
    assert.ok(rel(3) >= 2600 && rel(3) < 2664, "crack ~2600 (" + rel(3) + ")");
    assert.ok(rel(4) >= 3000 && rel(4) < 3064 && rel(5) === rel(4) && rel(6) === rel(4), "shatter/burst/smoke together at ~3000");
    assert.ok(rel(7) >= 3200 && rel(7) < 3264, "throw ~3200 (" + rel(7) + ")");
    assert.ok(rel(8) >= 8000 && rel(8) < 8064, "done ~8000 (" + rel(8) + ")");
    assert.ok(sawShards >= 60 && sawShards <= 90, "shards created: " + sawShards);
    assert.strictEqual(firstP, CONFIG.smoke.start, "smoke starts low (" + firstP + ")");
    assert.ok(maxP >= 2000 && maxP <= CONFIG.smoke.count, "fast frames ramp up to the >= 2000 target: " + maxP);
    assert.strictEqual(fx.bodyChildren.length, 0, "canvas and backdrop removed from the DOM");
    assert.strictEqual(fx.pending(), 0, "no rAF left after done (zero idle cost)");
    assert.ok(fx.bodyClasses.has("intro-done") && !fx.bodyClasses.has("intro-pre"));
    assert.ok(fx.counters.drawImage > 1000, "sprites were drawn");
    assert.strictEqual(intro.state.status, "done");
    // once per page load
    const rec2 = recorder(fx);
    intro.play(rec2.opts, fx.env);
    assert.strictEqual(rec2.done, 1, "second play() completes immediately");
    assert.strictEqual(fx.bodyChildren.length, 0, "second play() creates nothing");
  }

  // ---------------------------------------------------------------- skip by Escape / Space / click
  [["Escape", () => null], ["Space", () => null], ["click", () => null]].forEach(pair => {
    const fx = makeEnv(), rec = recorder(fx);
    intro.play(rec.opts, fx.env);
    fx.run(1500, 32);
    assert.deepStrictEqual(rec.phases, ["black", "heartbeat", "silhouette"], "before skip only early phases");
    const skipAt = fx.env.performance.now();
    if (pair[0] === "click") fx.click("mg-intro");
    else fx.fire("doc", "keydown", pair[0] === "Space" ? { key: " ", code: "Space", preventDefault() {}, stopPropagation() {} } : { key: "Escape", preventDefault() {}, stopPropagation() {} });
    assert.deepStrictEqual(rec.phases.slice(0, 8), ORDER.slice(0, 8), pair[0] + ": all remaining phases emitted at once, incl. throw");
    assert.ok(fx.bodyClasses.has("intro-throw"), pair[0] + ": intro-throw set on skip");
    assert.strictEqual(rec.done, 0, "not done before the 400 ms fade");
    assert.ok(fx.bodyClasses.has("intro-pre"));
    fx.run(1000, 16);
    const took = rec.times[8] - skipAt;
    assert.ok(took >= 400 && took < 440, pair[0] + ": fade lasts ~400 ms (" + took + ")");
    assert.deepStrictEqual(rec.phases, ORDER, pair[0] + ": full sequence");
    assert.strictEqual(rec.done, 1);
    assert.ok(fx.bodyClasses.has("intro-done") && !fx.bodyClasses.has("intro-pre"));
    assert.strictEqual(fx.bodyChildren.length, 0); assert.strictEqual(fx.pending(), 0);
    intro.skip();   // after done: harmless
  });
  {   // skip() API, called after smoke began
    const fx = makeEnv(), rec = recorder(fx);
    intro.play(rec.opts, fx.env);
    fx.run(5000, 32);
    intro.skip(); intro.skip();
    fx.run(1000, 16);
    assert.deepStrictEqual(rec.phases, ORDER); assert.strictEqual(rec.done, 1, "double skip completes once");
  }

  // ---------------------------------------------------------------- reduced motion
  {
    const fx = makeEnv({ reduced: true }), rec = recorder(fx);
    intro.play(rec.opts, fx.env);
    assert.deepStrictEqual(fx.ids(), ["mg-intro-bg"], "reduced motion: backdrop only, no canvas animation");
    fx.run(2000, 16);
    assert.deepStrictEqual(rec.phases, ORDER, "reduced motion: same phase sequence");
    assert.ok(rec.cls[ORDER.indexOf("throw")].thr);
    const took = rec.times[8] - rec.times[0];
    assert.ok(took >= 384 && took < 450, "reduced motion fade ~400 ms (" + took + ")");
    assert.ok(fx.bodyClasses.has("intro-done") && !fx.bodyClasses.has("intro-pre") && rec.done === 1);
    assert.strictEqual(fx.bodyChildren.length, 0); assert.strictEqual(fx.pending(), 0);
    assert.ok(!fx.counters.drawImage, "no canvas drawing at all");
  }

  // ---------------------------------------------------------------- opt-outs
  [{ hash: "#nointro" }, { ls: { "mgdesk.nointro": "1" } }].forEach(o => {
    const fx = makeEnv(o), rec = recorder(fx);
    intro.play(rec.opts, fx.env);
    assert.strictEqual(rec.done, 1, "no intro: onDone immediately");
    assert.ok(fx.bodyClasses.has("intro-done") && !fx.bodyClasses.has("intro-pre") && !fx.bodyClasses.has("intro-throw"));
    assert.strictEqual(fx.bodyChildren.length, 0); assert.strictEqual(fx.pending(), 0);
  });
  { const fx = makeEnv({ ls: { "mgdesk.nointro": "0" } }), rec = recorder(fx); intro.play(rec.opts, fx.env); assert.strictEqual(rec.done, 0, "localStorage 0 does not disable"); fx.run(12000, 64); assert.strictEqual(rec.done, 1); }

  {   // page loaded in a background tab (hidden from the very start): the intro must start once the tab becomes visible
    const fx = makeEnv(); fx.env.document.hidden = true;
    const rec = recorder(fx);
    intro.play(rec.opts, fx.env);
    assert.strictEqual(fx.pending(), 0, "nothing scheduled while hidden");
    fx.env.document.hidden = false; fx.fire("doc", "visibilitychange");
    assert.strictEqual(fx.pending(), 1, "rAF starts when the tab becomes visible");
    fx.run(12000, 32);
    assert.strictEqual(rec.done, 1, "intro completes after a hidden start");
  }

  // ---------------------------------------------------------------- time handling: dt clamp and hidden tab
  {
    const fx = makeEnv(), rec = recorder(fx);
    intro.play(rec.opts, fx.env);
    fx.step(16);
    const t0 = intro.state.t;
    fx.step(5000);   // one frame arrives after a 5 s stall
    assert.ok(intro.state.t - t0 <= 50.0001, "dt clamped to 50 ms: " + (intro.state.t - t0));
    fx.run(1000, 16);
    const tBefore = intro.state.t;
    fx.env.document.hidden = true; fx.fire("doc", "visibilitychange");
    assert.strictEqual(fx.pending(), 0, "rAF paused while hidden");
    fx.skipClock(20000);
    fx.env.document.hidden = false; fx.fire("doc", "visibilitychange");
    assert.strictEqual(fx.pending(), 1, "rAF resumes when visible");
    fx.step(16);
    assert.ok(intro.state.t - tBefore <= 20, "no time jump after a hidden period: " + (intro.state.t - tBefore));
    fx.run(12000, 32);
    assert.strictEqual(rec.done, 1);
  }

  // ---------------------------------------------------------------- adaptive count inside a run
  {
    const fx = makeEnv({ w: 800, h: 600, dpr: 1, work: 2 }), rec = recorder(fx);
    intro.play(rec.opts, fx.env);
    let minP = 1e9;
    fx.run(12000, 40, () => { if (intro.state.particles) minP = Math.min(minP, intro.state.particles); });
    assert.ok(minP < CONFIG.smoke.start && minP >= CONFIG.smoke.min, "slow frames (40 ms) reduce particles: " + minP);
    assert.strictEqual(rec.done, 1);
  }
  {
    const fx = makeEnv({ w: 800, h: 600, dpr: 1, work: 2 }), rec = recorder(fx);
    intro.play(rec.opts, fx.env);
    let maxP = 0;
    fx.run(12000, 8, () => { maxP = Math.max(maxP, intro.state.particles); });
    assert.ok(maxP > CONFIG.smoke.start && maxP <= CONFIG.smoke.count, "fast frames (8 ms) ramp particles up to the target: " + maxP);
    assert.strictEqual(rec.done, 1);
  }

  // ---------------------------------------------------------------- real PNG assets: decoded -> textured paths used
  {
    const fx = makeEnv({ w: 1600, h: 900, dpr: 1, work: 2, images: true }), rec = recorder(fx);
    intro.play(rec.opts, fx.env);
    fx.run(12000, 16);
    const u = intro.state.use;
    assert.ok(u.sil && u.crack && u.burst && u.puff.every(Boolean), "all assets latched as decoded: " + JSON.stringify(u));
    assert.deepStrictEqual(rec.phases, ORDER); assert.strictEqual(rec.done, 1);
    assert.ok(intro.state.texturedSmoke, "smoke sprites built from the PNGs");
    assert.ok(fx.counters.drawImage > 1000);
  }

  {   // an asset that is not decoded when its phase starts is replaced by the procedural fallback for this run
    const fx = makeEnv({ images: true }), rec = recorder(fx);
    fx.env.Image = class { set src(v) { this._src = v; } decode() { return { then() {} }; } };   // decode never resolves
    intro.play(rec.opts, fx.env);
    fx.run(12000, 32);
    const u = intro.state.use;
    assert.ok(!u.sil && !u.crack && !u.burst && !u.puff.some(Boolean), "undecoded assets -> fallback: " + JSON.stringify(u));
    assert.deepStrictEqual(rec.phases, ORDER); assert.strictEqual(rec.done, 1);
  }

  {   // feather: opaque in the middle, alpha 0 at the border (no visible rectangle)
    const ops = []; const stops = [];
    const g = { translate: (x, y) => ops.push(["t", x, y]), scale: (x, y) => ops.push(["s", x, y]), setTransform() {}, fillRect: (...a) => ops.push(["f", ...a]),
      createRadialGradient: () => ({ addColorStop: (o, c) => stops.push([o, c]) }), set globalCompositeOperation(v) { ops.push(["op", v]); } };
    intro.applyFeather(g, 1152, 768, 0.72);
    assert.deepStrictEqual(ops.filter(o => o[0] === "op")[0], ["op", "destination-in"]);
    assert.deepStrictEqual(ops.find(o => o[0] === "s"), ["s", 1, 768 / 1152], "ellipse follows the image aspect");
    assert.deepStrictEqual(stops.map(s => s[0]), [0, 0.72, 1]); assert.ok(/,1\)$/.test(stops[1][1]) && /,0\)$/.test(stops[2][1]), "inner opaque, border transparent");
  }

  {   // shatter is cheap per frame: shards are baked once, so no clip()/path building/gradients happen while they fly
    const fx = makeEnv({ w: 1600, h: 900, dpr: 1, work: 2, images: true }), rec = recorder(fx);
    intro.play(rec.opts, fx.env);
    fx.run(3150, 16);
    assert.ok(intro.state.shards >= 60 && intro.state.shards <= 90, "shard count " + intro.state.shards);
    const c0 = fx.counters.clip || 0, g0 = fx.counters.createRadialGradient || 0, l0 = fx.counters.createLinearGradient || 0, d0 = fx.counters.drawImage;
    fx.run(700, 16);
    assert.strictEqual(fx.counters.clip || 0, c0, "no clip() per frame");
    assert.strictEqual(fx.counters.createLinearGradient || 0, l0, "no per-frame linear gradients");
    assert.ok(fx.counters.drawImage - d0 >= 40 * 75, "shards drawn with drawImage: " + (fx.counters.drawImage - d0));
    fx.run(6000, 16);
    assert.ok(intro.state.stats.silhouette && intro.state.stats.throw, "per-phase stats exist: " + Object.keys(intro.state.stats));
    const st = intro.state.stats.throw; assert.ok(st.frames > 50 && st.avgIntervalMs > 0 && st.avgWorkMs >= 0);
  }

  {   // panic: frames far over budget halve the smoke at once instead of waiting for a full evaluation window
    const fx = makeEnv({ w: 800, h: 600, dpr: 1, work: 2 }), rec = recorder(fx);
    intro.play(rec.opts, fx.env);
    fx.run(3000, 16);
    const p0 = intro.state.particles || CONFIG.smoke.start; let frames = 0, p1 = p0;
    fx.run(1200, 100, () => { frames++; p1 = Math.min(p1, intro.state.particles || p1); });
    assert.ok(p1 <= p0 / 2 && frames <= 12, "100 ms frames halve the count within a few frames: " + p0 + " -> " + p1 + " in " + frames);
    fx.run(12000, 32); assert.strictEqual(rec.done, 1);
  }

  // ---------------------------------------------------------------- very slow machine: wall-clock safety net auto-skips
  {
    const fx = makeEnv({ w: 800, h: 600, dpr: 1 }), rec = recorder(fx);
    intro.play(rec.opts, fx.env);
    fx.run(60000, 200);   // 200 ms per frame: sim time crawls at 50 ms per frame
    assert.deepStrictEqual(rec.phases, ORDER, "slow machine still emits the full sequence");
    assert.strictEqual(rec.done, 1);
    assert.ok(rec.times[8] - rec.times[0] < 17500, "auto-skip ends the intro near maxWallMs: " + (rec.times[8] - rec.times[0]));
  }

  // ---------------------------------------------------------------- pointer events do not break the run
  {
    const fx = makeEnv(), rec = recorder(fx);
    intro.play(rec.opts, fx.env);
    fx.run(4000, 32, () => fx.fire("win", "pointermove", { clientX: 600 + Math.random() * 50, clientY: 300 + Math.random() * 50 }));
    fx.run(6000, 32);
    assert.strictEqual(rec.done, 1);
  }

  console.log("INTRO_TESTS_OK");
}

runTests();
