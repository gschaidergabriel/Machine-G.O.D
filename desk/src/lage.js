/* Machine God Desk: Systemlage (Cockpit). Rein: macht aus den API-Antworten Kacheln {id,title,level,text,rows}. Nur Zahlen/Kurzworte;
   nie Nachrichten-, Retina-, Kameratext, nie Schluessel/Token/Pfade/IPs. Jedes Textfeld laeuft durch word()/num(). Test: node --test desk/src/lage.test.js */
(function (root) {
  'use strict';
  var LV = { ok: 0, off: 1, warn: 2, bad: 3 };

  function word(v, n) { return String(v == null ? '' : v).toLowerCase().replace(/[^a-z0-9äöüß_ .:%+\-]/g, '').trim().slice(0, n || 24); }
  function num(v, d) { var x = Number(v); return isFinite(x) ? (d != null ? Math.round(x * Math.pow(10, d)) / Math.pow(10, d) : Math.round(x)) : 0; }
  function failed(d) { return !d || typeof d !== 'object' || !!d.error; }
  function mins(s) { s = num(s); return s < 90 ? s + ' s' : s < 5400 ? Math.round(s / 60) + ' min' : Math.round(s / 3600) + ' h'; }
  function worse(a, b) { return LV[b] > LV[a] ? b : a; }

  /* Kachel fuer "Antwort fehlt/Fehler": grau bei Verbindung/404, rot sonst */
  function missing(id, title, d, what) {
    var conn = !d || d.kind === 'net' || d.kind === 'vm' || d.kind === 'timeout';
    var nf = !!d && (d.status === 404 || /not found/i.test(String(d.error || '')));
    var txt = nf ? what + ': gibt es in der laufenden VM noch nicht.' : conn ? 'Keine Daten (Verbindung fehlt).' : what + ' liefert einen Fehler.';
    return { id: id, title: title, level: (conn || nf) ? 'off' : 'bad', text: txt, rows: [] };
  }

  function tileBrain(auth) {
    if (failed(auth)) return missing('brain', 'Omni-Brain', auth, 'Omni-Brain-Status');
    var omni = auth.effective === 'omni', ok = omni ? auth.omnibrain_ok !== false : true;
    return {
      id: 'brain', title: 'Omni-Brain', level: ok ? 'ok' : 'bad',
      text: ok ? (omni ? 'Omni-Brain erreichbar, Antworten laufen darüber.' : 'Abo-Login aktiv, Omni-Brain nicht nötig.') : 'Omni-Brain nicht erreichbar: Antworten schlagen fehl.',
      rows: [['Weg', omni ? 'Omni-Brain' : 'Abo'], ['Schlüssel da', auth.key_present ? 'ja' : 'nein'], ['Modus', word(auth.mode)]]
    };
  }

  var ORGAN_OK = { ok: 1, neu: 1 };
  function tileOkulus(ok, vs, vf) {
    if (failed(ok)) return missing('okulus', 'Okulus und Vorstufen', ok, 'Okulus');
    var names = Object.keys(ok.organs || {}), good = 0, bad = [], lvl = 'ok';
    names.forEach(function (n) {
      var s = word((ok.organs[n] || {}).status);
      if (ORGAN_OK[s]) good++; else bad.push(word(n, 20) + ' ' + (s || '?'));
    });
    if (bad.length) lvl = 'warn';
    var age = num(ok.line_age_s);
    if (age > 300) lvl = worse(lvl, 'warn');
    if (ok.gate_on === false) lvl = worse(lvl, 'warn');
    var rows = [['Organe ok', good + ' von ' + names.length], ['Lagezeile Alter', mins(age)], ['Gate', ok.gate_on === false ? 'aus' : 'an']];
    if (bad.length) rows.push(['Auffällig', bad.slice(0, 4).join(', ')]);
    var en = ok.entlastung || {};
    rows.push(['Okulus gesehen/gedacht/gewöhnt', num(en.gesehen) + ' / ' + num(en.gedacht) + ' / ' + num(en.gewoehnt)]);
    var bl = ok.bilanz || {};
    rows.push(['Urteile bestätigt', num(bl.bestaetigt) + ' von ' + num(bl.n)]);
    var txt = bad.length ? 'Okulus läuft, aber ' + bad.length + ' Organ(e) auffällig.' : age > 300 ? 'Okulus liefert seit ' + mins(age) + ' keine neue Lagezeile.' : 'Okulus liest und gibt nur Urteile weiter.';
    if (!failed(vs)) {
      rows.push(['Denk-Vorstufe', vs.off ? 'aus' : (vs.llm ? 'an, Modell da' : 'an, ohne Modell')]);
      if (vs.off || vs.llm === false) lvl = worse(lvl, 'warn');
    }
    if (!failed(vf)) {
      rows.push(['Vorfilter Runden', num(vf.turns)]);
      rows.push(['Vorfilter ausgegeben/unterdrückt', num(vf.ausgegeben) + ' / ' + num(vf.unterdrueckt)]);
      if (num(vf.fehler) > 0) { rows.push(['Vorfilter Fehler', num(vf.fehler)]); lvl = worse(lvl, 'warn'); }
      if (vf.aus) { rows.push(['Vorfilter', 'aus']); lvl = worse(lvl, 'warn'); }
    } else rows.push(['Vorfilter', 'keine Daten']);
    return { id: 'okulus', title: 'Okulus und Vorstufen', level: lvl, text: txt, rows: rows };
  }

  function tileRetina(d) {
    if (failed(d)) return missing('retina', 'Retina-Geräte', d, 'Retina');
    var list = Array.isArray(d.devices) ? d.devices : [], st = d.status || {};
    var appr = list.filter(function (x) { return x.approved; }).length, lines = num(st.lines_in_ram);
    var rows = [['Geräte freigegeben', appr + ' von ' + list.length], ['Zeilen im RAM', lines]];
    list.slice(0, 8).forEach(function (x) { rows.push([word(x.name, 30), (x.approved ? 'freigegeben' : 'nicht freigegeben') + (x.enabled === false ? ', aus' : '')]); });
    var lvl = 'ok', txt = appr + ' Gerät(e) freigegeben, ' + lines + ' Zeilen im RAM.';
    if (!list.length) { lvl = 'off'; txt = 'Keine Retina-Geräte angelegt.'; }
    else if (!appr) { lvl = 'warn'; txt = 'Kein Gerät freigegeben: nichts erreicht Okulus.'; }
    else if (!lines) { lvl = 'warn'; txt = 'Geräte freigegeben, aber keine Zeilen im RAM (Quelle still).'; }
    return { id: 'retina', title: 'Retina-Geräte', level: lvl, text: txt, rows: rows };
  }

  var KN = { mail: 'Mail', wa: 'WhatsApp', phone: 'Phone' };
  function tileKanaele(d) {
    if (failed(d)) return missing('kanaele', 'Kanäle Mail / WhatsApp / Phone', d, 'Kanäle');
    if (d.off) return { id: 'kanaele', title: 'Kanäle Mail / WhatsApp / Phone', level: 'off', text: 'Kanäle sind abgeschaltet (Schalter).', rows: [] };
    var k = d.kanaele || {}, rows = [], lvl = 'ok', down = [], keine = [];
    ['mail', 'wa', 'phone'].forEach(function (n) {
      var c = k[n]; if (!c) { keine.push(KN[n]); rows.push([KN[n], 'keine Daten']); lvl = worse(lvl, 'warn'); return; }
      var z = word(c.z, 16), line = z + ', letzte Nachricht ' + word(c.alter, 12) + ', Fehler ' + word(c.fehler, 6);
      if (c.ausfall) { down.push(KN[n]); lvl = worse(lvl, n === 'phone' ? 'warn' : 'bad'); }
      rows.push([KN[n], line + (c.ausfall ? ' (Ausfall)' : '')]);
    });
    var seen = d.gesehen_s || {}, vals = Object.keys(seen).map(function (n) { return num(seen[n]); });
    var old = vals.filter(function (v) { return v > 600; });
    if (old.length) lvl = worse(lvl, 'warn');
    var txt = down.length ? down.join(', ') + ': Quelle meldet nichts (Ausfall).' : old.length ? 'Kanalfeed seit über 10 min still.' : keine.length === 3 ? 'Noch keine Meldung von Mail, WhatsApp oder Phone (kommt, sobald die erste Nachricht eintrifft).' : keine.length ? 'Noch keine Meldung von: ' + keine.join(', ') + '.' : 'Alle drei Kanäle melden.';
    if (down.length && vals.length) txt += ' Zuletzt gesehen vor ' + mins(Math.max.apply(null, vals)) + '.';
    return { id: 'kanaele', title: 'Kanäle Mail / WhatsApp / Phone', level: lvl, text: txt, rows: rows };
  }

  function tileInhalt(d) {
    if (failed(d)) return missing('inhalt', 'Inhaltsspur', d, 'Inhaltsspur');
    var sw = d.schalter || {}, b = d.budget || {}, g = b.grenzen || {}, rows = [];
    ['mail', 'wa', 'phone'].forEach(function (n) { rows.push(['Schalter ' + KN[n], sw[n] === false ? 'aus' : 'an']); });
    var used = num(b.aufrufe_h), lim = num(g.aufrufe_h), chars = num(b.zeichen_h), climit = num(g.zeichen_h);
    rows.push(['Modell-Urteile diese Stunde', used + (lim ? ' von ' + lim : '')]);
    rows.push(['Zeichen diese Stunde', chars + (climit ? ' von ' + climit : '')]);
    var gew = 0, z = d.zaehler || {}; Object.keys(z).forEach(function (n) { gew += num(z[n]); });
    rows.push(['Gewöhnt (kein Modell nötig)', gew]);
    rows.push(['Offen', num(d.offen)]);
    var lvl = 'ok', txt = 'Inhaltsspur läuft: ' + used + ' Urteil(e) diese Stunde, ' + gew + ' gewöhnt.';
    if (sw.global === false) { lvl = 'off'; txt = 'Inhaltsspur ist abgeschaltet (globaler Schalter).'; }
    else if (d.modell === false) { lvl = 'warn'; txt = 'Inhaltsspur ohne Modell: neue Nachrichten bleiben unbewertet.'; }
    else if ((lim && used >= lim * 0.9) || (climit && chars >= climit * 0.9)) { lvl = 'warn'; txt = 'Stundenbudget fast aufgebraucht (' + used + ' von ' + lim + ').'; }
    else if (num(d.offen) > 10) { lvl = 'warn'; txt = num(d.offen) + ' Nachrichten warten auf ein Urteil.'; }
    return { id: 'inhalt', title: 'Inhaltsspur', level: lvl, text: txt, rows: rows };
  }

  function tileKameras(d) {
    if (failed(d)) return missing('kameras', 'Kameras', d, 'Kamera-Status');
    var list = Array.isArray(d.kameras) ? d.kameras : [], rows = [];
    if (!d.ok || !list.length) return { id: 'kameras', title: 'Kameras', level: 'off', text: 'Kameradienst in der VM schreibt keinen Zustand (aus oder nicht eingerichtet).', rows: [] };
    var okn = 0, lvl = 'ok';
    list.slice(0, 12).forEach(function (c) {
      var st = word(c.status, 20) || '?', alt = c.alter_s == null ? 'kein Bild' : mins(c.alter_s);
      if (c.aktiv && st === 'ok') okn++; else if (c.aktiv) lvl = worse(lvl, 'warn');
      rows.push([word(c.ort, 30), (c.aktiv ? st : 'aus') + ', Bild ' + alt + (num(c.bewegung) > 0 ? ', Bewegung' : '')]);
    });
    var sa = d.state_alter_s == null ? null : num(d.state_alter_s);
    var txt = okn + ' von ' + list.length + ' Kameras liefern Bilder.';
    if (sa != null && sa > 120) { lvl = 'bad'; txt = 'Kameradienst schreibt seit ' + mins(sa) + ' nichts mehr.'; }
    else if (okn === 0) { lvl = worse(lvl, 'warn'); txt = 'Keine Kamera liefert Bilder.'; }
    else if (okn < list.length) txt += ' Rest still oder aus.';
    return { id: 'kameras', title: 'Kameras', level: lvl, text: txt, rows: rows };
  }

  var STAGES = [['omnipool', 'Omnipool'], ['codex', 'Codex'], ['claude', 'Claude'], ['smallh', 'smallh']];
  function tileRouter(d) {
    if (failed(d)) return { id: 'router', title: 'Router (Kette)', level: 'off', text: 'Router nicht erreichbar (er läuft nicht dauerhaft; Port 8798).', rows: [] };
    var bs = d.by_stage || {}, rows = [], lvl = 'ok', fails = 0, served = 0;
    STAGES.forEach(function (s) {
      var x = bs[s[0]]; if (!x) return;
      fails += num(x.fail); served += num(x.served);
      rows.push([s[1], 'bedient ' + num(x.served) + ', Fehler ' + num(x.fail) + ', übersprungen ' + num(x.skipped)]);
    });
    var open = [], br = d.breakers || {};
    Object.keys(br).forEach(function (n) { if (br[n] && br[n].open) open.push(word(n, 12) + ' (noch ' + mins(br[n].reopens_in_s) + ')'); });
    if (open.length) { lvl = 'warn'; rows.push(['Sperre offen', open.join(', ')]); }
    var t = d.totals || {};
    rows.push(['Anfragen gesamt', num(t.n)]);
    rows.push(['Ersparnis (Schätzung)', '≈ ' + num(t.saved_usd_est, 2).toFixed(2) + ' USD']);
    if (Array.isArray(d.chain)) rows.push(['Kette', d.chain.map(function (n) { return word(n, 12); }).join(' → ')]);
    if (fails > 3 && fails >= served) lvl = worse(lvl, 'warn');
    var txt = open.length ? 'Router läuft, eine Stufe ist gesperrt: ' + open.join(', ') + '.' : num(t.n) ? 'Router hat ' + num(t.n) + ' Anfragen bedient, ' + fails + ' Fehler.' : 'Router läuft, noch keine Anfrage seit Start.';
    return { id: 'router', title: 'Router (Kette)', level: lvl, text: txt, rows: rows };
  }

  function tileChatgpt(d) {
    if (failed(d)) return { id: 'chatgpt', title: 'ChatGPT-Adapter', level: 'off', text: 'ChatGPT-Adapter nicht erreichbar (Port 18871).', rows: [] };
    var bl = d.budget_left || {}, rows = [['Transport', word(d.transport, 16)], ['Runner lebt', d.runner_alive ? 'ja' : 'nein'], ['Modus', word(d.mode, 16)], ['Rest Budget Stunde/Tag', num(bl.hour) + ' / ' + num(bl.day)], ['Ausweichweg genutzt', num(d.fallback_used)]];
    var ways = d.ways || {}; Object.keys(ways).slice(0, 4).forEach(function (n) { var w = ways[n] || {}; rows.push(['Weg ' + word(n, 12), (w.alive ? 'lebt' : 'tot') + ', ok ' + num(w.ok) + ', Fehler ' + num(w.fail)]); });
    var lvl = 'ok', txt = 'Adapter bereit, noch ' + num(bl.hour) + ' Anfragen diese Stunde.';
    if (d.off) { lvl = 'off'; txt = 'Adapter ist abgeschaltet.'; }
    else if (!d.runner_alive) { lvl = 'warn'; txt = 'Adapter da, aber kein Runner: Anfragen bleiben liegen.'; }
    else if (d.ok === false) { lvl = 'warn'; txt = 'Adapter meldet nicht ok.'; }
    else if (bl.hour != null && num(bl.hour) <= 0) { lvl = 'warn'; txt = 'Stundenbudget aufgebraucht, Router nimmt den nächsten Weg.'; }
    return { id: 'chatgpt', title: 'ChatGPT-Adapter', level: lvl, text: txt, rows: rows };
  }

  function tileDb(d) {
    if (failed(d)) return missing('db', 'Datenbank', d, 'DB-Info');
    var mb = num(d.bytes) / 1048576;
    return { id: 'db', title: 'Datenbank', level: d.exists ? 'ok' : 'bad', text: d.exists ? 'Datenbankdatei der VM da, ' + mb.toFixed(1) + ' MB.' : 'Datenbankdatei der VM fehlt.', rows: [['Größe', mb.toFixed(1) + ' MB']] };
  }

  function buildTiles(x) {
    x = x || {};
    return [tileBrain(x.auth), tileOkulus(x.okulus, x.vorstufe, x.vorfilter), tileRetina(x.devices), tileKanaele(x.kanaele), tileInhalt(x.inhalt), tileKameras(x.kamera), tileRouter(x.route), tileChatgpt(x.chatgpt), tileDb(x.db)];
  }
  function overall(tiles) {
    var l = 'ok', c = { ok: 0, off: 0, warn: 0, bad: 0 };
    tiles.forEach(function (t) { c[t.level]++; if (t.level !== 'off') l = worse(l, t.level); });
    return { level: l, counts: c };
  }

  var api = { buildTiles: buildTiles, overall: overall, word: word, num: num, tiles: { brain: tileBrain, okulus: tileOkulus, retina: tileRetina, kanaele: tileKanaele, inhalt: tileInhalt, kameras: tileKameras, router: tileRouter, chatgpt: tileChatgpt, db: tileDb } };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.MgdLage = api;
})(typeof window !== 'undefined' ? window : globalThis);
