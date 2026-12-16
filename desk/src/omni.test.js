'use strict';
// Node test for omni.js with a tiny DOM/window stub and a controllable fetch. No dependencies.
var assert = require('assert');
var path = require('path');
var MOD = path.join(__dirname, 'omni.js');

var doc;
function El(tag) {
  this.tagName = String(tag).toUpperCase(); this.children = []; this.parentNode = null;
  this.attrs = {}; this.ls = {}; this._t = ''; this.className = ''; this.value = ''; this.id = '';
}
El.prototype.appendChild = function (c) {
  if (c.parentNode) c.parentNode.removeChild(c);
  c.parentNode = this; this.children.push(c); return c;
};
El.prototype.removeChild = function (c) {
  var i = this.children.indexOf(c);
  if (i >= 0) { this.children.splice(i, 1); c.parentNode = null; }
  return c;
};
El.prototype.setAttribute = function (k, v) { if (k === 'class') this.className = String(v); else this.attrs[k] = String(v); };
El.prototype.getAttribute = function (k) { return k === 'class' ? this.className : (k in this.attrs ? this.attrs[k] : null); };
Object.defineProperty(El.prototype, 'classList', { get: function () {
  var e = this, has = function (c) { return (' ' + e.className + ' ').indexOf(' ' + c + ' ') >= 0; };
  return { contains: has, toggle: function (c, on) { var h = has(c); on = on === undefined ? !h : !!on; if (on && !h) e.className = (e.className + ' ' + c).trim(); if (!on && h) e.className = e.className.split(' ').filter(function (x) { return x !== c; }).join(' '); return on; } };
} });
El.prototype.addEventListener = function (t, f) { (this.ls[t] = this.ls[t] || []).push(f); };
El.prototype.dispatch = function (t, ev) {
  ev = ev || {}; ev.type = t; ev.target = ev.target || this;
  ev.preventDefault = function () { ev.defaultPrevented = true; };
  (this.ls[t] || []).slice().forEach(function (f) { f(ev); });
  return ev;
};
El.prototype.click = function () { return this.dispatch('click'); };
El.prototype.focus = function () { doc.activeElement = this; };
El.prototype.select = function () {};
El.prototype.contains = function (n) { while (n) { if (n === this) return true; n = n.parentNode; } return false; };
Object.defineProperty(El.prototype, 'textContent', {
  get: function () { return this.children.length ? this.children.map(function (c) { return c.textContent; }).join('') : this._t; },
  set: function (v) { this.children.forEach(function (c) { c.parentNode = null; }); this.children = []; this._t = String(v); }
});
function matches(el, sel) {
  var m = /^([a-z0-9]+)?((?:\.[\w-]+)*)(?:\[([\w-]+)(?:=("?)([^"\]]*)\4)?\])?$/i.exec(sel);
  if (!m) throw new Error('stub selector unsupported: ' + sel);
  if (m[1] && el.tagName !== m[1].toUpperCase()) return false;
  var cls = (m[2] || '').split('.').filter(Boolean), have = el.className.split(/\s+/);
  for (var i = 0; i < cls.length; i++) if (have.indexOf(cls[i]) < 0) return false;
  if (m[3]) { var v = el.getAttribute(m[3]); if (v === null || (m[5] !== undefined && v !== m[5])) return false; }
  return true;
}
El.prototype.all = function (sel) {
  var out = [];
  (function walk(n) { n.children.forEach(function (c) { if (matches(c, sel)) out.push(c); walk(c); }); })(this);
  return out;
};
El.prototype.querySelectorAll = El.prototype.all;
El.prototype.querySelector = function (sel) { return this.all(sel)[0] || null; };

