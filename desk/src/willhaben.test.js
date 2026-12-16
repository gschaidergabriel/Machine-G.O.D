'use strict';
var assert = require('assert'), fs = require('fs'), path = require('path');
var W = require(path.join(__dirname, 'willhaben.js')), S = W.STR.de;
var STATUS = 'Modus: voll\nSperrliste: Margret, Christoph, Frau Alice\nManuelle Inserate: Anhängerverleih\nChats im Zustand: 77 | Sendungen letzte 24h: 3\nLetzte Logzeilen:\n' +
  '2026-12-15 18:40:59 Lauf ok (voll): gesendet=0, gemeldet=0, trocken=0, 59s\n2026-12-15 18:50:09 Lauf ok (voll): gesendet=0, gemeldet=0, trocken=0, 9s\n\nTimer: active\n';

var p = W.parseWache(STATUS);
assert.deepStrictEqual([p.modus, p.sperr, p.manuell, p.chats, p.sendungen24, p.timer], ['voll', ['Margret', 'Christoph', 'Frau Alice'], ['Anhängerverleih'], 77, 3, 'active']);
assert.strictEqual(p.log.length, 2);                                                 // the blank line and the Timer line are not log lines
assert.deepStrictEqual(W.parseWache('').sperr, []);                                  // never throws on empty/odd input
assert.strictEqual(W.parseWache(null).modus, '');
assert.strictEqual(W.parseWache('Modus: aus\nTimer: inactive').timer, 'inactive');

assert.deepStrictEqual(W.lastRun(p.log), { zeit: '18:50', tag: '2026-12-15', ok: true });
assert.strictEqual(W.lastRun(['2026-12-15 18:50:09 Lauf ok (voll)', '2026-12-15 19:00:09 MELDUNG lesen: Wache: Lesen der Chats fehlgeschlagen']).ok, false);   // newest line wins
assert.strictEqual(W.lastRun(['2026-12-15 19:00:09 Notiz aktualisiert']).ok, null);
assert.strictEqual(W.lastRun([]).zeit, '');

var sw = W.parseSwitch('Schalter: AN\nHalt: nein\nHeute: 2026-12-15: PAUSENTAG, Fenster 09:20-19:11, erledigt 0\nAntwortzeiten (letzte): 0.3s, 0.4s');
assert.strictEqual(sw.on, true);
assert.deepStrictEqual(sw.rows[0], ['Halt', 'nein']);
assert.strictEqual(sw.rows[1][1].indexOf('PAUSENTAG') >= 0, true);                    // the value keeps its own colons
assert.strictEqual(W.parseSwitch('Schalter: an\nHeute zusammengeführt: 0 (Limit 5)').on, true);
assert.strictEqual(W.parseSwitch('Schalter: aus').on, false);
assert.strictEqual(W.parseSwitch('irgendwas').on, null);

assert.strictEqual(W.lage({ wache: { text: STATUS } }, S), 'Modus „voll“ · Timer läuft · letzter Lauf 18:50 ok · 3 Sendungen in 24 Stunden');
assert.ok(W.lage({ wache: { text: 'Modus: aus\nTimer: inactive' } }, S).indexOf('Timer AUS') > 0);
assert.ok(W.lage(null, S).length > 0);                                               // no data: still a sentence, no exception
assert.strictEqual(W.lage({ wache: { text: STATUS } }, W.STR.en), 'Mode "voll" · timer running · last run 18:50 ok · 3 messages sent in 24 hours');

assert.strictEqual(W.timerLine({ t_ActiveState: 'active', s_ActiveState: 'activating', s_Result: 'success', t_LastTriggerUSec: 'Tue 2026-12-15 18:20:00 CET' }, S), 'läuft gerade · zuletzt 2026-12-15 18:20:00 CET');
assert.strictEqual(W.timerLine({ t_ActiveState: 'active', s_ActiveState: 'inactive', s_Result: 'exit-code' }, S), 'letzter Lauf fehlgeschlagen');
assert.strictEqual(W.timerLine({ t_ActiveState: 'inactive' }, S), S.t_off);
assert.strictEqual(W.timerLine(undefined, S), S.t_off);

assert.strictEqual(W.validId('2087123456'), true);
['', '12345', '1234567890123', '123456 --ja', '12 3456', 'abc', null, '-123456'].forEach(function (x) { assert.strictEqual(W.validId(x), false, String(x)); });
assert.strictEqual(W.validEntry('Frau Alice'), true);
['', '   ', 'a#b', 'a\nb', new Array(82).join('x')].forEach(function (x) { assert.strictEqual(W.validEntry(x), false, JSON.stringify(x)); });
assert.strictEqual(W.validEntry(new Array(81).join('x')), true);                    // exactly 80
assert.strictEqual(W.searchUrl('Tisch & Stuhl'), 'https://www.willhaben.at/iad/kaufen-und-verkaufen/marktplatz?keyword=Tisch%20%26%20Stuhl');
assert.strictEqual(W.modeLabel('nur-melden', S), 'Nur melden');
assert.strictEqual(W.modeLabel('erstanfragen', W.STR.en), 'First requests');

assert.deepStrictEqual(Object.keys(W.STR.de).sort(), Object.keys(W.STR.en).sort());   // every German string has an English twin
var src = fs.readFileSync(path.join(__dirname, 'willhaben.js'), 'utf8');
assert.ok(!/innerHTML|eval\(|document\.write|insertAdjacentHTML/.test(src), 'textContent only');
assert.ok(!/=>|\bconst\b|\blet\b|`/.test(src.replace(/'[^'\n]*'/g, "''")), 'ES5 only');
assert.ok(src.indexOf('--ja') < 0 && !/'ja'/.test(src), 'the real deactivation is never offered');
var app = fs.readFileSync(path.join(__dirname, 'app.js'), 'utf8');
assert.ok(app.indexOf("native: 'wh'") > 0 && app.indexOf('MGWillhaben.mount') > 0 && app.indexOf("nav_wh: 'Willhaben'") > 0 && app.indexOf("nav_wh: 'Willhaben'") !== app.lastIndexOf("nav_wh: 'Willhaben'"), 'wired into app.js (de + en)');
assert.ok(app.indexOf("id: 'wh'") < app.indexOf("id: 'chromeset'"), 'before chromeset (which stays last)');
var built = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
assert.ok(built.indexOf('MGWillhaben') > 0 && built.indexOf("native: 'wh'") > 0, 'built into the desk');
console.log('WILLHABEN_TESTS_OK');
