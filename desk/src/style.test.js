'use strict';
var assert = require('assert'), fs = require('fs'), path = require('path'), d = path.join(__dirname, '..');
var html = fs.readFileSync(path.join(d, 'index.html'), 'utf8'), css = fs.readFileSync(path.join(d, 'skin/classic.css'), 'utf8'), js = fs.readFileSync(path.join(d, 'skin/classic.js'), 'utf8');
// Stil-Schicht im Desk
['plusfield', 'portal', 'sk-eye', '--plusmask', 'plusbreath', 'portalpulse', 'eyeflick', '.hdr::before,.pill::before,.drawer::before'].forEach(function (k) { assert(html.indexOf(k) >= 0, 'fehlt im Desk: ' + k); });
// Skelett statt altem Logo/PNG: Emblem ist generiert, kein PNG-Tausch
assert(html.indexOf('class="sk-eye"') >= 0, 'Skelett-Emblem'); assert(html.indexOf("var LOGO = '<svg viewBox=\"0 0 39 34\"") >= 0, 'LOGO = Skelett');
assert(!/lg\.src = '\/ui-assets\/logo-emblem\.png'/.test(html), 'kein PNG-Tausch');
// Loop-Ansicht + Wortliste
['id="p-loop"', "nav_loop: 'Loop'", "tab_loop: 'Loop'", 'function renderLoop', 'MGVocab', 'Reflexionen'].forEach(function (k) { assert(html.indexOf(k) >= 0, 'fehlt: ' + k); });
assert(html.indexOf("'/api/cdaemon/stream?'") >= 0 || html.indexOf('/api/cdaemon/stream?') >= 0);
// Skin
assert(/--bg:#15131f/.test(css) && /plusfield|stroke='%23b79cff'/.test(css), 'Skin-Farben/Plus-Feld');
assert(js.indexOf('MGVocab') >= 0 && js.indexOf('MutationObserver') >= 0 && js.indexOf('DE_EXACT') >= 0, 'Skin-Skript mit Wortliste');
new Function(js); // syntaktisch ladbar
// Skin-Skript gegen eine Attrappe: Tab "Stream" -> "Loop", Platzhalter uebersetzt
var texts = [{ v: 'Stream', p: { tagName: 'DIV', closest: function () { return null; }, matches: function () { return false; } } }];
var doc = { documentElement: { setAttribute: function () {} }, body: null, createTreeWalker: function () { return { nextNode: function () { return null; } }; }, addEventListener: function () {} };
var ctx = { window: {}, document: doc, localStorage: { getItem: function () { return null; } }, NodeFilter: { SHOW_ELEMENT: 1, SHOW_TEXT: 4 }, requestAnimationFrame: function (f) { f(); }, MutationObserver: function () { this.observe = function () {}; } };
var run = new Function('window', 'document', 'localStorage', 'NodeFilter', 'requestAnimationFrame', 'MutationObserver', 'location', js + '\nreturn window.MGVocab;');
var V = run(ctx.window, doc, ctx.localStorage, ctx.NodeFilter, ctx.requestAnimationFrame, ctx.MutationObserver, { hash: '' });
assert.strictEqual(V.rewrite('Stream', 'de'), 'Loop'); assert.strictEqual(V.rewrite('Settings', 'de'), 'Einstellungen');
// Modulmodus: /classic/#mod=studio|android blendet die Huelle aus und oeffnet die Seite; ohne Hash passiert nichts
(function () {
  var added = [], opened = 0, d2 = { documentElement: { setAttribute: function () {}, classList: { add: function () { added.push([].slice.call(arguments).join(' ')); } } }, body: {}, head: { appendChild: function () {} }, createElement: function () { return {}; }, createTreeWalker: doc.createTreeWalker, addEventListener: function () {}, querySelector: function () { return null; }, getElementById: function () { return {}; } };
  var win = { mgdStudio: { open: function () { opened++; } } };
  var r2 = new Function('window', 'document', 'localStorage', 'NodeFilter', 'requestAnimationFrame', 'MutationObserver', 'location', 'setTimeout', js);
  r2(win, d2, ctx.localStorage, ctx.NodeFilter, ctx.requestAnimationFrame, ctx.MutationObserver, { hash: '#mod=studio' }, function (f) { f(); });
  assert(added.join('|').indexOf('mgmod') >= 0 && added.join('|').indexOf('mgmod-studio') >= 0, 'Modulmodus setzt mgmod-Klassen'); assert.strictEqual(opened, 1, 'Studio wird geoeffnet');
  added = []; opened = 0; r2(win, d2, ctx.localStorage, ctx.NodeFilter, ctx.requestAnimationFrame, ctx.MutationObserver, { hash: '' }, function (f) { f(); });
  assert.strictEqual(added.length, 0); assert.strictEqual(opened, 0, 'ohne Hash kein Modulmodus');
})();
// Desk: Modul-Ansichten (Bildstudio/Omnisearchy/EntityTube/Android) haben eine Buehne und eine Schienenansicht
['id="wk"', 'id="wkBody"', 'body.wk-open .wk{display:block}'].forEach(function (k) { assert(html.indexOf(k) >= 0, 'Buehne: ' + k); });
['nav_search', 'nav_tube', 'nav_android', "kind: 'mod'", '/classic/#mod=studio', '/classic/#mod=android', ':8872/'].forEach(function (k) { assert(html.indexOf(k) >= 0, 'Ansicht: ' + k); });
assert(html.indexOf('{ lang: LANG, theme:') >= 0 && html.indexOf('{ lang: lang,') < 0, 'Omnisearchy bekommt die Desk-Sprache (LANG)');
assert(!/id: 'img'[^\n]*kind: 'classic'/.test(html), 'Bildstudio ist keine schmale Konsole mehr');
assert(fs.existsSync(path.join(__dirname, '..', 'skin', 'android.js')) && /mgdAndroid/.test(fs.readFileSync(path.join(__dirname, '..', 'skin', 'android.js'), 'utf8')), 'Android-Seite im Skin, exportiert open');
// Reduced-Motion-Schutz bleibt
assert(/prefers-reduced-motion:reduce/.test(html) && /prefers-reduced-motion:reduce/.test(css));
// Kontrast (WCAG): Text auf dem Grund, gedaempfter Text, Link und Akzent-Rot muessen lesbar bleiben
function tok(n) { var m = new RegExp('--' + n + ':(#[0-9a-fA-F]{6})').exec(html); assert(m, 'Token ' + n); return m[1]; }
function lum(h) { var c = [1, 3, 5].map(function (i) { var v = parseInt(h.substr(i, 2), 16) / 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }); return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]; }
function ratio(a, b) { var x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); }
[['ink', 'bg', 7], ['muted', 'bg', 4.5], ['link', 'bg', 4.5], ['crimson', 'bg', 4.5], ['ink', 'bg2', 7], ['muted', 'bg2', 4.5]].forEach(function (c) { var r = ratio(tok(c[0]), tok(c[1])); assert(r >= c[2], c[0] + ' auf ' + c[1] + ' nur ' + r.toFixed(2)); });
// keine PNG-Symbole in der Schiene
assert(!/\/ui-assets\/(icon|ic-)[^'"]*\.png/.test(html), 'keine PNG-Icons');
// Fokusring vorhanden
assert(html.indexOf('.fx:focus-visible{outline:2px solid var(--crimson)') >= 0, 'Fokusring');
console.log('STYLE_TESTS_OK');
