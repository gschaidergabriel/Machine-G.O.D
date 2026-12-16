// node dreams.test.js -> DREAMS_JS_OK
var D = require('./dreams.js'), assert = require('assert'), n = 0;
function ok(c, m) { assert.ok(c, m); n++; }
var ts = new Date(2026, 11, 17, 2, 14).getTime() / 1000;
var q = D.quote({ kind: 'night', ts: ts, title: 'Die Brücke', text: 'Zeile eins\nZeile zwei', phases: { reflections: ['Wachen ist Halten.'] } }, 'de');
ok(q.split('\n')[0] === '[Nachttraum · 17.12. 02:14 · „Die Brücke“]', q);
ok(q.indexOf('> Zeile eins\n> Zeile zwei\n> – Wachen ist Halten.') > 0, q);
ok(D.quote({ kind: 'day', ts: ts, text: 'x' }, 'en').indexOf('[Day-dream · ') === 0);
ok(D.quote({ kind: 'refl', ts: ts, text: 'y' }, 'xx').indexOf('[Reflexion · ') === 0);
var t = function (k, a) { return k + (a == null ? '' : '(' + a + ')'); };
ok(D.statusLine({ asleep: true, settings: { wake: '09:00', sleep: true }, counts: { day: 3, night: 1 } }, t) === 'dr_asleep(09:00) · ☀ 3 · ☾ 1');
ok(D.statusLine({ asleep: false, settings: { bedtime: '01:30', sleep: true } }, t).indexOf('dr_awake(01:30)') === 0);
ok(D.statusLine({ asleep: false, settings: { sleep: false } }, t).indexOf('dr_sleepoff') === 0);
var p = D.payload({ bedtime: '01:30' }, { getTimezoneOffset: function () { return -420; } });
ok(p.bedtime === '01:30' && p.tz_offset_min === 420 && typeof p.tz === 'string', JSON.stringify(p));
console.log('DREAMS_JS_OK ' + n);
