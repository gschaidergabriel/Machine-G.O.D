const P = require('./android_phone.js'); const assert = require('assert');
const a = P.tiltToAccel(0, 0); assert.deepStrictEqual(a, { x: 0, y: 9.81, z: 0 });
const b = P.tiltToAccel(90, 0); assert(Math.abs(b.z - 9.81) < 0.01 && Math.abs(b.y) < 0.01);
const c = P.tiltToAccel(30, 25); assert(Math.abs(Math.hypot(c.x, c.y, c.z) - 9.81) < 0.05);
assert.deepStrictEqual(P.mapPoint(-5, 9999, 100, 200, 720, 1600), [0, 1599]);
assert.deepStrictEqual(P.mapPoint(50, 100, 100, 200, 720, 1600), [360, 800]);
console.log('PHONE_TESTS_OK 5');
