'use strict';
var assert = require('assert'), fs = require('fs'), path = require('path');
var D = require(path.join(__dirname, 'devices.js'));
var g = D.groups([{ id: 'b', name: 'Zoo', modality: 'video' }, { id: 'a', name: 'Alpha', modality: 'video' }, { id: 'm', name: 'Mic', modality: 'audio' }]);
assert.deepStrictEqual(g.map(function (x) { return x[0] + ':' + x[1].map(function (d) { return d.id; }).join(','); }), ['video:a,b', 'audio:m']);   // sorted by name, no empty "other"
assert.deepStrictEqual(D.groups([{ id: 'x', name: 'X' }]).map(function (x) { return x[0] + x[1].length; }), ['video0', 'audio0', 'other1']);
assert.deepStrictEqual(D.groups(null).map(function (x) { return x[0]; }), ['video', 'audio']);
assert.deepStrictEqual(Object.keys(D.STR.de).sort(), Object.keys(D.STR.en).sort());
var src = fs.readFileSync(path.join(__dirname, 'devices.js'), 'utf8');
assert.ok(!/innerHTML|eval\(|document\.write/.test(src), 'textContent only');
var built = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
assert.ok(built.indexOf('MGDevices') > 0 && built.indexOf("native: 'dev'") > 0, 'built into the desk, Geraete is native');
assert.ok(built.indexOf("k: 'nav_dev', kind: 'classic'") < 0, 'Geraete no longer opens the old console');
console.log('DEVICES_TESTS_OK 7');
var app = fs.readFileSync(path.join(__dirname, 'app.js'), 'utf8');
assert.ok(app.indexOf("id: 'term'") < 0 && app.indexOf("row(t('set_classic')") < 0, 'no way back to the old terminal/console');
console.log('NO_OLD_TERMINAL_OK');