// ---- environment ----
function setup(opts) {
  opts = opts || {};
  var store = {}, hist = [], opened = [], clip = [], wl = {};
  var win = {
    location: { hash: opts.hash || '', pathname: '/', search: '' },
    history: { pushState: function (s, t, u) { hist.push(u); win.location.hash = u.charAt(0) === '#' ? u : ''; } },
    localStorage: { getItem: function (k) { return k in store ? store[k] : null; }, setItem: function (k, v) { store[k] = String(v); } },
    navigator: { clipboard: { writeText: function (t) { clip.push(t); return Promise.resolve(); } } },
    open: function (u, n, f) { opened.push([u, n, f]); },
    addEventListener: function (t, f) { (wl[t] = wl[t] || []).push(f); },
    emit: function (t) { (wl[t] || []).forEach(function (f) { f({ type: t }); }); }
  };
  if (opts.theme) store['mgdesk.omnitheme'] = opts.theme;
  var dl = {};
  doc = {
    head: new El('head'), body: new El('body'), activeElement: null,
    createElement: function (t) { return new El(t); }, createElementNS: function (n, t) { return new El(t); },
    getElementById: function (id) {
      var all = doc.head.all('style').concat(doc.body.all('style'));
      return all.filter(function (e) { return e.id === id; })[0] || null;
    },
    addEventListener: function (t, f) { (dl[t] = dl[t] || []).push(f); },
    key: function (ev) { ev.preventDefault = function () { ev.defaultPrevented = true; }; (dl.keydown || []).forEach(function (f) { f(ev); }); return ev; }
  };
  var pend = [];
  var F = function (url) { return new Promise(function (res, rej) { pend.push({ res: res, rej: rej }); F.calls.push(url); }); };
  F.calls = [];
  F.ok = function (i, data) { pend[i].res({ ok: true, json: function () { return Promise.resolve(data); } }); return tick(); };
  F.http = function (i, status) { pend[i].res({ ok: false, status: status }); return tick(); };
  F.fail = function (i, err) { pend[i].rej(err); return tick(); };
  win.fetch = F;
  global.window = win; global.document = doc;
  delete require.cache[MOD];
  var M = require(MOD);
  var container = new El('div');
  doc.body.appendChild(container);
  var s = { win: win, F: F, M: M, container: container, store: store, hist: hist, opened: opened, clip: clip };
  s.mount = function (o) { s.root = M.mount(container, o || { lang: opts.lang, banner: opts.withBanner ? undefined : '' }); return s.root; };
  s.root = s.mount();
  s.input = function () { return s.root.querySelector('[data-f="in"]'); };
  s.ask = function (q) { var i = s.input(); i.value = q; i.dispatch('input'); i.dispatch('keydown', { key: 'Enter' }); };
  s.text = function () { return s.root.textContent; };
  return s;
}
function tick() { return new Promise(function (r) { setImmediate(r); }); }

var DATA = {
  results: [
    { title: 'Hidden Wiki', url: 'http://abcdefghij234567.onion/path', snippet: 'onion thing', engines: ['ahmia'], onion: true },
    { title: 'Wikipedia: Äpfel', url: 'https://de.wikipedia.org/wiki/Apfel', snippet: 'Der Apfel ist die Frucht.', engines: ['wikipedia', 'ddg'], onion: false },
    { title: 'Apfelbaum', url: 'https://www.example.com/a/b?x=1', snippet: 'Baum', engines: ['ddg'], onion: false }
  ],
  engines: { ddg: { ok: true, n: 2 }, wikipedia: { ok: true, n: 1 }, ahmia: { ok: false, n: 0, error: 'Fehlermeldung' } }
};

var tests = [];
function test(name, fn) { tests.push([name, fn]); }

test('module exports mount/build and sets window.MGOmni', function () {
  var s = setup();
  assert.strictEqual(typeof s.M.mount, 'function');
  assert.strictEqual(typeof s.M.build, 'function');
  assert.strictEqual(s.win.MGOmni, s.M);
  delete global.window; delete require.cache[MOD];
  global.window = {}; var M2 = require(MOD);
  assert.strictEqual(global.window.MGOmni, M2);
});

test('build returns an unmounted root', function () {
  var s = setup();
  var el = s.M.build({});
  assert.strictEqual(el.parentNode, null);
  assert(/\bgs\b/.test(el.className));
});

