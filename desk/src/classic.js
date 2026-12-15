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
