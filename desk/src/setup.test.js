'use strict';
var assert = require('assert'), fs = require('fs'), path = require('path');
var S = require(path.join(__dirname, 'setup.js'));
var ids = function (l) { return l.map(function (x) { return x.id + (x.done ? '+' : x.active ? '*' : '-'); }).join(' '); };
assert.strictEqual(ids(S.steps('tg', {})), 'tg1* tg2- tg3- tg4-');
assert.strictEqual(ids(S.steps('tg', { token: true })), 'tg1+ tg2+ tg3* tg4-');
assert.strictEqual(ids(S.steps('tg', { token: true, paired: true, unit: 'active' })), 'tg1+ tg2+ tg3+ tg4+');
assert.strictEqual(ids(S.steps('tg', { token: true, paired: true, unit: 'active', off: true })), 'tg1+ tg2+ tg3+ tg4*');
assert.strictEqual(ids(S.steps('wa', {})), 'wa1* wa2- wa3- wa4-');
assert.strictEqual(ids(S.steps('wa', { running: true, qr: true })), 'wa1+ wa2* wa3- wa4-');
assert.strictEqual(ids(S.steps('wa', { linked: true })), 'wa1+ wa2+ wa3+ wa4*');
assert.strictEqual(ids(S.steps('chrome', {})), 'ch1* ch2- ch3-');
assert.strictEqual(ids(S.steps('chrome', { launcher: true, default_is_mgd: true })), 'ch1+ ch2+ ch3*');
assert.deepStrictEqual(Object.keys(S.STR.de).sort(), Object.keys(S.STR.en).sort());      // every German string has an English twin
var src = fs.readFileSync(path.join(__dirname, 'setup.js'), 'utf8');
assert.ok(!/innerHTML|eval\(|document\.write/.test(src), 'textContent only');
var built = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
assert.ok(built.indexOf('MGSetup') > 0 && built.indexOf("nav_tg: 'Telegram'") > 0 && built.indexOf("id: 'whatsapp'") > 0, 'built into the desk');
// cookie import: only the browser profile Chrome last used is ticked; ticking every profile mixed accounts (Gabriel, Khalid, Firefox) and broke the logins
assert.strictEqual(S.preselect({ cookies: 500, suggested: false }), false);
assert.strictEqual(S.preselect({ cookies: 5, suggested: true }), true);
assert.strictEqual(S.preselect({ cookies: 0, suggested: true }), false);
console.log('SETUP_TESTS_OK 16');
