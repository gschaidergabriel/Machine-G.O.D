'use strict';
var assert = require('assert'), fs = require('fs'), path = require('path');
var A = require(path.join(__dirname, 'atlas.js')), S = A.STR.de;

// query string: stable order, empty parts left out, values joined with commas and encoded
assert.strictEqual(A.query({}), '');
assert.strictEqual(A.query({ q: 'Gäste mit Wohnmobil', f: { land: ['DE', 'AT'], geschlecht: ['w'] }, min: 5, sure: true, sort: 'name', seite: 2 }),
  'q=G%C3%A4ste%20mit%20Wohnmobil&geschlecht=w&land=DE%2CAT&min_punkte=5&nur_belegt=1&sort=name&seite=2');
assert.strictEqual(A.query({ f: { ort: ['St. Peter & Paul'] }, sort: 'boese' }), 'ort=St.%20Peter%20%26%20Paul');   // unknown sort is dropped
assert.strictEqual(A.query({ f: { unbekannt: ['x'] } }), '');                                                      // only known facets

// toggle: on, off, copies (the old state stays untouched), page back to 1
var s0 = { q: 'Graz', f: { land: ['DE'] }, seite: 3 }, s1 = A.toggle(s0, 'land', 'AT');
assert.deepStrictEqual(s1.f.land, ['DE', 'AT']); assert.deepStrictEqual(s0.f.land, ['DE']); assert.strictEqual(s1.seite, 1); assert.strictEqual(s1.q, 'Graz');
assert.deepStrictEqual(A.toggle(s1, 'land', 'DE').f.land, ['AT']);
assert.deepStrictEqual(A.toggle({}, 'sprache', 'en').f, { sprache: ['en'] });
assert.deepStrictEqual(A.adoptFilters({ geschlecht: ['w'], sprache: ['en'], quatsch: ['x'], land: [] }), { geschlecht: ['w'], sprache: ['en'] });
assert.deepStrictEqual(A.adoptFilters(null), {});

// bars: log scale, never 0 for someone with data, never above 100
assert.strictEqual(A.barPct(0, 100), 0); assert.strictEqual(A.barPct(5, 0), 0); assert.strictEqual(A.barPct(100, 100), 100);
assert.ok(A.barPct(1, 10000) >= 3 && A.barPct(1, 10000) < 20); assert.ok(A.barPct(10, 100) > 40);                  // 10 of 100 is clearly visible
assert.strictEqual(A.barPct(500, 100), 100);

// names, gender text (guessed is always marked), facet + token labels
assert.strictEqual(A.langName('en', 'de'), 'Englisch'); assert.strictEqual(A.langName('en', 'en'), 'English'); assert.strictEqual(A.langName('xx', 'de'), 'XX');
assert.strictEqual(A.landName('DE', 'de'), 'Deutschland'); assert.strictEqual(A.landName('ZZ', 'de'), 'ZZ');
assert.strictEqual(A.genderText('w', 'vorname', S), 'weiblich · vermutet (Vorname)');
assert.strictEqual(A.genderText('m', 'angegeben', S), 'männlich');
assert.strictEqual(A.genderText('u', '', S), 'unbekannt'); assert.strictEqual(A.genderText(null, '', S), 'unbekannt');
assert.strictEqual(A.facetLabel('land', 'AT', S, 'de'), 'Österreich (AT)'); assert.strictEqual(A.facetLabel('gast', 'ja', S, 'de'), 'ja');
assert.strictEqual(A.facetLabel('hat', 'fahrzeug', S, 'de'), 'Fahrzeug'); assert.strictEqual(A.facetLabel('stufe', 'reich', A.STR.en, 'en'), 'rich');
assert.strictEqual(A.tokenText('sprache:en', S, 'de'), 'Sprache: Englisch'); assert.strictEqual(A.tokenText('geschlecht:w', S, 'de'), 'Geschlecht: weiblich');
assert.strictEqual(A.tokenText('hat:gast', S, 'de'), 'Hat: Gast'); assert.strictEqual(A.tokenText('land:DE', S, 'de'), 'Land: Deutschland (DE)');
assert.strictEqual(A.tokenText('plz:8010', S, 'de'), 'plz:8010');                                                  // unknown operators stay as they are
assert.strictEqual(A.fmt(S.hits, { n: 7 }), '7 Menschen');

