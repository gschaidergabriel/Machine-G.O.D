/* BREAKOUT-Skin, Skript: deutsche Oberflaeche + Wortliste in den klassischen Ansichten.
   Texte werden exakt (getrimmt) oder per Satzmuster ersetzt; die Wortregeln (Reflexion/Loop/Probelauf) gelten nur im Stream-Bereich. */
(function () {
  'use strict';
  var V = window.MGVocab; if (!V) return;
  var lang = 'de'; try { lang = localStorage.getItem('mgdesk.lang') === 'en' ? 'en' : 'de'; } catch (e) { /* Speicher gesperrt */ }
  document.documentElement.setAttribute('data-mgskin', lang);
  var ATTRS = ['placeholder', 'title', 'aria-label'];
  function inScope(n) { var e = n.nodeType === 1 ? n : n.parentElement; try { return !!(e && e.closest(V.SCOPE)); } catch (x) { return false; } }
  function conv(text, scoped) {
    var s = text;
    if (lang === 'de') { var d = V.de(s); if (d != null) return d; }
    return scoped ? V.rewrite(s, lang) : s;
  }
  function fixText(n) {
    var o = n.nodeValue; if (!o || !o.trim()) return;
    var p = n.parentElement; if (p && /^(SCRIPT|STYLE|TEXTAREA|CODE|PRE)$/.test(p.tagName)) return;
    if (p && p.closest && p.closest('.term-out,.msg,.bub .stream-text,[data-raw]') && !inScope(n)) return;
    var r = conv(o, inScope(n)); if (r !== o) n.nodeValue = r;
    if (lang === 'en' && p && p.matches && p.matches('.tab[data-t="stream"]') && o.trim() === 'Stream') n.nodeValue = 'Loop';
  }
  function fixEl(e) {
    ATTRS.forEach(function (a) { var o = e.getAttribute && e.getAttribute(a); if (o) { var r = conv(o, inScope(e)); if (r !== o) e.setAttribute(a, r); } });
  }
  function walk(root) {
    if (root.nodeType === 3) return fixText(root);
    if (root.nodeType !== 1) return;
    fixEl(root);
    var w = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, null), n;
    while ((n = w.nextNode())) { if (n.nodeType === 3) fixText(n); else fixEl(n); }
  }
  var queue = [], raf = 0;
  function flush() { raf = 0; var q = queue; queue = []; q.forEach(walk); }
  function push(n) { queue.push(n); if (!raf) raf = requestAnimationFrame(flush); }
  function start() {
    walk(document.body);
    new MutationObserver(function (ms) {
      ms.forEach(function (m) {
        if (m.type === 'childList') m.addedNodes.forEach(push);
        else if (m.type === 'characterData') push(m.target);
        else if (m.type === 'attributes') push(m.target);
      });
    }).observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS });
  }
  if (document.body) start(); else document.addEventListener('DOMContentLoaded', start);
})();

/* Modulmodus: /classic/#mod=studio|android blendet die klassische Huelle aus und zeigt nur die Seite (Bildstudio = KI-Photoshop, Android-Werkbank). */
(function () {
  'use strict';
  var m = /[#&]mod=(studio|android|chrome)\b/.exec(location.hash); if (!m) return;
  var mod = m[1], de = document.documentElement; de.classList.add('mgmod', 'mgmod-' + mod);
  function when(cond, fn, n) { if (cond()) return fn(); if ((n || 0) > 300) return; setTimeout(function () { when(cond, fn, (n || 0) + 1); }, 100); }
  if (mod === 'studio') {
    when(function () { return window.mgdStudio && document.body; }, function () {
      window.mgdStudio.open();
      var root = document.querySelector('.mgs-overlay');   // Esc/Schliessen darf die Seite nicht leer lassen
      if (root) new MutationObserver(function () { if (root.classList.contains('mgs-hidden')) { root.classList.remove('mgs-hidden'); } }).observe(root, { attributes: true, attributeFilter: ['class'] });
    });
  } else if (mod === 'chrome') {   // Machine Gods eigener Chrome (Live-Ansicht + URL-Leiste) als Vollseite
    when(function () { return document.querySelector('.tab[data-t="chrome"]'); }, function () { document.querySelector('.tab[data-t="chrome"]').click(); });
  } else {
    ['android.css', 'android_phone.css'].forEach(function (f) { var c = document.createElement('link'); c.rel = 'stylesheet'; c.href = '/skin/' + f; document.head.appendChild(c); });
    var s = document.createElement('script'); s.src = '/skin/android_phone.js';   // zuerst das 3D-Handy, dann die Seite (sie erkennt es an window.mgdPhone3D)
    s.onload = s.onerror = function () { var a = document.createElement('script'); a.src = '/skin/android.js'; document.head.appendChild(a); };
    document.head.appendChild(s);
    when(function () { return window.mgdAndroid && document.getElementById('panes'); }, function () { window.mgdAndroid.open(); });
  }
})();
