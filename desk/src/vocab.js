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
