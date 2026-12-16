/* Wortliste der Oberflaeche (Gabriel 2026-12-15): Bewusstseinsstrom -> "Loop", Gedanke -> "Reflexion",
   selbstsimulierte Verhaltensschleifen -> "Probelauf" (dritter Begriff ist eine Annahme, hier aendern).
   Gilt nur fuer Oberflaechentexte der Stream-Ansicht, nie fuer Chat- oder Nutzertext. */
(function (root) {
  'use strict';
  var TERMS = {
    de: { loop: 'Loop', reflection: 'Reflexion', reflections: 'Reflexionen', rehearsal: 'Probelauf', rehearsals: 'Probeläufe' },
    en: { loop: 'Loop', reflection: 'Reflection', reflections: 'Reflections', rehearsal: 'Rehearsal', rehearsals: 'Rehearsals' }
  };
  // Reihenfolge zaehlt: laengere Wendungen zuerst
  var RULES = [
    [/self[- ]simulated\s+behaviou?ral\s+loops?/gi, 'rehearsal', 0],
    [/selbst[- ]?simulierte[nrs]?\s+verhaltens(?:schleifen?|loops?)/gi, 'rehearsal', 0],
    [/consciousness[- ]stream/gi, 'loop', 0],
    [/bewusstseins[- ]?(?:strom|stream)/gi, 'loop', 0],
    [/\bthoughts\b/gi, 'reflections', 0],
    [/\bthought\b/gi, 'reflection', 0],
    [/\bgedanken\b/gi, 'reflections', 0],
    [/\bgedanke[ns]?\b/gi, 'reflection', 0]
  ];
  // Klassische Ansichten sind englisch: deutsche Fassung der bekannten Texte (exakt, getrimmt) und Satzmuster
  var DE_EXACT = {
    'Console': 'Konsole', 'Search': 'Suche', 'Omni Brain': 'Omni-Gehirn', 'Free API': 'Freie API', 'Stream': 'Loop', 'Settings': 'Einstellungen',
    'Consciousness Stream': 'Loop', 'Consciousness stream': 'Loop', 'Pause': 'Pause', 'Resume': 'Fortsetzen', 'Show more': 'Mehr zeigen', 'Show less': 'Weniger zeigen',
    'copy': 'kopieren', 'copied': 'kopiert', 'just now': 'gerade eben', 'all': 'alle', 'unread thoughts': 'ungelesene Reflexionen',
    'filter thoughts...': 'Reflexionen filtern …', 'filter thoughts': 'Reflexionen filtern', 'thought categories': 'Kategorien der Reflexionen',
    'copy this thought': 'Diese Reflexion kopieren', 'no thought matches this filter': 'Keine Reflexion passt zum Filter',
    'no thoughts yet: the daemon thinks one thought every three minutes': 'Noch keine Reflexionen: der Daemon reflektiert alle drei Minuten einmal'
  };
  var DE_RE = [
    [/^no thoughts recorded yet \((.*)\)$/i, 'Noch keine Reflexionen aufgezeichnet ($1)'],
    [/^(\d+) min ago$/i, 'vor $1 Min.'], [/^(\d+) s ago$/i, 'vor $1 s'], [/^(\d+) llm calls?$/i, '$1 LLM-Aufrufe']
  ];
  function de(text) {
    var s = String(text), k = s.trim(), i, m;
    if (Object.prototype.hasOwnProperty.call(DE_EXACT, k)) return s.replace(k, DE_EXACT[k]);
    for (i = 0; i < DE_RE.length; i++) if (DE_RE[i][0].test(k)) return s.replace(k, k.replace(DE_RE[i][0], DE_RE[i][1]));
    return null;
  }
  var SCOPE = '#p-stream, .tab[data-t="stream"], .stream-head, .stream-filters, #p-loop';

  function caseLike(src, word, lang) {
    if (lang !== 'en' && src !== src.toUpperCase()) return word;   // deutsche Nomen bleiben gross
    if (src === src.toUpperCase() && src.length > 1) return word.toUpperCase();
    if (src.charAt(0) === src.charAt(0).toLowerCase()) return word.charAt(0).toLowerCase() + word.slice(1);
    return word;
  }
  function rewrite(text, lang) {
    if (text == null || text === '') return text;
    var terms = TERMS[lang === 'en' ? 'en' : 'de'], s = String(text), i, d;
    if (lang !== 'en' && (d = de(s)) != null) return d;
    for (i = 0; i < RULES.length; i++) s = s.replace(RULES[i][0], function (m) { return caseLike(m, terms[RULES[i][1]], lang); });
    return s;
  }
  // "Gedanken" im Deutschen ist auch Plural, "gedanke" selten; wird oben behandelt.
  function term(key, lang) { return TERMS[lang === 'en' ? 'en' : 'de'][key]; }
  var api = { rewrite: rewrite, de: de, term: term, TERMS: TERMS, SCOPE: SCOPE };
  root.MGVocab = api;
  if (typeof module !== 'undefined') module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);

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