// every German string has an English twin (and the example sentences too)
assert.deepStrictEqual(Object.keys(A.STR.de).sort(), Object.keys(A.STR.en).sort());
assert.strictEqual(A.STR.de.ph.length, A.STR.en.ph.length);
A.FACETS.forEach(function (f) { assert.ok(S['f_' + f] && A.STR.en['f_' + f], f); });

// mount against a tiny fake DOM + fake fetch: it asks the bridge on 8881 and draws cards with textContent only
function el(tag) {
  var e = { tagName: tag, children: [], style: { setProperty: function () {} }, className: '', textContent: '', attrs: {}, classList: { add: function () {}, remove: function () {}, toggle: function () {}, contains: function () { return false; } },
    appendChild: function (c) { this.children.push(c); c.parentNode = this; return c; }, setAttribute: function (k, v) { this.attrs[k] = v; }, getAttribute: function (k) { return this.attrs[k]; },
    removeAttribute: function () {}, remove: function () {}, querySelector: function () { return null; } };
  Object.defineProperty(e, 'textContent', { get: function () { return this._t || this.children.map(function (c) { return c.textContent; }).join(' '); }, set: function (v) { this._t = String(v); this.children = []; } });
  return e;
}
var doc = { createElement: el, getElementById: function () { return null; }, head: el('head'), activeElement: null };
var calls = [];
var fakeRoot = { document: doc, location: { protocol: 'http:', hostname: '127.0.0.1' }, setInterval: function () { return 1; }, clearInterval: function () {}, setTimeout: function () {},
  fetch: function (u) { calls.push(u); return Promise.resolve({ json: function () { return Promise.resolve({ bereit: true, total: 1, seite: 1, seiten: 1, treffer: [{ id: 1, name: 'Anna Muster', g: 'w', gq: 'vorname', sprachen: [{ c: 'en', q: 'nachrichten' }], punkte: 9, stufe: 'mittel', orte: ['Graz'], land: 'DE', gast: true, gastjahre: ['2025'] }], facetten: { geschlecht: [{ wert: 'w', n: 1, an: false }] }, verstanden: [], max_punkte: 9 }); } }); } };
global.window = undefined;
var src = fs.readFileSync(path.join(__dirname, 'atlas.js'), 'utf8');
(new Function('globalThis', 'module', src))(fakeRoot, undefined);
var node = el('div'); node.ownerDocument = doc;
fakeRoot.MGAtlas.mount(node, { lang: 'de' });
setTimeout(function () {
  assert.ok(calls[0].indexOf('http://127.0.0.1:8881/atlas/suche?') === 0, calls[0]);
  var text = node.textContent;
  assert.ok(text.indexOf('Anna Muster') >= 0 && text.indexOf('vermutet (Vorname)') >= 0 && text.indexOf('Englisch') >= 0 && text.indexOf('Gast 2025') >= 0, text.slice(0, 400));
  assert.ok(text.indexOf('1 Mensch') >= 0);

  // source rules: textContent only, ES5, read only, wired into the app and the build
  assert.ok(!/innerHTML|eval\(|document\.write|insertAdjacentHTML/.test(src), 'textContent only');
  assert.ok(!/=>|\bconst\b|\blet\b|`/.test(src.replace(/'[^'\n]*'/g, "''")), 'ES5 only');
  assert.ok(!/method:\s*'POST'/.test(src), 'the page never writes');
  var app = fs.readFileSync(path.join(__dirname, 'app.js'), 'utf8');
  assert.ok(app.indexOf("native: 'atlas'") > 0 && app.indexOf('MGAtlas.mount') > 0 && app.indexOf("nav_atlas: 'Atlas'") !== app.lastIndexOf("nav_atlas: 'Atlas'"), 'wired into app.js (de + en)');
  assert.ok(app.indexOf("id: 'wh'") < app.indexOf("id: 'atlas'") && app.indexOf("id: 'atlas'") < app.indexOf("id: 'brain'"), 'rail: right after Willhaben');
  assert.ok(app.indexOf("id: 'atlas'") < app.indexOf("id: 'chromeset'"), 'before chromeset (which stays last)');
  var build = fs.readFileSync(path.join(__dirname, '..', 'build.py'), 'utf8');
  assert.ok(build.indexOf('atlas.js') > 0, 'inlined by build.py');
  var built = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
  assert.ok(built.indexOf('MGAtlas') > 0 && built.indexOf("native: 'atlas'") > 0, 'built into the desk');
  console.log('ATLAS_TESTS_OK');
}, 30);
