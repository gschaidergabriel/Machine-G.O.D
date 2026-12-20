'use strict';
var assert = require('assert'), S = require('./sprache.js');
var eq = function (a, b) { assert.deepStrictEqual(a, b); };
eq(S.url({ hostname: 'localhost' }), 'http://localhost:8886');
eq(S.url(null), 'http://127.0.0.1:8886');
eq(S.stateOf({ online: false, mic: true, busy: true, playing: true }), 'off');
eq(S.stateOf({ online: true, playing: true, busy: true }), 'speaking');
eq(S.stateOf({ online: true, busy: true }), 'thinking');
eq(S.stateOf({ online: true, mic: true }), 'listening');
eq(S.stateOf({ online: true }), 'idle');
var freq = []; for (var i = 0; i < 128; i++) freq.push(i < 40 ? 255 : 0);
var b = S.bars(72, 1, 'speaking', freq);
eq(b.length, 72); assert(b[0] === 1 && b[71] === 0);                      // real spectrum drives the bars while speaking
['idle', 'listening', 'thinking', 'off'].forEach(function (s) { S.bars(72, 3.3, s, null).forEach(function (v) { assert(v >= 0 && v <= 1); }); });
assert(S.bars(8, 0, 'thinking', null)[0] > S.bars(8, 0, 'off', null)[0]);
console.log('SPRACHE_TESTS_OK');
