'use strict';
var assert = require('assert');
var S = require('./introsound.js');
var T = { print: 0, struggle: 0.9, free: 2.2, feed: 2.9, punch: 5.3, hit: 5.62, pull: 6.0, retreat: 7.95, done: 9.4 };
var sched = { slams: [1.2, 1.5, 1.8, 2.05], eatT: [3.1, 3.7, 4.3, 4.8, 5.1], cardTl: [6.6, 6.9, 7.2, 7.7] };
var c = S.cues(T, sched), i, kinds = {};
assert(c.length > 30, 'genug Cues: ' + c.length);
for (i = 0; i < c.length; i++) { assert(c[i][0] >= 0 && c[i][0] <= T.done, 'Zeit im Intro ' + c[i]); if (i) assert(c[i][0] >= c[i - 1][0], 'sortiert'); kinds[c[i][1]] = (kinds[c[i][1]] || 0) + 1; }
assert.strictEqual(kinds.crunch, 5, 'ein Biss je gefressenem Rechner');
assert.strictEqual(kinds.slam, 4); assert.strictEqual(kinds.land, 4); assert.strictEqual(kinds.punch, 1); assert.strictEqual(kinds.boom, 1);
// unendliche/fehlende Zeiten werden verworfen
assert(S.cues(T, { slams: [], eatT: [], cardTl: [1e9, NaN] }).every(function (x) { return isFinite(x[0]); }));
// start() ohne AudioContext -> null (kein Absturz)
assert.strictEqual(S.start(T, sched), null);
// start() mit Attrappe: plant alle Cues, stop() schliesst
var made = 0, closed = false;
function Node() { var n = { connect: function () {}, start: function () { made++; }, stop: function () {}, frequency: { setValueAtTime: function () {}, exponentialRampToValueAtTime: function () {} }, gain: { value: 0, setValueAtTime: function () {}, exponentialRampToValueAtTime: function () {}, linearRampToValueAtTime: function () {}, cancelScheduledValues: function () {} }, Q: {}, type: '' }; return n; }
global.window = undefined;
var root = { AudioContext: function () { this.state = 'running'; this.sampleRate = 8000; this.currentTime = 0; this.destination = {}; this.createGain = Node; this.createDynamicsCompressor = Node; this.createBufferSource = Node; this.createBiquadFilter = Node; this.createOscillator = Node; this.createBuffer = function (a, n) { return { getChannelData: function () { return new Float32Array(n); } }; }; this.close = function () { closed = true; }; },
  localStorage: { getItem: function () { return null; } }, addEventListener: function () {}, removeEventListener: function () {} };
var src = require('fs').readFileSync(__dirname + '/introsound.js', 'utf8');
var M = {}; new Function('module', 'root0', src.replace("})(typeof window !== 'undefined' ? window : globalThis);", "})(root0);"))(M, root);
var h = root.MGIntroSound.start(T, sched);
assert(h && h.armed(), 'laeuft sofort bei erlaubtem Kontext'); assert(made > 40, 'Stimmen geplant: ' + made);
root.localStorage.getItem = function () { return '1'; }; assert.strictEqual(root.MGIntroSound.start(T, sched), null, 'Stumm-Schalter');
console.log('INTROSOUND_TESTS_OK ' + c.length + ' Cues, ' + made + ' Knoten');
