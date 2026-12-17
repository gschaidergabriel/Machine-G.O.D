/* Gehirn (brain) view in the Desk drawer: mood and feelings (E-PQ), the GRF organs with one readable line each,
   memory and the global workspace. Replaces the raw key/value dump of /api/gwt/status.
   Vanilla ES5, textContent only. window.MGBrain = { render, organs, feelings, traits }. Data: /api/epq, /api/grf, /api/brain, /api/gwt/status. */
(function (root) {
  'use strict';
  var STR = {
    de: { mood: 'Stimmung', feel: 'Gefühle', char: 'Charakter', org: 'Organe', mem: 'Gedächtnis', ws: 'Arbeitsraum', ago: 'vor', none: 'keine Daten', off: 'nicht erreichbar',
      tables: 'Tabellen', docs: 'RL2-Dokumente', notes: 'Notizen', mode: 'Modus', turns: 'Züge', bc: 'Sendungen', kinds: 'Ereignisarten', warn: 'Wert außer Rand', loading: 'lädt …' },
    en: { mood: 'Mood', feel: 'Feelings', char: 'Character', org: 'Organs', mem: 'Memory', ws: 'Workspace', ago: '', none: 'no data', off: 'not reachable',
      tables: 'tables', docs: 'RL2 documents', notes: 'notes', mode: 'mode', turns: 'turns', bc: 'broadcasts', kinds: 'event kinds', warn: 'value out of range', loading: 'loading …' }
  };
  var NAMES = { self_model: ['Selbstmodell', 'Self model'], valence: ['Valenz', 'Valence'], narrative: ['Erzählung', 'Narrative'], time: ['Zeitsinn', 'Time sense'],
    meta_grid: ['Metagitter', 'Meta grid'], mirror: ['Spiegel', 'Mirror'], world: ['Weltmodell', 'World model'], agenda: ['Agenda', 'Agenda'],
    interest: ['Interesse', 'Interest'], opinion: ['Meinung', 'Opinion'], counterfactual: ['Was-wäre-wenn', 'Counterfactual'], explore_boost: ['Neugier-Schub', 'Explore boost'] };
  var CSS = '.br{display:flex;flex-direction:column;gap:14px;font-size:16px}.br-sec{font:700 13.5px system-ui;letter-spacing:.1em;text-transform:uppercase;opacity:.65;margin:6px 0 -6px}' +
    '.br-card{border:1px solid var(--line,#35295a);border-radius:14px;padding:12px 14px;background:rgba(36,30,59,.55)}.br-big{font-size:22px;font-weight:650}' +
    '.br-bar{display:grid;grid-template-columns:150px 1fr 44px;gap:10px;align-items:center;margin:5px 0}.br-tr{height:8px;border-radius:99px;background:rgba(255,255,255,.08);overflow:hidden}' +
    '.br-fill{height:100%;border-radius:99px;background:linear-gradient(90deg,#7a4dff,#ff4d5e)}.br-num{text-align:right;font-variant-numeric:tabular-nums;opacity:.85}' +
    '.br-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:10px}.br-o{border:1px solid var(--line,#35295a);border-radius:12px;padding:10px 12px;background:rgba(36,30,59,.45)}' +
    '.br-o b{display:block;font-size:16.5px;margin-bottom:3px}.br-o span{display:block;font-size:15px;opacity:.82;line-height:1.4}.br-o.bad{border-color:#ff4d5e}.br-o.bad i{color:#ff7a86;font-style:normal;font-size:14px}' +
    '.br-kv{display:flex;flex-wrap:wrap;gap:8px 18px;font-size:15.5px}.br-kv em{font-style:normal;opacity:.65;margin-right:5px}.br-dim{opacity:.6;font-size:14.5px}';

  function num(v) { var n = parseFloat(v); return isFinite(n) ? n : null; }
  function r2(v) { var n = num(v); return n == null ? '?' : (Math.abs(n) >= 100 ? n.toExponential(1) : n.toFixed(2)); }
  /* pure: "Aerger/Wut   0.20 ####  (x)" lines -> [{name, v}] */
  function feelings(txt) {
    var out = []; String(txt || '').split('\n').forEach(function (l) { var m = /^\s*(\S[^0-9]*?)\s+([01]\.\d+)\b/.exec(l); if (m) out.push({ name: m[1].trim(), v: parseFloat(m[2]) }); });
    return out;
  }
  /* pure: "precision  Anker +0.500  Setpoint +0.477  Drift -0.023" -> [{name, set, drift}] */
  function traits(txt) {
    var out = []; String(txt || '').split('\n').forEach(function (l) { var m = /^\s*(\w+)\s+Anker\s+([-+]?\d\.\d+)\s+Setpoint\s+([-+]?\d\.\d+)\s+Drift\s+([-+]?\d\.\d+)/.exec(l); if (m) out.push({ name: m[1], anchor: +m[2], set: +m[3], drift: +m[4] }); });
    return out;
  }
  /* pure: GRF parts -> [{id, line, bad}] one readable line per organ; bad = a value that left its sane range */
  var W = { de: { da: 'Dopamin', dil: 'Dehnung', conf: 'Selbstvertrauen', expl: 'erkundet', dist: 'Abstand zum Nutzer', err: 'Fehler', skill: 'Können', ref: 'abgelehnt' },
            en: { da: 'Dopamine', dil: 'dilation', conf: 'self-confidence', expl: 'exploring', dist: 'distance to user', err: 'error', skill: 'skill', ref: 'refused' } };
  function organs(parts, lang) {
    var out = [], w = W[lang === 'en' ? 'en' : 'de'];
    Object.keys(parts || {}).forEach(function (k) {
      var p = parts[k] || {}, line = '', bad = false;
      if (k === 'self_model') line = 'F ' + r2(p.F) + ' · KL ' + r2(p.kl) + ' · n ' + (p.n || 0);
      else if (k === 'valence') { line = w.da + ' ' + r2(p.tonic_da) + ' · V ' + r2(p.V) + ' · δ ' + r2(p.delta); bad = Math.abs(num(p.V) || 0) > 1e3 || Math.abs(num(p.delta) || 0) > 1e3; }
      else if (k === 'narrative') line = String(p.text || p.regime || '');
      else if (k === 'time') line = (p.gap_class || '?') + ' · ' + w.dil + ' ' + r2(p.dilation);
      else if (k === 'meta_grid') line = w.conf + ' ' + r2(p.confidence_self) + (p.explore ? ' · ' + w.expl : '');
      else if (k === 'mirror') line = w.dist + ' (KL) ' + r2(p.kl);
      else if (k === 'world') line = w.err + ' ' + r2(p.err) + ' · ' + w.skill + ' ' + r2(p.skill);
      else if (k === 'agenda') line = String(p.action || '?') + (p.refused && p.refused.length ? ' · ' + w.ref + ' ' + p.refused.length : '');
      else if (k === 'interest') line = (Array.isArray(p.topics) && p.topics[0] ? String(p.topics[0][0]) : '?') + (p.reason ? ' · ' + p.reason : '');
      else if (k === 'opinion') line = String(p.haltung || p.subject || '') + (p.sicherheit != null ? ' (' + r2(p.sicherheit) + ')' : '');
      else if (k === 'counterfactual') line = Array.isArray(p.sweep) && p.sweep[0] ? String(p.sweep[0]) : '';
      else line = Object.keys(p).slice(0, 3).map(function (x) { return x + ' ' + (typeof p[x] === 'object' ? '…' : r2(p[x]) !== '?' ? r2(p[x]) : String(p[x])); }).join(' · ');
      out.push({ id: k, line: line, bad: bad });
    });
    return out;
  }
  function render(node, api, lang) {
    var S = STR[lang === 'en' ? 'en' : 'de'], L = lang === 'en' ? 1 : 0, doc = node.ownerDocument || root.document;
    if (!doc.getElementById('br-css')) { var st = doc.createElement('style'); st.id = 'br-css'; st.textContent = CSS; doc.head.appendChild(st); }
    function E(tag, cls, txt) { var e = doc.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }
    var w = E('div', 'br');
    function sec(title) { w.appendChild(E('div', 'br-sec', title)); var box = E('div'); box.appendChild(E('div', 'br-dim', S.loading)); w.appendChild(box); return box; }
    var bMood = sec(S.mood), bOrg = sec(S.org), bMem = sec(S.mem), bWs = sec(S.ws);
    node.textContent = ''; node.appendChild(w);
    function get(u) {   // every section on its own: a slow or failing endpoint never blanks the others
      return new Promise(function (res) { var done = false, to = setTimeout(function () { done = true; res({ error: 'timeout' }); }, 30000);
        api(u).then(function (d) { if (!done) { clearTimeout(to); res(d || {}); } }, function (e) { if (!done) { clearTimeout(to); res({ error: String(e && e.message || e) }); } }); });
    }
    function kv(box, pairs, err) { box.textContent = ''; var c = E('div', 'br-card br-kv'); pairs.forEach(function (x) { if (x[1] == null) return; var s = E('span'); s.appendChild(E('em', null, x[0])); s.appendChild(doc.createTextNode(String(x[1]))); c.appendChild(s); }); if (!c.firstChild) c.appendChild(E('span', 'br-dim', err ? S.off : S.none)); box.appendChild(c); }
    var p1 = get('/api/epq').then(function (epq) {
      bMood.textContent = ''; var mc = E('div', 'br-card'); mc.appendChild(E('div', 'br-big', epq.error ? S.off : String(epq.stimmung || '?')));
      feelings(epq.gefuehle).forEach(function (f) { var b = E('div', 'br-bar'), tr = E('div', 'br-tr'), fi = E('div', 'br-fill'); fi.style.width = Math.round(Math.min(1, f.v) * 100) + '%'; tr.appendChild(fi); b.appendChild(E('span', null, f.name)); b.appendChild(tr); b.appendChild(E('span', 'br-num', f.v.toFixed(2))); mc.appendChild(b); });
      bMood.appendChild(mc);
      var tr2 = traits(epq.charakter);
      if (tr2.length) { var cc = E('div', 'br-card br-kv'); cc.style.marginTop = '10px'; tr2.forEach(function (x) { var s = E('span'); s.appendChild(E('em', null, x.name)); s.appendChild(doc.createTextNode((x.set >= 0 ? '+' : '') + x.set.toFixed(2))); cc.appendChild(s); }); bMood.appendChild(cc); }
    });
    var p2 = get('/api/grf').then(function (grf) {
      bOrg.textContent = ''; var parts = grf.last && grf.last.parts, og = E('div', 'br-grid');
      if (!parts) og.appendChild(E('div', 'br-dim', grf.error ? S.off : S.none));
      organs(parts, lang).forEach(function (o) { var c = E('div', 'br-o' + (o.bad ? ' bad' : '')); c.appendChild(E('b', null, (NAMES[o.id] || [o.id, o.id])[L])); c.appendChild(E('span', null, o.line)); if (o.bad) c.appendChild(E('i', null, S.warn)); og.appendChild(c); });
      bOrg.appendChild(og);
      if (grf.last && grf.last.ts) bOrg.appendChild(E('div', 'br-dim', (S.ago ? S.ago + ' ' : '') + Math.max(0, Math.round(Date.now() / 1000 - grf.last.ts)) + ' s' + (S.ago ? '' : ' ago')));
    });
    var p3 = get('/api/brain').then(function (brain) { kv(bMem, [[S.tables, brain.tables], [S.docs, brain.rl2_docs], [S.notes, brain.rows && brain.rows.durable_memory]], brain.error); });
    var p4 = get('/api/gwt/status').then(function (gwt) { var gs = gwt.state || {}; kv(bWs, [[S.mode, gwt.mode], [S.turns, gs.turns], [S.bc, gs.broadcast], [S.kinds, gwt.router && gwt.router.kinds && gwt.router.kinds.length]], gwt.error); });
    return Promise.all([p1, p2, p3, p4]);
  }
  root.MGBrain = { render: render, organs: organs, feelings: feelings, traits: traits, STR: STR };
  if (typeof module !== 'undefined') module.exports = root.MGBrain;
})(typeof window !== 'undefined' ? window : globalThis);
