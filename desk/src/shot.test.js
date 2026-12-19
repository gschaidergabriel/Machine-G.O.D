'use strict';
var assert = require('assert'), S = require('./shot.js');
var eq = function (a, b) { assert.deepStrictEqual(a, b); };
eq(S.isTrigger({ ctrlKey: true, key: 'z' }), true);
eq(S.isTrigger({ ctrlKey: true, key: 'Z' }), true);              // caps lock
eq(S.isTrigger({ ctrlKey: true, shiftKey: true, key: 'Z' }), false); // redo stays redo
eq(S.isTrigger({ ctrlKey: true, altKey: true, key: 'z' }), false);
eq(S.isTrigger({ key: 'z' }), false);
eq(S.isTrigger({ ctrlKey: true, key: 'y', code: 'KeyZ' }), false);  // German layout: the Z key reports key 'z', code KeyY
// image 1920x1080 shown at scale .5 with offset (10, 20)
eq(S.box(110, 120, 210, 170, 10, 20, 0.5, 1920, 1080), { x: 200, y: 200, w: 200, h: 100 });
eq(S.box(210, 170, 110, 120, 10, 20, 0.5, 1920, 1080), { x: 200, y: 200, w: 200, h: 100 }); // dragged up-left
eq(S.box(0, 0, 5000, 5000, 10, 20, 0.5, 1920, 1080), { x: 0, y: 0, w: 1920, h: 1080 });     // clamped
eq(S.box(100, 100, 102, 102, 0, 0, 1, 1920, 1080), null);                                   // too small = no box
console.log('SHOT_TESTS_OK');
