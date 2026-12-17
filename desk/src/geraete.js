/* Geraete / Devices, host section: this computer's own cameras, microphone and emergency stop, set with clicks.
   Talks to the host bridge sync/mgd_geraete.py on 127.0.0.1:8884 (X-MGD header). Text only, no image ever. Vanilla ES5, textContent only.
   window.MGGeraete = { mount, STR }. Reuses the .dv-* look of devices.js. */
(function (root) {
  'use strict';
  var BASE = 'http://127.0.0.1:8884';
  var STR = {
    de: {
      h: 'Dieser Computer', cams: 'Kameras (mehrere gleichzeitig möglich)', mic: 'Mikrofon für den Sprachmodus', notaus: 'NOT-AUS',
      cam_on: 'wird gelesen', cam_off: 'nicht gelesen', appr: 'freigegeben', blk: 'gesperrt', unp: 'nicht angesteckt',
      mic_def: 'Systemstandard', down: 'Geräte-Brücke nicht erreichbar (Port 8884). Läuft „mgd-geraete“?',
      all_off: 'Alles aus (Not-Aus aktiv)', stop: 'Alles ausschalten', resume: 'Not-Aus aufheben', loading: 'lädt …',
      note: 'Hinweis: Mehrere Kameras werden gespeichert; die Retina liest gerade die erste in der Liste, gleichzeitiges Lesen folgt im Dienst.',
      sure: 'Kamera „{n}“ freigeben und lesen? Nur Text kommt an, nie ein Bild.', yes: 'Freigeben', no: 'Abbrechen', mic_ok: 'Mikrofon gesetzt, gilt ab dem nächsten Sprachstart.'
    },
    en: {
      h: 'This computer', cams: 'Cameras (several at once)', mic: 'Microphone for live voice', notaus: 'EMERGENCY STOP',
      cam_on: 'being read', cam_off: 'not read', appr: 'approved', blk: 'blocked', unp: 'not plugged in',
      mic_def: 'System default', down: 'Devices bridge not reachable (port 8884). Is "mgd-geraete" running?',
      all_off: 'Everything off (emergency stop active)', stop: 'Switch everything off', resume: 'Lift emergency stop', loading: 'loading …',
      note: 'Note: several cameras are saved; the Retina currently reads the first one in the list, reading them at the same time follows in the service.',
      sure: 'Approve and read camera "{n}"? Only text arrives, never an image.', yes: 'Approve', no: 'Cancel', mic_ok: 'Microphone set, applies from the next voice start.'
    }
  };
  function mount(node, o) {
    var S = STR[o && o.lang === 'en' ? 'en' : 'de'], doc = node.ownerDocument || root.document;
    function E(t, c, x) { var e = doc.createElement(t); if (c) e.className = c; if (x != null) e.textContent = x; return e; }
    function api(path, body) {
      var init = body ? { method: 'POST', headers: { 'X-MGD': '1', 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : { headers: { 'X-MGD': '1' } };
      return root.fetch(BASE + path, init).then(function (r) { return r.json(); });
    }
    var box = E('div', 'dv-add'), msg = E('div', 'dv-msg'), body = E('div');
    box.appendChild(E('h3', null, S.h)); box.appendChild(body); box.appendChild(msg); node.appendChild(box);
    function say(t, err) { msg.textContent = t || ''; msg.className = 'dv-msg' + (err ? ' err' : ''); }
    function act(path, b) { return api(path, b).then(function (r) { if (r.error) { say(r.error, true); return load(); } say(''); draw(r); }, function () { say(S.down, true); }); }
    function sw(on, label, fn) { var s = E('button', 'dv-sw'); s.type = 'button'; s.setAttribute('role', 'switch'); s.setAttribute('aria-checked', on ? 'true' : 'false'); s.setAttribute('aria-label', label); s.onclick = fn; return s; }
    function camRow(d) {
      var c = E('div', 'dv-card' + (d.selected ? ' on' : '')), t = E('div', 'dv-t');
      c.appendChild(E('div', 'dv-ic', '\u{1F3A5}')); t.appendChild(E('div', 'dv-n', d.label || d.id));
      t.appendChild(E('div', 'dv-m', (d.approved ? S.appr : S.blk) + (d.present ? '' : '  ·  ' + S.unp))); c.appendChild(t);
      c.appendChild(E('div', 'dv-st', d.selected ? S.cam_on : S.cam_off));
      c.appendChild(sw(d.selected, d.label, function () {
        if (d.selected || d.approved) return act('/camera', { id: d.id, on: !d.selected });
        if (t.querySelector('.dv-ask')) return;
        var a = E('div', 'dv-ask'), y = E('button', 'b pri', S.yes), n = E('button', 'b', S.no); y.type = n.type = 'button';
        a.appendChild(E('span', null, S.sure.replace('{n}', d.label || d.id))); a.appendChild(y); a.appendChild(n); t.appendChild(a);
        y.onclick = function () { api('/approve', { id: d.id, on: true }).then(function () { act('/camera', { id: d.id, on: true }); }); };
        n.onclick = function () { a.remove(); };
      }));
      return c;
    }
    function draw(s) {
      body.textContent = '';
      body.appendChild(E('div', 'dv-g', S.cams));
      (s.devices || []).filter(function (d) { return d.kind === 'camera'; }).forEach(function (d) { body.appendChild(camRow(d)); });
      body.appendChild(E('div', 'dv-sub', S.note));
      body.appendChild(E('div', 'dv-g', S.mic));
      var sel = E('select'), o0 = E('option', null, S.mic_def); o0.value = ''; sel.appendChild(o0);
      (s.mics || []).forEach(function (m) { var op = E('option', null, m.name); op.value = m.alsa; if (m.selected) op.selected = true; sel.appendChild(op); });
      sel.onchange = function () { act('/mic', { alsa: sel.value }).then(function () { say(S.mic_ok); }); };
      body.appendChild(sel);
      var row = E('div', 'dv-row'), nb = E('button', 'b' + (s.all_off ? ' pri' : ''), s.all_off ? S.resume : S.stop); nb.type = 'button';
      nb.onclick = function () { act('/notaus', { on: !s.all_off }); };
      row.appendChild(nb); if (s.all_off) row.appendChild(E('span', 'dv-msg err', S.all_off)); body.appendChild(row);
    }
    function load() { body.textContent = S.loading; return api('/state').then(draw, function () { body.textContent = ''; say(S.down, true); }); }
    load();
    return { reload: load };
  }
  root.MGGeraete = { mount: mount, STR: STR };
  if (typeof module !== 'undefined') module.exports = root.MGGeraete;
})(typeof window !== 'undefined' ? window : globalThis);
