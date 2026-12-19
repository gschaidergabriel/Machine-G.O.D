/* Dreams helpers for the desk (vanilla ES5, no DOM): window.MGDreams = { quote, statusLine, payload }. Spec: docs/dreams/SPEC.md. */
(function (root) {
  'use strict';
  var LBL = { de: { day: 'Tagtraum', night: 'Nachttraum', refl: 'Reflexion' }, en: { day: 'Day-dream', night: 'Night-dream', refl: 'Reflection' } };
  function two(n) { return (n < 10 ? '0' : '') + n; }
  function stamp(ts) { var d = new Date((ts || 0) * 1000); return two(d.getDate()) + '.' + two(d.getMonth() + 1) + '. ' + two(d.getHours()) + ':' + two(d.getMinutes()); }
  /* the text a new session starts with: one header line, then the dream as a markdown quote */
  function quote(it, lang) {
    var l = LBL[lang] || LBL.de, head = '[' + (l[it.kind] || l.refl) + ' · ' + stamp(it.ts) + (it.title ? ' · „' + it.title + '“' : '') + ']';
    var body = String(it.text || '').split('\n').map(function (x) { return '> ' + x; });
    var refl = it.phases && Array.isArray(it.phases.reflections) ? it.phases.reflections : [];
    refl.forEach(function (x) { body.push('> – ' + String(x)); });
    return head + '\n' + body.join('\n');
  }
  function statusLine(st, t) {
    var s = st.settings || {}, n = st.counts || {};
    var a = s.sleep === false ? t('dr_sleepoff') : st.asleep ? t('dr_asleep', s.wake || '?') : t('dr_awake', s.bedtime || '?');
    return a + ' · ☀ ' + (n.day || 0) + ' · ☾ ' + (n.night || 0);
  }
  /* settings patch + the browser's time zone, so the guest computes the owner's local bedtime */
  function payload(patch, now) {
    var o = {}, k;
    for (k in patch) if (Object.prototype.hasOwnProperty.call(patch, k)) o[k] = patch[k];
    try { var z = Intl.DateTimeFormat().resolvedOptions().timeZone; if (z) o.tz = z; } catch (e) { /* old engine: offset only */ }
    o.tz_offset_min = -(now || new Date()).getTimezoneOffset();
    return o;
  }
  var api = { quote: quote, statusLine: statusLine, payload: payload };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.MGDreams = api;
})(this);
