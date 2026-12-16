/* Devices page (Geraete) native in the Desk: which devices may feed Machine God's own Retina (TEXT only), approve or block
   with one switch, add a push device (its token is shown once). Replaces the old console view.
   Vanilla ES5, textContent only. window.MGDevices = { mount, groups, STR }. Talks to /api/retina/* (forwarded to the GUI). */
(function (root) {
  'use strict';
  var STR = {
    de: {
      title: 'Geräte', sub: 'Was Machine Gods eigene Retina sehen und hören darf. Jedes Gerät hat seinen eigenen Schalter. Nur Text kommt an, nie ein Bild. Neue Geräte starten gesperrt.',
      video: 'Video', audio: 'Audio', screens: 'Bildschirme', cams: 'Kameras', mics: 'Mikrofone', channels: 'Kanäle', contents: 'Inhalte', other: 'Sonstige', none: 'keine Geräte',
      legacy: '{n} alte Sammelgeräte sind gesperrt und ausgeblendet.', on: 'freigegeben', off: 'gesperrt',
      sum: '{a} von {n} freigegeben', lines: 'Zeilen im RAM', rej: 'abgewiesen', down: 'Retina nicht erreichbar. Läuft die VM? („mgd up“)',
      add: 'Gerät hinzufügen', add_d: 'Für einen eigenen Zubringer (z. B. ein Skript am Handy), der Textzeilen an die Retina schickt.',
      name: 'Name', b_add: 'Hinzufügen', need_name: 'Bitte einen Namen eingeben.', added: 'Gerät angelegt, es ist gesperrt bis du es freigibst.',
      tok: 'Token für {n}: jetzt kopieren, er wird nie wieder angezeigt.', copy: 'Kopieren', copied: 'Kopiert', reload: 'Aktualisieren', loading: 'lädt …',
      sure_on: 'Gerät „{n}“ freigeben? Seine Textzeilen gehen dann in die Retina.', yes: 'Freigeben', no: 'Abbrechen'
    },
    en: {
      title: 'Devices', sub: "What Machine God's own Retina may see and hear. Every device has its own switch. Only text arrives, never an image. New devices start blocked.",
      video: 'Video', audio: 'Audio', screens: 'Screens', cams: 'Cameras', mics: 'Microphones', channels: 'Channels', contents: 'Contents', other: 'Other', none: 'no devices',
      legacy: '{n} old collective devices are blocked and hidden.', on: 'approved', off: 'blocked',
      sum: '{a} of {n} approved', lines: 'lines in RAM', rej: 'rejected', down: 'Retina not reachable. Is the VM running? ("mgd up")',
      add: 'Add a device', add_d: 'For your own feeder (for example a script on the phone) that sends text lines to the Retina.',
      name: 'Name', b_add: 'Add', need_name: 'Please enter a name.', added: 'Device added. It stays blocked until you approve it.',
      tok: 'Token for {n}: copy it now, it is never shown again.', copy: 'Copy', copied: 'Copied', reload: 'Refresh', loading: 'loading …',
      sure_on: 'Approve device "{n}"? Its text lines then go into the Retina.', yes: 'Approve', no: 'Cancel'
    }
  };
  var CSS = '.dv{position:absolute;inset:0;overflow:auto;background:radial-gradient(1200px 600px at 20% -10%,#1a2a3d,#15131f 60%);color:#e9e7f3;font:17.5px/1.5 system-ui,sans-serif}' +
    '.dv-in{max-width:980px;margin:0 auto;padding:28px 24px}' +
    '.dv h2{margin:0 0 4px;font-size:28px;background:linear-gradient(120deg,#3ddcff,#8c9bff);-webkit-background-clip:text;background-clip:text;color:transparent}' +
    '.dv-sub{opacity:.78;margin:0 0 10px}.dv-sum{display:flex;gap:14px;align-items:center;flex-wrap:wrap;font-size:15.5px;opacity:.85;margin-bottom:8px}' +
    '.dv-pill{padding:3px 12px;border-radius:999px;background:#1d2a3d;border:1px solid #2c4a66}' +
    '.dv-g{margin:20px 0 6px;font:700 15px system-ui;letter-spacing:.08em;text-transform:uppercase;opacity:.7}' +
    '.dv-card{display:flex;align-items:center;gap:14px;border:1px solid #2f2a45;border-radius:14px;padding:12px 16px;margin:8px 0;background:rgba(24,20,38,.8);transition:border-color .25s,box-shadow .25s;animation:dv-in .3s both}' +
    '.dv-card.on{border-color:#2f8fb0;box-shadow:0 0 0 1px rgba(61,220,255,.25),0 8px 26px -14px rgba(61,220,255,.6)}' +
    '.dv-ic{width:40px;height:40px;border-radius:12px;display:grid;place-items:center;font-size:21px;background:#22203a;flex:none}.dv-card.on .dv-ic{background:linear-gradient(120deg,#1f7fa8,#5b5fd6)}' +
    '.dv-t{flex:1;min-width:0}.dv-n{font-weight:600;font-size:18px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.dv-m{font-size:14.5px;opacity:.6;font-family:ui-monospace,monospace;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}' +
    '.dv-st{font-size:15px;min-width:96px;text-align:right;opacity:.8}.dv-card.on .dv-st{color:#5cf0d0;opacity:1}' +
    '.dv-sw{position:relative;width:58px;height:32px;border-radius:999px;border:1px solid #3a3358;background:#1d1830;cursor:pointer;flex:none;transition:background .2s,border-color .2s;padding:0}' +
    '.dv-sw::after{content:"";position:absolute;top:3px;left:3px;width:24px;height:24px;border-radius:50%;background:#8f85b3;transition:transform .2s,background .2s}' +
    '.dv-sw[aria-checked="true"]{background:linear-gradient(120deg,#1f9fd0,#6b5bff);border-color:transparent}.dv-sw[aria-checked="true"]::after{transform:translateX(26px);background:#fff}' +
    '.dv-sw:focus-visible{outline:2px solid #3ddcff;outline-offset:2px}.dv-sw:disabled{opacity:.5;cursor:wait}' +
    '.dv-empty{opacity:.55;font-size:15.5px;padding:6px 2px}' +
    '.dv-add{margin-top:26px;border:1px solid #2f2a45;border-radius:14px;padding:14px 16px;background:rgba(18,15,30,.8)}.dv-add h3{margin:0 0 4px;font-size:19px}' +
    '.dv-row{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:10px}' +
    '.dv button.b{padding:8px 16px;border-radius:999px;border:1px solid #3a3358;background:#1d1830;color:#f1effa;font:600 15.5px system-ui;cursor:pointer}' +
    '.dv button.b:hover{border-color:#3ddcff}.dv button.pri{background:linear-gradient(120deg,#1f9fd0,#6b5bff);border-color:transparent}' +
    '.dv input,.dv select{padding:8px 12px;border-radius:10px;border:1px solid #3a3358;background:#0f0c1a;color:#f1effa;font:16px system-ui}.dv input{min-width:240px}' +
    '.dv-tok{margin-top:10px;padding:10px 12px;border-radius:10px;border:1px solid #6b5bff;background:#120f22;font-size:15.5px}.dv-tok code{display:block;margin-top:6px;font:15px ui-monospace,monospace;word-break:break-all}' +
    '.dv-msg{margin-top:8px;font-size:15.5px}.dv-msg.err{color:#ff7a8a}' +
    '.dv-ask{margin-top:6px;display:flex;gap:8px;align-items:center;flex-wrap:wrap;font-size:15.5px}' +
    '@keyframes dv-in{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}@media(prefers-reduced-motion:reduce){.dv *{animation:none!important;transition:none!important}}';

  /* pure: the group of a device. The Retina register call carries only name + modality, so the group comes from the NAME prefix the host feeders use
     (Bildschirm N, Kamera X, Mikrofon X, Kanal X, Inhalt X); other devices: audio -> Mikrofone, everything else -> Sonstige. */
  var PREFIX = [['Bildschirm', 'screens'], ['Kamera', 'cams'], ['Mikrofon', 'mics'], ['Kanal', 'channels'], ['Inhalt', 'contents']];
  var ORDER = ['screens', 'cams', 'mics', 'channels', 'contents', 'other'];
  var LEGACY = ['host-sehen', 'host-hoeren', 'host-inhalt'];   /* the three collective devices of before 2026-12-15; hidden while blocked */
  function groupOf(d) {
    var n = String((d && d.name) || '');
    for (var i = 0; i < PREFIX.length; i++) if (n === PREFIX[i][0] || n.indexOf(PREFIX[i][0] + ' ') === 0) return PREFIX[i][1];
    return d && d.modality === 'audio' ? 'mics' : 'other';
  }
  function byName(a, b) { return String(a.name || '').localeCompare(String(b.name || ''), undefined, { numeric: true }); }
  /* pure: devices grouped, fixed order screens, cams, mics, channels, contents (always listed, "none" when empty), then "other" only when it has devices */
  function groups(devs) {
    var out = ORDER.map(function (k) { return [k, []]; });
    (devs || []).forEach(function (d) { if (d) out[ORDER.indexOf(groupOf(d))][1].push(d); });
    out.forEach(function (g) { g[1].sort(byName); });
    return out.filter(function (g) { return g[0] !== 'other' || g[1].length; });
  }
  /* pure: split off the old blocked collective devices (they cannot be removed over the API; a re-approved one stays visible) */
  function visible(devs) {
    var shown = [], hidden = [];
    (devs || []).forEach(function (d) { (d && !d.approved && LEGACY.indexOf(d.name) >= 0 ? hidden : shown).push(d); });
    return { shown: shown, hidden: hidden };
  }
  function fmt(s, o) { return s.replace(/\{(\w+)\}/g, function (_, k) { return o[k] == null ? '' : String(o[k]); }); }

  function mount(node, o) {
    o = o || {}; var S = STR[o.lang === 'en' ? 'en' : 'de'], doc = node.ownerDocument || root.document;
    if (!doc.getElementById('dv-css')) { var sty = doc.createElement('style'); sty.id = 'dv-css'; sty.textContent = CSS; doc.head.appendChild(sty); }
    function E(tag, cls, txt) { var e = doc.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }
    function api(path, body) {
      var init = body ? { method: 'POST', headers: { 'X-MGD': '1', 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : { headers: { 'X-MGD': '1' } };
      return root.fetch('/api/retina/' + path, init).then(function (r) { return r.json(); });
    }
    node.textContent = '';
    var wrap = E('div', 'dv'), inn = E('div', 'dv-in'); wrap.appendChild(inn); node.appendChild(wrap);
    inn.appendChild(E('h2', null, S.title)); inn.appendChild(E('p', 'dv-sub', S.sub));
    var sum = E('div', 'dv-sum'), list = E('div'), msg = E('div', 'dv-msg');
    inn.appendChild(sum); inn.appendChild(list);

    function say(t, err) { msg.textContent = t || ''; msg.className = 'dv-msg' + (err ? ' err' : ''); }
    function render(d) {
      sum.textContent = ''; list.textContent = '';
      if (!d || d.error) { list.appendChild(E('div', 'dv-msg err', S.down)); }
      var st = (d && d.status) || {}, vis = visible((d && d.devices) || []), devs = vis.shown;
      sum.appendChild(E('span', 'dv-pill', fmt(S.sum, { a: devs.filter(function (x) { return x.approved; }).length, n: devs.length })));
      if (typeof st.lines_in_ram === 'number') sum.appendChild(E('span', null, st.lines_in_ram + ' ' + S.lines));
      var rb = E('button', 'b', S.reload); rb.type = 'button'; rb.onclick = load; sum.appendChild(rb);
      if (vis.hidden.length) list.appendChild(E('div', 'dv-empty', fmt(S.legacy, { n: vis.hidden.length })));
      groups(devs).forEach(function (g) {
        var ap = g[1].filter(function (x) { return x.approved; }).length;
        list.appendChild(E('div', 'dv-g', S[g[0]] + (g[1].length ? '  ' + ap + '/' + g[1].length : '')));
        if (!g[1].length) list.appendChild(E('div', 'dv-empty', S.none));
        g[1].forEach(function (dev) { list.appendChild(card(dev)); });
      });
    }
    function card(dev) {
      var c = E('div', 'dv-card' + (dev.approved ? ' on' : ''));
      var gk = groupOf(dev), ICON = { screens: '\u{1F5A5}', cams: '\u{1F4F7}', mics: '\u{1F399}', channels: '\u{1F4E8}', contents: '\u{1F4DD}' };
      c.appendChild(E('div', 'dv-ic', ICON[gk] || (dev.modality === 'audio' ? '\u{1F399}' : dev.modality === 'video' ? '\u{1F3A5}' : '\u{1F50C}')));
      var t = E('div', 'dv-t'); t.appendChild(E('div', 'dv-n', dev.name || dev.id));
      t.appendChild(E('div', 'dv-m', [dev.kind, dev.id, dev.rejected ? dev.rejected + ' ' + S.rej : ''].filter(Boolean).join('  ·  ')));
      c.appendChild(t);
      c.appendChild(E('div', 'dv-st', dev.approved ? S.on : S.off));
      var sw = E('button', 'dv-sw'); sw.type = 'button'; sw.setAttribute('role', 'switch'); sw.setAttribute('aria-checked', dev.approved ? 'true' : 'false'); sw.setAttribute('aria-label', (dev.name || dev.id) + ': ' + (dev.approved ? S.on : S.off));
      sw.onclick = function () {
        if (dev.approved) return flip(false);
        if (c.querySelector('.dv-ask')) return;
        var a = E('div', 'dv-ask'); a.appendChild(E('span', null, fmt(S.sure_on, { n: dev.name || dev.id })));
        var y = E('button', 'b pri', S.yes), n = E('button', 'b', S.no); y.type = n.type = 'button';
        y.onclick = function () { flip(true); }; n.onclick = function () { a.remove(); };
        a.appendChild(y); a.appendChild(n); t.appendChild(a);
      };
      function flip(on) { sw.disabled = true; api('device', { id: dev.id, approved: on }).then(function (r) { if (r.error) say(r.error, true); render(r.devices ? r : null); if (!r.devices) load(); }, function (e) { say(e.message, true); load(); }); }
      c.appendChild(sw);
      return c;
    }
    function load() { if (!list.childElementCount) list.appendChild(E('div', 'dv-empty', S.loading)); return api('devices').then(render, function () { render(null); }); }

    var add = E('div', 'dv-add'); add.appendChild(E('h3', null, S.add)); add.appendChild(E('div', 'dv-sub', S.add_d));
    var row = E('div', 'dv-row'), nm = E('input'), md = E('select'), ab = E('button', 'b pri', S.b_add), tok = E('div', 'dv-tok');
    nm.placeholder = S.name; nm.maxLength = 40; ['video', 'audio'].forEach(function (m) { var op = E('option', null, S[m]); op.value = m; md.appendChild(op); });
    ab.type = 'button'; tok.style.display = 'none';
    ab.onclick = function () {
      var name = nm.value.trim(); if (!name) return say(S.need_name, true);
      ab.disabled = true;
      api('register', { name: name, modality: md.value }).then(function (r) {
        ab.disabled = false; if (r.error) return say(r.error, true);
        nm.value = ''; say(S.added); tok.textContent = ''; tok.style.display = 'block';
        tok.appendChild(E('div', null, fmt(S.tok, { n: name }))); var code = E('code', null, r.token); tok.appendChild(code);
        var cb = E('button', 'b', S.copy); cb.type = 'button'; cb.onclick = function () { try { root.navigator.clipboard.writeText(r.token).then(function () { cb.textContent = S.copied; }); } catch (e) { /* no clipboard */ } };
        tok.appendChild(cb); load();
      }, function (e) { ab.disabled = false; say(e.message, true); });
    };
    nm.onkeydown = function (e) { if (e.key === 'Enter') ab.onclick(); };
    row.appendChild(nm); row.appendChild(md); row.appendChild(ab); add.appendChild(row); add.appendChild(tok); add.appendChild(msg);
    inn.appendChild(add);
    load();
    return { reload: load };
  }

  function css(doc) { if (!doc.getElementById('dv-css')) { var sty = doc.createElement('style'); sty.id = 'dv-css'; sty.textContent = CSS; doc.head.appendChild(sty); } }
  root.MGDevices = { mount: mount, groups: groups, visible: visible, groupOf: groupOf, css: css, STR: STR };
  if (typeof module !== 'undefined') module.exports = root.MGDevices;
})(typeof window !== 'undefined' ? window : globalThis);
