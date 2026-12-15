/* Omnisearchy: Google-style front end for the multi-engine search backend.
   Vanilla ES5, no external assets. window.MGOmni = { mount, build }. All CSS is scoped under .gs. */
(function (root) {
  'use strict';
  var SVGNS = 'http://www.w3.org/2000/svg';
  var P_SEARCH = 'M15.5 14h-.79l-.28-.27A6.47 6.47 0 0 0 16 9.5 6.5 6.5 0 1 0 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14z';
  var P_CLEAR = 'M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z';
  var THEME_KEY = 'mgdesk.omnitheme';

  var STR = {
    de: {
      brand: 'Omnisearchy', box: 'Suche', clear: 'Suche löschen', settings: 'Einstellungen', light: 'Hell', dark: 'Dunkel',
      darkSw: 'Dunkles Design', go: 'Omnisearchy-Suche', lucky: 'Auf gut Glück!', home: 'Startseite',
      foot: 'Omnisearchy durchsucht mehrere Suchmaschinen gleichzeitig', all: 'Alle', wiki: 'Wikipedia', onion: 'Onion',
      searching: 'Suche läuft …', failed: 'Suche fehlgeschlagen', err: 'Fehler', copy: 'Kopieren', copied: 'Kopiert',
      tor: 'nur im Tor Browser', theme: 'Design', language: 'Sprache',
      none: 'Es wurden keine mit deiner Suchanfrage übereinstimmenden Dokumente gefunden.',
      hint: 'Prüfe die Statuszeile der Suchmaschinen oben auf Fehlermeldungen oder versuche andere Suchbegriffe.',
      from: function (n) { return 'von ' + n + ' Suchmaschinen'; },
      stats: function (n, s) { return 'Ungefähr ' + n.toLocaleString('de-DE') + (n === 1 ? ' Ergebnis' : ' Ergebnisse') + ' (' + s.toFixed(2).replace('.', ',') + ' Sekunden)'; }
    },
    en: {
      brand: 'Omnisearchy', box: 'Search', clear: 'Clear search', settings: 'Settings', light: 'Light', dark: 'Dark',
      darkSw: 'Dark theme', go: 'Omnisearchy Search', lucky: "I'm Feeling Lucky", home: 'Home',
      foot: 'Omnisearchy searches several search engines at once', all: 'All', wiki: 'Wikipedia', onion: 'Onion',
      searching: 'Searching …', failed: 'Search failed', err: 'error', copy: 'Copy', copied: 'Copied',
      tor: 'Tor Browser only', theme: 'Theme', language: 'Language',
      none: 'Your search did not match any documents.',
      hint: 'Check the engine status line above for errors, or try different keywords.',
      from: function (n) { return 'found by ' + n + ' search engines'; },
      stats: function (n, s) { return 'About ' + n.toLocaleString('en-US') + (n === 1 ? ' result' : ' results') + ' (' + s.toFixed(2) + ' seconds)'; }
    }
  };

  var CSS = [
    '.gs{--bg:#fff;--fg:#4d5156;--hi:#202124;--mut:#70757a;--sf:#f8f9fa;--bd:#dfe1e5;--bd2:#dadce0;--lk:#1a0dab;--vl:#681da8;--acc:#1a73e8;--line:#ebebeb;--foot:#f2f2f2;--av:#f1f3f4;--bad:#d93025;--sh:rgba(32,33,36,.28);',
    'position:relative;height:100%;overflow:auto;display:flex;flex-direction:column;font:17.5px Arial,sans-serif;background:var(--bg);color:var(--fg)}',
    '.gs-dark{--bg:#202124;--fg:#bdc1c6;--hi:#e8eaed;--mut:#9aa0a6;--sf:#303134;--bd:#5f6368;--bd2:#5f6368;--lk:#8ab4f8;--vl:#c58af9;--acc:#8ab4f8;--line:#3c4043;--foot:#171717;--av:#303134;--bad:#f28b82;--sh:rgba(0,0,0,.5)}',
    '.gs *{box-sizing:border-box}.gs button{font:inherit;color:inherit;cursor:pointer}',
    '.gs :focus-visible{outline:2px solid #4285f4;outline-offset:2px}.gs .gs-pill input:focus-visible{outline:0}',
    '.gs-sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}.gs .gs-hide{display:none}',
    '.gs-main{flex:1;display:flex;flex-direction:column;min-height:0}',
    '.gs-top{position:relative;display:flex;justify-content:flex-end;align-items:center;gap:4px;padding:12px 16px}',
    '.gs-link{background:none;border:0;padding:8px 12px;border-radius:16px;font-size:16px;color:var(--hi)}.gs-link:hover{text-decoration:underline}',
    '.gs-menu{position:absolute;right:16px;top:100%;z-index:5;min-width:220px;display:flex;flex-direction:column;gap:8px;padding:12px;background:var(--bg);color:var(--hi);border:1px solid var(--bd2);border-radius:8px;box-shadow:0 2px 10px var(--sh)}',
    '.gs-head .gs-menu{right:0}.gs-menu b{font-size:15px;color:var(--mut);font-weight:400}.gs-row{display:flex;gap:4px}',
    '.gs-row button{flex:1;padding:6px 10px;background:var(--sf);border:1px solid var(--sf);border-radius:4px}.gs-row button[aria-pressed=true]{border-color:var(--acc);color:var(--acc)}',
    '.gs-center{flex:1;display:flex;flex-direction:column;align-items:center;padding-top:10vh}',
    '.gs-logo{display:block;margin:0 0 28px;padding:0;border:0;background:none;font:400 72px/1.1 "Google Sans",Arial,sans-serif;letter-spacing:-2px;user-select:none}',
    '.gs-res .gs-logo{margin:0;font-size:32px;letter-spacing:-1px;cursor:pointer}',
    '.gs-l0,.gs-l3{color:#4285f4}.gs-l1,.gs-l5{color:#ea4335}.gs-l2{color:#fbbc05}.gs-l4{color:#34a853}',
    '.gs-form{width:100%;max-width:584px;padding:0 12px;display:flex;flex-direction:column;align-items:center}.gs-res .gs-form{max-width:692px;flex:1;padding:0}',
    '.gs-pill{display:flex;align-items:center;width:100%;height:46px;padding:0 8px 0 16px;background:var(--bg);border:1px solid var(--bd);border-radius:24px;transition:box-shadow .15s}',
    '.gs-dark .gs-pill{background:var(--sf)}.gs-pill:hover,.gs-pill:focus-within{box-shadow:0 1px 6px var(--sh);border-color:transparent}',
    '.gs-pill input{flex:1;min-width:0;height:100%;margin:0 8px;border:0;outline:0;background:transparent;color:var(--hi);font:20px Arial,sans-serif}',
    '.gs-ico{width:20px;height:20px;fill:#9aa0a6;flex:none}.gs-x{display:flex;padding:6px;background:none;border:0;border-radius:50%}',
    '.gs-btns{display:flex;justify-content:center;margin-top:18px;gap:8px}',
    '.gs-btn{height:36px;padding:0 16px;background:var(--sf);border:1px solid var(--sf);border-radius:4px;font-size:17.5px;color:#3c4043}.gs-dark .gs-btn{color:#e8eaed}',
    '.gs-btn:hover{border-color:var(--bd2);box-shadow:0 1px 1px rgba(0,0,0,.1);color:var(--hi)}',
    '.gs-foot{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;padding:15px 30px;background:var(--foot);border-top:1px solid var(--line);color:var(--mut)}',
    '.gs-swb{display:flex;align-items:center;background:none;border:0;padding:4px;color:var(--mut)}',
    '.gs-track{position:relative;width:30px;height:14px;margin-right:8px;border-radius:7px;background:#9aa0a6}',
    '.gs-track:after{content:"";position:absolute;top:-2px;left:0;width:18px;height:18px;border-radius:50%;background:#fff;box-shadow:0 1px 3px rgba(0,0,0,.4);transition:left .15s}',
    '[aria-checked=true]>.gs-track{background:#8ab4f8}[aria-checked=true]>.gs-track:after{left:14px;background:#4285f4}',
    '.gs-head{display:flex;align-items:center;gap:30px;padding:20px 24px 0}.gs-head .gs-top{padding:0;margin-left:auto}',
    '.gs-tabs{display:flex;margin-top:8px;padding-left:164px;border-bottom:1px solid var(--line)}',
    '.gs-tab{height:46px;padding:0 16px;margin-bottom:-1px;background:none;border:0;border-bottom:3px solid transparent;color:var(--mut)}',
    '.gs-tab[aria-selected=true]{color:var(--acc);border-bottom-color:var(--acc)}.gs-tab:hover{color:var(--hi)}',
    '.gs-body{padding:0 16px 40px 180px}.gs-stats{margin:18px 0 4px;color:var(--mut)}',
    '.gs-eng{margin:0 0 22px;font-size:15px;color:var(--mut)}.gs-bad,.gs-fail{color:var(--bad)}',
    '.gs-r{width:652px;max-width:100%;margin:0 0 28px}.gs-src{display:flex;align-items:center;gap:12px;min-height:26px;margin-bottom:6px;overflow:hidden}',
    '.gs-av{display:flex;align-items:center;justify-content:center;flex:none;width:26px;height:26px;border-radius:50%;background:var(--av);font-size:16px}',
    '.gs-sitew{display:flex;flex-direction:column;min-width:0}.gs-site{font-size:17.5px;line-height:20px;color:var(--hi)}',
    '.gs-site,.gs-crumb{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.gs-crumb{font-size:15px;line-height:18px;color:var(--fg)}',
    '.gs-title{display:block;margin-bottom:3px;font-size:25px;line-height:1.3;color:var(--lk);text-decoration:none;word-break:break-word}',
    'a.gs-title:hover{text-decoration:underline}a.gs-title:visited{color:var(--vl)}.gs-title-t{color:var(--hi)}',
    '.gs-snip{margin:0;line-height:1.58;color:var(--fg)}.gs-note{margin-top:4px;font-size:15px;color:var(--mut)}',
    '.gs-copy{margin:4px 8px 0 0;padding:2px 10px;background:var(--sf);border:1px solid var(--bd2);border-radius:4px;font-size:15px}',
    '.gs-empty p{margin:0 0 12px;line-height:1.58}',
    '.gs-banner{width:100%;max-width:560px;max-height:230px;margin:0 0 22px;display:flex;justify-content:center;overflow:hidden;transition:max-height .6s cubic-bezier(.2,.8,.2,1),opacity .4s,margin .6s,transform .6s}',
    '.gs-banner img{display:block;width:100%;height:auto;border-radius:18px;user-select:none;-webkit-user-drag:none}.gs-banner .gs-logo{margin:0}',
    '.gs-typing .gs-banner{max-height:0;opacity:0;margin:0;transform:translateY(-16px) scale(.96);pointer-events:none}',
    '@keyframes gs-in{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}@keyframes gs-down{from{opacity:0;transform:translateY(-12px)}to{opacity:1;transform:none}}',
    '.gs-home .gs-banner{animation:gs-in .9s cubic-bezier(.2,.8,.2,1) both}.gs-home .gs-form{animation:gs-in .8s .15s cubic-bezier(.2,.8,.2,1) both}.gs-home .gs-btns{animation:gs-in .8s .3s both}',
    '.gs-fresh .gs-head{animation:gs-down .45s cubic-bezier(.2,.8,.2,1) both}.gs-fresh-r .gs-r{animation:gs-in .5s cubic-bezier(.2,.8,.2,1) both}',
    '.gs-fresh-r .gs-r:nth-child(2){animation-delay:.05s}.gs-fresh-r .gs-r:nth-child(3){animation-delay:.1s}.gs-fresh-r .gs-r:nth-child(4){animation-delay:.15s}.gs-fresh-r .gs-r:nth-child(n+5){animation-delay:.2s}',
    '.gs-pill:focus-within{box-shadow:0 1px 8px var(--sh),0 0 0 1px rgba(138,180,248,.25)}.gs-btn{transition:box-shadow .15s,border-color .15s}',
    '@media (prefers-reduced-motion:reduce){.gs *{animation:none!important;transition:none!important}}',
    '@media(max-width:900px){.gs-tabs{padding-left:8px}.gs-body{padding-left:16px}.gs-head{flex-wrap:wrap;gap:12px 16px;padding:16px 16px 0}.gs-foot{padding:12px 16px}}',
    '@media(prefers-reduced-motion:reduce){.gs *,.gs *:after{transition:none!important;animation:none!important}}'
  ].join('\n');

  function lsGet(k) { try { return window.localStorage.getItem(k); } catch (e) { return null; } }
  function lsSet(k, v) { try { window.localStorage.setItem(k, v); } catch (e) { /* private mode */ } }
  function h(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function add(p) { for (var i = 1; i < arguments.length; i++) if (arguments[i]) p.appendChild(arguments[i]); return p; }
  function btn(cls, text, type, fid) {
    var b = h('button', cls, text);
    b.setAttribute('type', type || 'button');
    if (fid) b.setAttribute('data-f', fid);
    return b;
  }
  function icon(d) {
    var s = document.createElementNS(SVGNS, 'svg'), p = document.createElementNS(SVGNS, 'path');
    s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('class', 'gs-ico'); s.setAttribute('aria-hidden', 'true');
    p.setAttribute('d', d);
    return add(s, p);
  }
  function hash(s) { var n = 0; for (var i = 0; i < s.length; i++) n += s.charCodeAt(i); return n % 6; }
  function dec(s) { try { return decodeURIComponent(s); } catch (e) { return s; } }
  function parse(u) {
    var m = /^([a-z][a-z0-9+.-]*):\/\/([^\/?#]*)([^?#]*)/i.exec(u || '');
    if (!m) return { host: u || '', crumb: u || '' };
    var parts = m[3].split('/').filter(Boolean).map(dec);
    return { host: m[2].replace(/^www\./i, ''), crumb: [m[1] + '://' + m[2]].concat(parts).join(' › ') };
  }
  function css() {
    if (document.getElementById('mgomni-css')) return;
    var s = h('style'); s.id = 'mgomni-css'; s.textContent = CSS;
    document.head.appendChild(s);
  }
  function copy(text, b, label) {
    var n = window.navigator, done = function () { b.textContent = label; };
    if (n && n.clipboard && n.clipboard.writeText) { n.clipboard.writeText(text).then(done, function () {}); return; }
    var ta = h('textarea'); ta.value = text; document.body.appendChild(ta); ta.select();
    try { if (document.execCommand('copy')) done(); } catch (e) { /* no clipboard */ }
    document.body.removeChild(ta);
  }

  function create(o) {
    o = o || {};
    var lang = o.lang === 'en' ? 'en' : 'de', api = o.api || '/api/search', theme = o.theme === 'light' ? 'light' : 'dark';
    var saved = lsGet(THEME_KEY);
    if (saved === 'light' || saved === 'dark') theme = saved;
    var st = { view: 'home', q: '', draft: '', tab: 'all', data: null, err: '', loading: false, secs: 0, menu: false };
    var seq = 0, refs = {};
    var box = h('div', 'gs'), live = h('div', 'gs-sr'), main = h('div', 'gs-main');
    live.setAttribute('role', 'status'); live.setAttribute('aria-live', 'polite');
    box.setAttribute('role', 'region'); box.setAttribute('aria-label', 'Omnisearchy');
    add(box, live, main);
    css();

    function t(k) {
      var v = STR[lang][k];
      return typeof v === 'function' ? v.apply(null, Array.prototype.slice.call(arguments, 1)) : v;
    }
    function hashQ() {
      var m = /^#q=(.*)$/.exec(window.location.hash || '');
      return m ? dec(m[1]) : '';
    }
    function setHash(q) {
      var loc = window.location, url = q ? '#q=' + encodeURIComponent(q) : (loc.pathname || '') + (loc.search || '');
      if (q ? loc.hash === url : !loc.hash) return;
      try { window.history.pushState(null, '', url); } catch (e) { if (q) loc.hash = url; }
    }
    function filtered() {
      var l = (st.data && st.data.results) || [];
      if (st.tab === 'onion') return l.filter(function (r) { return r.onion; });
      if (st.tab === 'wiki') return l.filter(function (r) { return (r.engines || []).some(function (e) { return /wikipedia/i.test(e); }); });
      return l;
    }
    function linkable(r) { return !r.onion && /^https?:\/\//i.test(r.url || ''); }
    function firstLink() {
      var l = (st.data && st.data.results) || [];
      for (var i = 0; i < l.length; i++) if (linkable(l[i])) return l[i];
      return null;
    }

    function search(q, push) {
      q = String(q || '').replace(/^\s+|\s+$/g, '');
      if (!q) return Promise.resolve();
      var id = ++seq, t0 = Date.now(), p;
      st.q = st.draft = q; st.view = 'res'; st.tab = 'all'; st.err = ''; st.data = null; st.loading = true; st.menu = false;
      if (push !== false) setHash(q);
      render();
      try { p = window.fetch(api + '?q=' + encodeURIComponent(q)); } catch (e) { p = Promise.reject(e); }
      return Promise.resolve(p).then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      }).then(function (d) {
        if (id !== seq) return;
        st.data = d || {}; st.secs = (Date.now() - t0) / 1000; st.loading = false; render();
      }, function (e) {
        if (id !== seq) return;
        st.err = String((e && e.message) || e); st.loading = false; render();
      });
    }
    function goHome() {
      seq++;
      st.view = 'home'; st.q = st.draft = ''; st.data = null; st.err = ''; st.loading = false; st.menu = false;
      setHash(''); render();
    }
    function openFirst() {
      var r = firstLink();
      if (r) window.open(r.url, '_blank', 'noopener,noreferrer');
    }
    function lucky(v) {
      v = String(v || '').replace(/^\s+|\s+$/g, '');
      if (!v) return;
      if (st.q === v && st.data) { openFirst(); return; }
      search(v).then(function () { if (st.q === v) openFirst(); });
    }
    function setTheme(m) { theme = m; lsSet(THEME_KEY, m); render(); }
    function onNav() {
      var q = hashQ();
      if (q) { if (q !== st.q) search(q, false); } else if (st.view === 'res') goHome();
    }

    function logo(tag) {
      var e = h(tag, 'gs-logo'), w = t('brand');
      for (var i = 0; i < w.length; i++) e.appendChild(h('span', 'gs-l' + (i % 6), w.charAt(i)));
      return e;
    }
    function banner() {   /* the ChatGPT banner (o.banner); the coloured wordmark takes its place when the image is missing or fails */
      var w = h('div', 'gs-banner');
      if (!banner.url) return add(w, logo('h1'));
      var im = h('img'); im.setAttribute('alt', t('brand')); im.setAttribute('draggable', 'false'); im.setAttribute('src', banner.url);
      im.addEventListener('error', function () { banner.url = ''; w.textContent = ''; w.appendChild(logo('h1')); });
      return add(w, im);
    }
    banner.url = o.banner === undefined ? '/ui-assets/omnisearchy-banner.png' : o.banner;
    function form(full) {
      var f = h('form', 'gs-form'), pill = h('div', 'gs-pill'), inp = h('input'), x = btn('gs-x', null, 'button', 'x');
      f.setAttribute('role', 'search');
      inp.setAttribute('data-f', 'in'); inp.setAttribute('aria-label', t('box')); inp.setAttribute('autocomplete', 'off');
      inp.setAttribute('spellcheck', 'false'); inp.value = st.draft;
      x.setAttribute('aria-label', t('clear')); x.appendChild(icon(P_CLEAR));
      function sync() {
        st.draft = inp.value; x.className = 'gs-x' + (inp.value ? '' : ' gs-hide');
        if (st.view === 'home' && box.classList) box.classList.toggle('gs-typing', !!inp.value);   /* the banner fades away while he types */
      }
      sync();
      inp.addEventListener('input', sync);
      inp.addEventListener('keydown', function (e) {
        if (e.isComposing) return;
        if (e.key === 'Enter') { e.preventDefault(); search(inp.value); }
        else if (e.key === 'Escape') { e.preventDefault(); inp.value = ''; sync(); }
      });
      x.addEventListener('click', function () { inp.value = ''; sync(); inp.focus(); });
      f.addEventListener('submit', function (e) { e.preventDefault(); search(inp.value); });
      add(pill, icon(P_SEARCH), inp, x);
      add(f, pill);
      if (full) {
        var lk = btn('gs-btn', t('lucky'), 'button', 'lucky');
        lk.addEventListener('click', function () { lucky(inp.value); });
        add(f, add(h('div', 'gs-btns'), btn('gs-btn', t('go'), 'submit', 'go'), lk));
      }
      refs.input = inp;
      return f;
    }
    function pressed(b, on) { b.setAttribute('aria-pressed', on ? 'true' : 'false'); return b; }
    function menu() {
      var m = h('div', 'gs-menu'), r1 = h('div', 'gs-row'), r2 = h('div', 'gs-row');
      m.setAttribute('role', 'group'); m.setAttribute('aria-label', t('settings'));
      function item(row, text, fid, on, fn) {
        var b = pressed(btn('', text, 'button', fid), on);
        b.addEventListener('click', fn);
        row.appendChild(b);
      }
      item(r1, t('light'), 'm-l', theme === 'light', function () { setTheme('light'); });
      item(r1, t('dark'), 'm-d', theme === 'dark', function () { setTheme('dark'); });
      item(r2, 'Deutsch', 'm-de', lang === 'de', function () { lang = 'de'; render(); });
      item(r2, 'English', 'm-en', lang === 'en', function () { lang = 'en'; render(); });
      return add(m, h('b', null, t('theme')), r1, h('b', null, t('language')), r2);
    }
    function top() {
      var d = h('div', 'gs-top'), th = btn('gs-link', theme === 'dark' ? t('light') : t('dark'), 'button', 'th');
      var se = btn('gs-link', t('settings'), 'button', 'se');
      th.addEventListener('click', function () { setTheme(theme === 'dark' ? 'light' : 'dark'); });
      se.setAttribute('aria-expanded', st.menu ? 'true' : 'false');
      se.addEventListener('click', function () { st.menu = !st.menu; render(); });
      return add(d, th, se, st.menu ? menu() : null);
    }
    function foot() {
      var f = h('footer', 'gs-foot'), sw = btn('gs-swb', null, 'button', 'sw');
      sw.setAttribute('role', 'switch'); sw.setAttribute('aria-checked', theme === 'dark' ? 'true' : 'false');
      sw.addEventListener('click', function () { setTheme(theme === 'dark' ? 'light' : 'dark'); });
      add(sw, h('span', 'gs-track'), h('span', null, t('darkSw')));
      return add(f, h('span', null, t('foot')), sw);
    }
    function tabs() {
      var n = h('div', 'gs-tabs');
      n.setAttribute('role', 'tablist');
      [['all', 'all'], ['wiki', 'wiki'], ['onion', 'onion']].forEach(function (k) {
        var b = btn('gs-tab', t(k[1]), 'button', 't-' + k[0]);
        b.setAttribute('role', 'tab'); b.setAttribute('aria-selected', st.tab === k[0] ? 'true' : 'false');
        b.addEventListener('click', function () { st.tab = k[0]; render(); });
        n.appendChild(b);
      });
      return n;
    }
    function engLine(d) {
      var names = Object.keys(d.engines || {}), line = h('p', 'gs-eng');
      names.forEach(function (n, i) {
        var e = d.engines[n] || {}, last = i === names.length - 1;
        var txt = e.ok ? n + ' ✓ ' + (e.n || 0) : n + ' ✗ ' + (e.error || t('err'));
        line.appendChild(h('span', e.ok ? 'gs-ok' : 'gs-bad', txt + (last ? '' : ', ')));
      });
      if (d.bridge_error) line.appendChild(h('span', 'gs-bad', (names.length ? ' · ' : '') + 'bridge ✗ ' + d.bridge_error));
      return names.length || d.bridge_error ? line : null;
    }
    function result(r) {
      var p = parse(r.url), el = h('div', 'gs-r'), src = h('div', 'gs-src'), wrap = h('div', 'gs-sitew'), ttl, n = (r.engines || []).length;
      var av = h('span', 'gs-av gs-l' + hash(p.host), (p.host.charAt(0) || '?').toUpperCase());
      av.setAttribute('aria-hidden', 'true');
      add(wrap, h('span', 'gs-site', p.host), h('span', 'gs-crumb', p.crumb));
      add(src, av, wrap);
      if (linkable(r)) {
        ttl = h('a', 'gs-title', r.title || r.url);
        ttl.setAttribute('href', r.url); ttl.setAttribute('target', '_blank'); ttl.setAttribute('rel', 'noopener noreferrer');
      } else ttl = h('div', 'gs-title gs-title-t', r.title || r.url);
      add(el, src, ttl);
      if (r.snippet) el.appendChild(h('p', 'gs-snip', r.snippet));
      if (!linkable(r)) {
        var c = btn('gs-copy', t('copy'), 'button');
        c.addEventListener('click', function () { copy(r.url, c, t('copied')); });
        add(el, c, r.onion ? h('span', 'gs-note', t('tor')) : null);
      }
      if (n > 1) el.appendChild(h('div', 'gs-note', t('from', n)));
      return el;
    }
    function body() {
      var b = h('div', 'gs-body');
      if (st.loading) return add(b, h('p', 'gs-stats', t('searching')));
      if (st.err) return add(b, h('p', 'gs-fail', t('failed') + ': ' + st.err));
      var list = filtered(), col = h('div', 'gs-col');
      add(b, h('p', 'gs-stats', t('stats', list.length, st.secs)), engLine(st.data || {}));
      if (!list.length) add(col, add(h('div', 'gs-empty'), h('p', null, t('none')), h('p', null, t('hint'))));
      list.forEach(function (r) { col.appendChild(result(r)); });
      return add(b, col);
    }

    function render() {
      var a = document.activeElement, fid = a && a.getAttribute && main.contains && main.contains(a) ? a.getAttribute('data-f') : null;
      var res = st.view === 'res';
      box.className = 'gs gs-' + theme + (res ? ' gs-res' : ' gs-home' + (st.draft ? ' gs-typing' : '')) + (st.fresh ? ' gs-fresh' + (st.fresh === 'r' ? '-r' : '') : '');
      if (st.fresh === 'h') box.className += ' gs-fresh'; st.fresh = '';
      box.setAttribute('lang', lang);
      main.textContent = '';
      if (res) {
        var lg = logo('button');
        lg.setAttribute('data-f', 'logo'); lg.setAttribute('type', 'button'); lg.setAttribute('aria-label', t('brand') + ' – ' + t('home'));
        lg.addEventListener('click', goHome);
        add(main, add(h('header', 'gs-head'), lg, form(false), top()), tabs(), body());
      } else {
        add(main, top(), add(h('div', 'gs-center'), banner(), form(true)), foot());
      }
      live.textContent = !res ? '' : st.loading ? t('searching') : st.err ? t('failed') + ': ' + st.err : t('stats', filtered().length, st.secs);
      var el = fid && box.querySelector('[data-f="' + fid + '"]');
      if (el) el.focus();
    }

    function start() {
      window.addEventListener('popstate', onNav);
      window.addEventListener('hashchange', onNav);
      document.addEventListener('keydown', function (e) {
        if (!box.parentNode || box.offsetParent === null) return;
        if (e.key === 'Escape' && st.menu) { st.menu = false; render(); return; }
        var tg = e.target || {}, tn = String(tg.tagName || '').toUpperCase();
        if (e.key === '/' && !e.ctrlKey && !e.metaKey && !e.altKey && tn !== 'INPUT' && tn !== 'TEXTAREA' && tn !== 'SELECT' && !tg.isContentEditable) {
          e.preventDefault(); refs.input.focus();
        }
      });
      var q = hashQ();
      if (q) search(q, false);
    }

    render();
    return { root: box, start: start };
  }

  var api = {
    build: function (o) { return create(o).root; },
    mount: function (container, o) {
      var inst = create(o);
      container.appendChild(inst.root);
      inst.start();
      return inst.root;
    }
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (typeof window !== 'undefined') window.MGOmni = api;
})(this);
