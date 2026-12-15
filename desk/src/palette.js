/* Machine God Desk: command palette + small pure helpers (fuzzy ranking, banner timer, status, shortcut mapping).
   Pure parts are exported with module.exports for node tests; in the browser everything is window.MGPalette. */
(function () {
  'use strict';

  function norm(s) { return String(s == null ? '' : s).toLowerCase(); }

  /* ---------- fuzzy scoring ---------- */
  // tiers: exact 1000 > prefix ~800 > word prefix ~600 > substring ~400 > subsequence 100..350 ; -1 = no match
  function scoreOne(q, text) {
    if (!q) return 0;
    if (!text) return -1;
    if (text === q) return 1000;
    if (text.indexOf(q) === 0) return 800 - Math.min(text.length - q.length, 100) * 0.5;
    var wi = -1, re = /[\s\-_\/.:]/g, m;
    while ((m = re.exec(text))) { if (text.indexOf(q, m.index + 1) === m.index + 1) { wi = m.index + 1; break; } }
    if (wi >= 0) return 600 - wi * 0.5;
    var si = text.indexOf(q);
    if (si >= 0) return 400 - Math.min(si, 100) * 0.5;
    var pos = -1, prev = -2, run = 0, sc = 0;
    for (var i = 0; i < q.length; i++) {
      var idx = text.indexOf(q.charAt(i), pos + 1);
      if (idx < 0) return -1;
      if (idx === prev + 1) { run++; sc += 5 + run * 2; } else { run = 0; sc += 1; }
      if (idx === 0 || /[\s\-_\/.:]/.test(text.charAt(idx - 1))) sc += 6;
      if (prev >= 0) sc -= Math.min(idx - prev - 1, 10) * 0.5;
      prev = idx; pos = idx;
    }
    return 100 + Math.max(0, Math.min(sc, 250));
  }
  // multi-word queries: every word must match (AND), score = average
  function scoreText(query, text) {
    var terms = norm(query).trim().split(/\s+/).filter(Boolean);
    if (!terms.length) return 0;
    var t = norm(text), sum = 0;
    for (var i = 0; i < terms.length; i++) { var s = scoreOne(terms[i], t); if (s < 0) return -1; sum += s; }
    return sum / terms.length;
  }

  var RECENT_BOOST = 60;
  // items: {id,label,keywords?,boost?}; recent: array of ids, newest first. Returns matching items, best first (stable).
  function rank(query, items, recent) {
    recent = recent || [];
    var q = norm(query).trim(), out = [];
    for (var i = 0; i < items.length; i++) {
      var it = items[i], s;
      if (!q) s = 0;
      else {
        var a = scoreText(q, it.label), b = it.keywords ? scoreText(q, it.keywords) * 0.7 : -1;
        s = Math.max(a, b);
        if (s < 0) continue;
      }
      var r = recent.indexOf(it.id);
      if (r >= 0) s += RECENT_BOOST * (1 - r / Math.max(recent.length, 1)) + (q ? 0 : 100);
      s += it.boost || 0;
      out.push({ it: it, s: s, i: i });
    }
    out.sort(function (x, y) { return y.s - x.s || x.i - y.i; });
    return out.map(function (o) { return o.it; });
  }

  /* ---------- banner timer: expanded -> collapsed after ms at the latest or on first message; re-expand only by click ---------- */
  function createBannerTimer(o) {
    o = o || {};
    var ms = o.ms || 30000, setT = o.setTimeout || setTimeout, clrT = o.clearTimeout || clearTimeout;
    var onChange = o.onChange || function () {}, state = 'expanded', tm = null;
    function disarm() { if (tm != null) { clrT(tm); tm = null; } }
    function arm() { disarm(); tm = setT(function () { tm = null; set('collapsed', 'timer'); }, ms); }
    function set(s, why) { if (state === s) return; state = s; onChange(s, why); }
    return {
      state: function () { return state; },
      armed: function () { return tm != null; },
      start: function () { if (state === 'expanded') arm(); },
      userMessage: function () { disarm(); set('collapsed', 'message'); },
      toggle: function () { if (state === 'collapsed') { set('expanded', 'click'); arm(); } else { disarm(); set('collapsed', 'click'); } }
    };
  }

  /* ---------- status chip kind ---------- */
  // o: {auth: null|{error}|{effective,omnibrain_ok}, busy: bool, fails: int}  ->  'conn' | 'online' | 'think' | 'offline'
  function statusKind(o) {
    var a = o.auth;
    if (!a) return o.busy ? 'think' : 'conn';
    if (a.error) return 'offline';
    if (a.effective === 'omni' && a.omnibrain_ok === false) return 'offline';
    if ((o.fails || 0) >= 2) return 'offline';
    return o.busy ? 'think' : 'online';
  }

  /* ---------- global shortcut mapping (pure). e: {key,code,ctrlKey,metaKey,altKey,shiftKey}; typing: focus is in a text field ---------- */
  function matchShortcut(e, typing) {
    var ctrl = !!(e.ctrlKey || e.metaKey), k = norm(e.key);
    if (ctrl && !e.altKey) {
      if (k === 'k') return 'palette';
      if (k === 'b') return 'rail-pin';
      if (k === 'j') return 'drawer';
      if (k === 'n') return 'new';
      if (k === 'enter') return 'send';
      return null;
    }
    if (e.altKey && !ctrl) {
      var m = /^Digit([1-7])$/.exec(e.code || '');
      if (m) return 'rail:' + m[1];
      return null;
    }
    if (e.key === 'Escape') return 'escape';
    if (typing) return null;
    if (e.key === '/') return 'focus-composer';
    if (e.key === '?') return 'sheet';
    return null;
  }

  /* ---------- palette UI ---------- */
  var RKEY = 'mgdesk.recent';
  function getRecent() { try { var r = JSON.parse(localStorage.getItem(RKEY) || '[]'); return Array.isArray(r) ? r.slice(0, 8) : []; } catch (e) { return []; } }
  function pushRecent(id) { try { var r = getRecent().filter(function (x) { return x !== id; }); r.unshift(id); localStorage.setItem(RKEY, JSON.stringify(r.slice(0, 8))); } catch (e) { /* storage off */ } }

  // o: {getItems(query)->[{id,label,hint?,tag?,kbd?,keywords?,boost?,run()}], t(key), icon(name)->Element}
  function mount(o) {
    var doc = document, open = false, items = [], sel = 0, lastFocus = null;
    function el(tag, cls, txt) { var e = doc.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }
    var ov = el('div', 'pal-ov'); ov.hidden = true;
    var box = el('div', 'pal'); box.setAttribute('role', 'dialog'); box.setAttribute('aria-modal', 'true'); box.setAttribute('aria-label', o.t('pal_title'));
    var head = el('div', 'pal-h');
    var ic = o.icon ? o.icon('search') : null; if (ic) head.appendChild(ic);
    var input = el('input', 'pal-in'); input.type = 'text'; input.autocomplete = 'off'; input.spellcheck = false;
    input.setAttribute('role', 'combobox'); input.setAttribute('aria-expanded', 'true'); input.setAttribute('aria-controls', 'pal-list'); input.setAttribute('aria-autocomplete', 'list');
    head.appendChild(input); head.appendChild(el('kbd', null, 'Esc'));
    var list = el('div', 'pal-list'); list.id = 'pal-list'; list.setAttribute('role', 'listbox');
    var foot = el('div', 'pal-f');
    box.appendChild(head); box.appendChild(list); box.appendChild(foot); ov.appendChild(box); doc.body.appendChild(ov);

    function render() {
      var q = input.value;
      items = rank(q, o.getItems(q), getRecent()).slice(0, 40);
      if (sel >= items.length) sel = Math.max(0, items.length - 1);
      list.textContent = '';
      if (!items.length) { list.appendChild(el('div', 'pal-empty', o.t('pal_empty'))); input.removeAttribute('aria-activedescendant'); }
      var recent = getRecent();
      items.forEach(function (it, i) {
        var r = el('div', 'pal-i' + (i === sel ? ' on' : '')); r.id = 'pal-o' + i; r.setAttribute('role', 'option'); r.setAttribute('aria-selected', i === sel ? 'true' : 'false');
        var main = el('span', 'pal-l'); main.appendChild(el('span', 'pal-t', it.label));
        if (it.hint) main.appendChild(el('span', 'pal-s', it.hint));
        r.appendChild(main);
        if (!q.trim() && recent.indexOf(it.id) >= 0) r.appendChild(el('span', 'pal-tag rec', o.t('pal_recent')));
        else if (it.tag) r.appendChild(el('span', 'pal-tag', it.tag));
        if (it.kbd) r.appendChild(el('kbd', null, it.kbd));
        r.onmouseenter = function () { if (sel !== i) { sel = i; mark(); } };
        r.onclick = function () { run(i); };
        list.appendChild(r);
      });
      if (items.length) input.setAttribute('aria-activedescendant', 'pal-o' + sel);
      foot.textContent = o.t('pal_foot');
    }
    function mark() {
      Array.prototype.forEach.call(list.children, function (c, i) { var on = i === sel; c.classList.toggle('on', on); c.setAttribute('aria-selected', on ? 'true' : 'false'); });
      input.setAttribute('aria-activedescendant', 'pal-o' + sel);
      var c = list.children[sel]; if (c && c.scrollIntoView) c.scrollIntoView({ block: 'nearest' });
    }
    function run(i) { var it = items[i]; if (!it) return; close(true); pushRecent(it.id); try { it.run(); } catch (e) { /* action failed: palette must not break */ } }
    function openP(prefill) {
      if (open) return; open = true; lastFocus = doc.activeElement;
      input.placeholder = o.t('pal_ph'); input.value = prefill || ''; sel = 0; ov.hidden = false; render();
      requestAnimationFrame(function () { ov.classList.add('show'); }); input.focus();
    }
    function close(noRestore) {
      if (!open) return; open = false; ov.classList.remove('show'); ov.hidden = true;
      if (!noRestore && lastFocus && lastFocus.focus) { try { lastFocus.focus(); } catch (e) { /* gone */ } }
    }
    input.addEventListener('input', function () { sel = 0; render(); });
    input.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown') { e.preventDefault(); if (items.length) { sel = (sel + 1) % items.length; mark(); } }
      else if (e.key === 'ArrowUp') { e.preventDefault(); if (items.length) { sel = (sel - 1 + items.length) % items.length; mark(); } }
      else if (e.key === 'Home') { e.preventDefault(); sel = 0; mark(); }
      else if (e.key === 'End') { e.preventDefault(); sel = Math.max(0, items.length - 1); mark(); }
      else if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); run(sel); }
      else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
      else if (e.key === 'Tab') { e.preventDefault(); }
    });
    ov.addEventListener('mousedown', function (e) { if (e.target === ov) close(); });
    return { open: openP, close: close, isOpen: function () { return open; }, refresh: function () { if (open) render(); } };
  }

  var api = { scoreText: scoreText, rank: rank, createBannerTimer: createBannerTimer, statusKind: statusKind, matchShortcut: matchShortcut, mount: mount };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (typeof window !== 'undefined') window.MGPalette = api;
})();