test('wordmark: Omnisearchy in Google letter colours', function () {
  var s = setup();
  var logo = s.root.querySelector('h1.gs-logo');
  assert.strictEqual(logo.textContent, 'Omnisearchy');
  assert.strictEqual(logo.children.length, 11);
  var css = doc.head.querySelector('style').textContent, color = {};
  css.replace(/((?:\.gs-l\d,?)+)\{color:(#[0-9a-f]{6})\}/g, function (_, sel, c) { sel.split(',').forEach(function (x) { color[x.slice(1)] = c; }); });
  var want = ['#4285f4', '#ea4335', '#fbbc05', '#4285f4', '#34a853', '#ea4335'];
  for (var i = 0; i < 6; i++) assert.strictEqual(color[logo.children[i].className], want[i], 'letter ' + i);
});

test('home defaults: dark, german strings, css injected once and scoped', function () {
  var s = setup();
  assert(/gs-dark/.test(s.root.className) && /gs-home/.test(s.root.className));
  var t = s.text();
  ['Omnisearchy-Suche', 'Auf gut Glück!', 'Einstellungen', 'Omnisearchy durchsucht mehrere Suchmaschinen gleichzeitig'].forEach(function (x) { assert(t.indexOf(x) >= 0, x); });
  s.mount();
  assert.strictEqual(doc.head.all('style').length, 1);
  var css = doc.head.querySelector('style').textContent;
  assert.strictEqual(doc.head.querySelector('style').id, 'mgomni-css');
  assert(!/https?:\/\//.test(css), 'no external url in css');
  assert.strictEqual(s.root.querySelector('form').getAttribute('role'), 'search');
});

test('english strings via opts.lang', function () {
  var s = setup({ lang: 'en' });
  assert(s.text().indexOf('Omnisearchy Search') >= 0 && s.text().indexOf("I'm Feeling Lucky") >= 0);
});

test('submit calls fetch with the encoded query and writes the hash', function () {
  var s = setup();
  s.ask('äpfel & birnen');
  assert.deepStrictEqual(s.F.calls, ['/api/search?q=' + encodeURIComponent('äpfel & birnen')]);
  assert.strictEqual(s.win.location.hash, '#q=' + encodeURIComponent('äpfel & birnen'));
  assert(/gs-res/.test(s.root.className));
  assert(s.text().indexOf('Suche läuft') >= 0);
  assert.strictEqual(s.input().value, 'äpfel & birnen');
});

test('form submit event and empty query', function () {
  var s = setup();
  s.ask('   ');
  assert.strictEqual(s.F.calls.length, 0);
  s.input().value = 'abc';
  var ev = s.root.querySelector('form').dispatch('submit');
  assert(ev.defaultPrevented);
  assert.strictEqual(s.F.calls.length, 1);
});

test('results: titles, urls, new tab, noopener, stats, multi-engine note', async function () {
  var s = setup();
  s.ask('apfel');
  await s.F.ok(0, DATA);
  var links = s.root.all('a');
  assert.strictEqual(links.length, 2);
  assert.deepStrictEqual(links.map(function (a) { return a.textContent; }), ['Wikipedia: Äpfel', 'Apfelbaum']);
  links.forEach(function (a) {
    assert.strictEqual(a.getAttribute('target'), '_blank');
    assert(/noopener/.test(a.getAttribute('rel')) && /noreferrer/.test(a.getAttribute('rel')));
  });
  assert.strictEqual(links[0].getAttribute('href'), 'https://de.wikipedia.org/wiki/Apfel');
  var t = s.text();
  assert(t.indexOf('https://de.wikipedia.org › wiki › Apfel') >= 0, 'breadcrumb');
  assert(/Ungefähr 3 Ergebnisse \(\d+,\d\d Sekunden\)/.test(t), 'stats line');
  assert(t.indexOf('von 2 Suchmaschinen') >= 0);
  assert.strictEqual(s.root.all('.gs-av')[1].textContent, 'D');
});

test('onion result is text with copy button, no anchor', async function () {
  var s = setup();
  s.ask('x');
  await s.F.ok(0, DATA);
  var first = s.root.all('.gs-r')[0];
  assert(first.textContent.indexOf('Hidden Wiki') >= 0);
  assert.strictEqual(first.all('a').length, 0);
  assert(first.textContent.indexOf('nur im Tor Browser') >= 0);
  var copy = first.querySelector('button');
  assert.strictEqual(copy.textContent, 'Kopieren');
  copy.click(); await tick();
  assert.deepStrictEqual(s.clip, ['http://abcdefghij234567.onion/path']);
  assert.strictEqual(copy.textContent, 'Kopiert');
});

test('non-http urls never become anchors', async function () {
  var s = setup();
  s.ask('x');
  await s.F.ok(0, { results: [{ title: 'evil', url: 'javascript:alert(1)', snippet: '', engines: ['ddg'], onion: false }], engines: {} });
  assert.strictEqual(s.root.all('a').length, 0);
});

test('engine status line shows honest errors', async function () {
  var s = setup();
  s.ask('x');
  await s.F.ok(0, Object.assign({ bridge_error: 'tunnel down' }, DATA));
  assert.strictEqual(s.root.querySelector('.gs-eng').textContent, 'ddg ✓ 2, wikipedia ✓ 1, ahmia ✗ Fehlermeldung · bridge ✗ tunnel down');
});

test('stale response is ignored (older answers last)', async function () {
  var s = setup();
  s.ask('first');
  s.ask('second');
  assert.strictEqual(s.F.calls.length, 2);
  await s.F.ok(1, { results: [{ title: 'NEW', url: 'https://n.example/', snippet: '', engines: ['ddg'] }], engines: {} });
  await s.F.ok(0, { results: [{ title: 'OLD', url: 'https://o.example/', snippet: '', engines: ['ddg'] }], engines: {} });
  assert(s.text().indexOf('NEW') >= 0 && s.text().indexOf('OLD') < 0);
});

test('stale failure does not clobber a newer result', async function () {
  var s = setup();
  s.ask('first'); s.ask('second');
  await s.F.ok(1, DATA);
  await s.F.fail(0, new Error('late boom'));
  assert(s.text().indexOf('late boom') < 0 && s.text().indexOf('Apfelbaum') >= 0);
});

test('failure shows message, http error too', async function () {
  var s = setup();
  s.ask('x');
  await s.F.fail(0, new Error('boom'));
  assert(s.text().indexOf('Suche fehlgeschlagen: boom') >= 0);
  s.ask('y');
  await s.F.http(1, 502);
  assert(s.text().indexOf('Suche fehlgeschlagen: HTTP 502') >= 0);
});

test('empty result shows google-like message and hint', async function () {
  var s = setup();
  s.ask('zzz');
  await s.F.ok(0, { results: [], engines: { ddg: { ok: false, n: 0, error: 'timeout' } } });
  var t = s.text();
  assert(t.indexOf('Es wurden keine mit deiner Suchanfrage übereinstimmenden Dokumente gefunden.') >= 0);
  assert(t.indexOf('Statuszeile') >= 0 && t.indexOf('ddg ✗ timeout') >= 0);
});

test('tabs filter client-side by engine tag', async function () {
  var s = setup();
  s.ask('x');
  await s.F.ok(0, DATA);
  s.root.querySelector('[data-f="t-onion"]').click();
  assert.strictEqual(s.root.all('.gs-r').length, 1);
  assert.strictEqual(s.root.querySelector('[data-f="t-onion"]').getAttribute('aria-selected'), 'true');
  s.root.querySelector('[data-f="t-wiki"]').click();
  assert.strictEqual(s.root.all('.gs-r').length, 1);
  assert(s.text().indexOf('Wikipedia: Äpfel') >= 0);
  s.root.querySelector('[data-f="t-all"]').click();
  assert.strictEqual(s.root.all('.gs-r').length, 3);
});

test('lucky opens the first non-onion result in a new tab', async function () {
  var s = setup();
  var i = s.input(); i.value = 'glück'; i.dispatch('input');
  s.root.querySelector('[data-f="lucky"]').click();
  assert.strictEqual(s.F.calls.length, 1);
  await s.F.ok(0, DATA);
  assert.deepStrictEqual(s.opened, [['https://de.wikipedia.org/wiki/Apfel', '_blank', 'noopener,noreferrer']]);
});

test('theme toggle persists in localStorage and is restored', function () {
  var s = setup();
  s.root.querySelector('[data-f="th"]').click();
  assert.strictEqual(s.store['mgdesk.omnitheme'], 'light');
  assert(/gs-light/.test(s.root.className));
  s.root.querySelector('[data-f="sw"]').click();
  assert.strictEqual(s.store['mgdesk.omnitheme'], 'dark');
  assert.strictEqual(s.root.querySelector('[data-f="sw"]').getAttribute('aria-checked'), 'true');
  s.root.querySelector('[data-f="sw"]').click();
  var again = s.M.build({});
  assert(/gs-light/.test(again.className), 'new instance reads stored theme');
  var t = setup({ theme: 'light' });
  assert(/gs-light/.test(t.root.className));
});

test('settings menu switches language and theme', function () {
  var s = setup();
  s.root.querySelector('[data-f="se"]').click();
  s.root.querySelector('[data-f="m-en"]').click();
  assert(s.text().indexOf('Settings') >= 0);
  s.root.querySelector('[data-f="m-l"]').click();
  assert.strictEqual(s.store['mgdesk.omnitheme'], 'light');
});

test('hash restore on mount runs the search without pushing history', async function () {
  var s = setup({ hash: '#q=' + encodeURIComponent('foo bar') });
  assert.deepStrictEqual(s.F.calls, ['/api/search?q=foo%20bar']);
  assert.strictEqual(s.input().value, 'foo bar');
  await s.F.ok(0, DATA);
  assert.deepStrictEqual(s.hist, []);
  assert(/gs-res/.test(s.root.className));
});

test('popstate with empty hash returns home, wordmark click too', async function () {
  var s = setup();
  s.ask('x'); await s.F.ok(0, DATA);
  s.win.location.hash = ''; s.win.emit('popstate');
  assert(/gs-home/.test(s.root.className));
  s.ask('y'); await s.F.ok(1, DATA);
  s.root.querySelector('[data-f="logo"]').click();
  assert(/gs-home/.test(s.root.className) && s.win.location.hash === '');
});

test('keyboard: Escape clears, / focuses unless typing', function () {
  var s = setup();
  var i = s.input(); i.value = 'abc'; i.dispatch('input');
  assert.strictEqual(s.root.querySelector('[data-f="x"]').className.indexOf('gs-hide'), -1);
  i.dispatch('keydown', { key: 'Escape' });
  assert.strictEqual(i.value, '');
  assert(/gs-hide/.test(s.root.querySelector('[data-f="x"]').className));
  doc.activeElement = null;
  var ev = doc.key({ key: '/', target: doc.body });
  assert(ev.defaultPrevented && doc.activeElement === i);
  doc.activeElement = null;
  ev = doc.key({ key: '/', target: i });
  assert(!ev.defaultPrevented && doc.activeElement === null);
});

test('a11y: live region, tablist, labelled input, focus kept across render', async function () {
  var s = setup();
  s.ask('x');
  s.input().focus();
  await s.F.ok(0, DATA);
  assert.strictEqual(doc.activeElement.getAttribute('data-f'), 'in', 'focus restored to the new input');
  var live = s.root.querySelector('[role="status"]');
  assert.strictEqual(live.getAttribute('aria-live'), 'polite');
  assert(/Ungefähr 3 Ergebnisse/.test(live.textContent));
  assert.strictEqual(s.root.querySelector('[role="tablist"]').children.length, 3);
  assert(s.input().getAttribute('aria-label'));
});

test('banner: image above the box, wordmark fallback, fades while typing', async function () {
  var s = setup({ withBanner: true });
  var im = s.root.querySelector('img');
  assert(im && im.attrs.src === '/ui-assets/omnisearchy-banner.png', 'banner image present');
  assert(!s.root.querySelector('.gs-l0'), 'no coloured wordmark while the image is there');
  var i = s.input(); i.value = 'a'; i.dispatch('input');
  assert(/gs-typing/.test(s.root.className), 'banner fades once he types');
  i.value = ''; i.dispatch('input');
  assert(!/gs-typing/.test(s.root.className), 'banner returns when the box is empty again');
  i.value = 'b'; i.dispatch('input'); s.root.querySelector('[data-f="th"]').click();
  assert(/gs-typing/.test(s.root.className), 'typing state survives a re-render');
  im = s.root.querySelector('img'); im.dispatch('error', {});
  assert(!s.root.querySelector('img') && s.root.querySelector('.gs-l0'), 'image error falls back to the wordmark');
  var s2 = setup(); s2.mount({ lang: 'de', banner: '' });
  assert(!s2.root.querySelector('img') && s2.root.querySelector('.gs-l0'), 'no banner configured');
});

(async function run() {
  var n = 0;
  for (var i = 0; i < tests.length; i++) {
    try { await tests[i][1](); n++; }
    catch (e) { console.error('FAIL: ' + tests[i][0] + '\n' + (e && e.stack || e)); process.exit(1); }
  }
  console.log('OMNI_TESTS_OK ' + n);
})();
