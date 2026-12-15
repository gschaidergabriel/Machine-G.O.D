/* node desk/src/intro2.test.js — pure logic of intro v2 (no GL, no DOM) */
'use strict';
var m = require('./intro2.js'), assert = require('assert'), T = m.T;
var W = 1600, H = 900, R = { hdr: { x: 10, y: 10, w: 1580, h: 128 }, rail: { x: 0, y: 158, w: 72, h: 732 }, pill: { x: 360, y: 770, w: 880, h: 112 }, ct: { x: 82, y: 148, w: 1508, h: 742 }, emblem: { x: 34, y: 26, w: 96, h: 96 } };
function run(sim, to, each) { var t = 0, F; while (t < to - 1e-9) { var dt = Math.min(1 / 60, to - t); sim.step(dt); t += dt; F = sim.frame(); if (each) each(F); } return F || sim.frame(); }
function near(a, b, eps, msg) { assert.ok(Math.abs(a - b) <= eps, msg + ': ' + a + ' vs ' + b); }

// skull data: 34 rows of 39, both eyes present
assert.strictEqual(m.SK.length, 34); m.SK.forEach(function (r) { assert.strictEqual(r.length, 39); });
assert.ok(m.SK.join('').split('R').length - 1 >= 10, 'red eye cells');
assert.ok(T.done <= 10 && T.done >= 5, 'intro length 5-10 s');

// whole run: bounded points, finite numbers, phases in order, ends uncovered
var sim = m.createSim(W, H, R, 7), maxN = 0, phases = [], bad = 0, revealAt = -1;
var F = run(sim, T.done + 0.05, function (f) {
  if (f.n > maxN) maxN = f.n; if (phases[phases.length - 1] !== f.phase) phases.push(f.phase);
  for (var i = 0; i < f.n * 8; i += 97) if (!isFinite(f.buf[i])) bad++;
  if (revealAt < 0 && f.reveal) revealAt = f.t;
});
assert.strictEqual(bad, 0, 'no NaN in the point buffer');
assert.ok(maxN > 1200 && maxN < m.MAXP, 'point count ' + maxN);
assert.deepStrictEqual(phases, ['print', 'struggle', 'free', 'feed', 'punch', 'pull', 'retreat']);
assert.ok(F.done, 'done flag'); assert.strictEqual(F.u.smoke, 1, 'cover fully gone as smoke');
near(revealAt, sim.sched.tlFirst, 0.03, 'reveal at first landing');

// every card lands exactly on its panel and the three hard cut-outs are open at the end
['rail', 'hdr', 'pill', 'ct'].forEach(function (k, i) {
  var c = sim.cardAt(i, sim.sched.cardTl[i] + 0.21), r = R[k];
  near(c.cx, r.x + r.w / 2, 0.5, k + ' cx'); near(c.cy, r.y + r.h / 2, 0.5, k + ' cy'); near(c.w, r.w, 0.5, k + ' w'); near(c.h, r.h, 0.5, k + ' h');
  near(c.rot, 0, 1e-6, k + ' rot'); assert.strictEqual(c.cut, 1); assert.strictEqual(c.a, 0);
  var s0 = sim.cardAt(i, sim.sched.cardTe[i] + 0.001); assert.ok(s0.w < r.w * 0.08, k + ' starts tiny in the hole');
});
// tentacles really reach their prey, the hole opens only after the punch and is closed at the end
sim.sched.mealG.forEach(function (g0, j) {
  var tip = sim.tipOf([1, 6, 2, 5, 3][j], g0 + 0.25), home = sim.compHome(j, g0 + 0.25);
  near(tip[0], home[0], 2, 'meal ' + j + ' x'); near(tip[1], home[1], 2, 'meal ' + j + ' y');
});
assert.strictEqual(sim.holeR(T.hit - 0.01), 0); assert.ok(sim.holeR(T.pull) > 100); near(sim.holeR(T.retreat), 0, 0.01, 'hole closed');
// the skull ends on the emblem, at emblem size
var e = sim.skullAt(8.7); near(e.x, R.emblem.x + 48, 0.5, 'skull x'); near(e.y, R.emblem.y + 48, 0.5, 'skull y'); near(e.p * 34, 96, 0.5, 'skull size');
// deterministic, and a small window without rail still works
var a = run(m.createSim(W, H, R, 7), 4.0), b = run(m.createSim(W, H, R, 7), 4.0); assert.strictEqual(a.n, b.n);
for (var i = 0; i < a.n * 8; i += 13) assert.strictEqual(a.buf[i], b.buf[i]);
var s2 = m.createSim(700, 900, { hdr: { x: 0, y: 0, w: 700, h: 96 }, pill: { x: 16, y: 780, w: 668, h: 100 }, ct: { x: 0, y: 96, w: 700, h: 804 } }, 3), f2 = run(s2, T.done + 0.05);
assert.ok(f2.done); assert.strictEqual(s2.cardAt(0, 8).a, 0);
// shaders are present and GLSL ES 3.00
[m.VS_QUAD, m.FS_BACK, m.VS_PT, m.FS_PT].forEach(function (s) { assert.ok(/^#version 300 es/.test(s)); });
// INTRO2_COVER: first paint must be covered until an engine takes over
(function(){var fs=require('fs');var h=fs.readFileSync(__dirname+'/shell.html','utf8'),j=fs.readFileSync(__dirname+'/intro2.js','utf8');
assert(/body\.intro-pre:not\(\.intro-gl\):not\(\.intro-leg\)::before\{[^}]*position:fixed;inset:0/.test(h),'cover rule missing');
assert(/classList\.add\('intro-leg'\)/.test(j),'legacy path must lift the cover');})();
console.log('INTRO2_TESTS_OK');
