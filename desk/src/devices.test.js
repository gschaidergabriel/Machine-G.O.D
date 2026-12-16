'use strict';
var assert = require('assert'), fs = require('fs'), path = require('path');
var D = require(path.join(__dirname, 'devices.js'));
var keys = function (g) { return g.map(function (x) { return x[0] + ':' + x[1].map(function (d) { return d.id; }).join(','); }); };
var devs = [{ id: 's2', name: 'Bildschirm 2', modality: 'video' }, { id: 's10', name: 'Bildschirm 10', modality: 'video' }, { id: 's1', name: 'Bildschirm 1', modality: 'video' },
  { id: 'k1', name: 'Kamera Tor', modality: 'video' }, { id: 'm1', name: 'Mikrofon Kamera 112', modality: 'audio' }, { id: 'c1', name: 'Kanal Mail', modality: 'video' },
  { id: 'i1', name: 'Inhalt WhatsApp', modality: 'video' }, { id: 'b', name: 'Browser (Chrome-Tabs)', modality: 'video' }, { id: 'p', name: 'PIXY Kopf Ohren', modality: 'audio' }, { id: 'x', name: 'Kamerad', modality: 'video' }];
assert.deepStrictEqual(keys(D.groups(devs)), ['screens:s1,s2,s10', 'cams:k1', 'mics:m1,p', 'channels:c1', 'contents:i1', 'other:b,x']);   // group by name prefix, numbers sorted as numbers, foreign audio -> mics, "Kamerad" is no camera
assert.deepStrictEqual(D.groups([{ id: 'x', name: 'X' }]).map(function (x) { return x[0] + x[1].length; }), ['screens0', 'cams0', 'mics0', 'channels0', 'contents0', 'other1']);
assert.deepStrictEqual(D.groups(null).map(function (x) { return x[0]; }), ['screens', 'cams', 'mics', 'channels', 'contents']);
var v = D.visible([{ id: '1', name: 'host-sehen', approved: false }, { id: '2', name: 'host-hoeren', approved: true }, { id: '3', name: 'Kamera Tor', approved: false }]);
assert.deepStrictEqual([v.shown.map(function (d) { return d.id; }), v.hidden.map(function (d) { return d.id; })], [['2', '3'], ['1']]);   // only BLOCKED collective devices are hidden
assert.deepStrictEqual(Object.keys(D.STR.de).sort(), Object.keys(D.STR.en).sort());
var src = fs.readFileSync(path.join(__dirname, 'devices.js'), 'utf8');
assert.ok(!/innerHTML|eval\(|document\.write/.test(src), 'textContent only');
var built = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
assert.ok(built.indexOf('MGDevices') > 0 && built.indexOf("native: 'dev'") > 0, 'built into the desk, Geraete is native');
assert.ok(built.indexOf("k: 'nav_dev', kind: 'classic'") < 0, 'Geraete no longer opens the old console');
console.log('DEVICES_TESTS_OK 9');
var app = fs.readFileSync(path.join(__dirname, 'app.js'), 'utf8');
assert.ok(app.indexOf("id: 'term'") < 0 && app.indexOf("row(t('set_classic')") < 0, 'no way back to the old terminal/console');
console.log('NO_OLD_TERMINAL_OK');
