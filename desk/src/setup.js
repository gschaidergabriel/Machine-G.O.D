/* Setup pages for Telegram and WhatsApp: live steps on the left, Machine God's help chat bubble on the right.
   Vanilla ES5, textContent only. window.MGSetup = { mount, steps }. Talks to the host bridge sync/mgd_setup.py (port 8879). */
(function (root) {
  'use strict';
  var STR = {
    de: {
      tg: 'Telegram', wa: 'WhatsApp', down: 'Setup-Brücke nicht erreichbar. „mgd up“ startet sie.', ask: 'Frag Machine God …', send: 'Senden', think: 'denkt nach …',
      s_tg1: 'Neuen Bot bei @BotFather anlegen', d_tg1: 'In Telegram /newbot senden, Namen wählen, der Benutzername endet auf „bot“. Es muss ein NEUER Bot sein.', b_tg1: 'BotFather öffnen',
      s_tg2: 'Token einfügen', d_tg2: 'Den Token von BotFather hier einfügen. Er geht direkt in den Tresor und wird nie angezeigt.', b_tg2: 'Prüfen und speichern', ph_tok: 'Bot-Token',
      s_tg3: 'Chat koppeln', d_tg3: 'Schreib deinem Bot im privaten Chat genau diese Zeile. Nur dieser Chat wird beantwortet:', b_tg3: 'Bot öffnen', copy: 'Kopieren', copied: 'Kopiert',
      s_tg4: 'Brücke läuft', d_tg4: 'Ab jetzt antwortet Machine God in Telegram.', b_off: 'Pausieren', b_on: 'Fortsetzen', paused: 'pausiert',
      s_wa1: 'WhatsApp verknüpfen', d_wa1: 'Öffnet Machine Gods eigenen Chrome mit WhatsApp Web und zeigt hier den QR-Code.', b_wa1: 'WhatsApp verknüpfen',
      s_wa2: 'QR-Code scannen', d_wa2: 'Am Handy: WhatsApp > Einstellungen > Verknüpfte Geräte > Gerät hinzufügen. Der QR-Code gehört nur dir.', wait: 'Warte auf den QR-Code …',
      s_wa3: 'Verknüpft', d_wa3: 'WhatsApp ist mit Machine God verbunden.', s_wa4: 'Testzeile', d_wa4: 'Schreibt eine Zeile in deinen eigenen Chat und prüft die Zustellung.', b_wa4: 'Testzeile senden',
      hi_tg: 'Ich helfe dir beim Einrichten von Telegram. Sag, wo du hängst, ich sehe den Stand links.', hi_wa: 'Ich helfe dir beim Verknüpfen von WhatsApp. Sag, wo du hängst, ich sehe den Stand links.', done: 'erledigt', open: 'offen',
      chrome: 'Browser einrichten', hi_chrome: 'Ich richte mit dir meinen Browser ein: Desktop-Icon, Standardbrowser und Cookies aus deinen anderen Browsern. Frag, wenn etwas unklar ist.',
      s_ch1: 'Icon auf dem Desktop', d_ch1: 'Legt „Machine God Chrome“ auf den Desktop und ins Anwendungsmenü.', b_ch1: 'Icon anlegen',
      s_ch2: 'Standardbrowser', d_ch2: 'Links aus anderen Programmen öffnen dann in Machine Gods Chrome. Du kannst das jederzeit zurückstellen.', b_ch2: 'Zum Standardbrowser machen',
      s_ch3: 'Cookies importieren', d_ch3: 'Vorausgewählt ist das Chrome-Profil, das du zuletzt benutzt hast. Pro Seite zählt nur ein Profil. Google meldet kopierte Sitzungen ab: dort einmal selbst anmelden. Die anderen Browser bleiben unverändert.', b_ch3: 'Cookies importieren', cks: 'Cookies', doms: 'Domains', loading: 'Lese Browser …', nobr: 'Keine Browser mit Cookies gefunden.',
      sure: 'Sicher?', sure_def: 'Machine God Chrome wird Standardbrowser dieses Rechners. Fortfahren?', sure_imp: 'Cookies sind Zugangsdaten. Sie werden nur in Machine Gods Chrome kopiert. Jetzt importieren?', yes: 'Ja', no: 'Abbrechen', imported: 'Cookies importiert', skipped: 'nicht lesbar', sent: 'gesendet', finish: 'Fertig, zum Browser'
    },
    en: {
      tg: 'Telegram', wa: 'WhatsApp', down: 'Setup bridge not reachable. "mgd up" starts it.', ask: 'Ask Machine God …', send: 'Send', think: 'thinking …',
      s_tg1: 'Create a new bot with @BotFather', d_tg1: 'Send /newbot in Telegram and pick a name; the username ends in "bot". It must be a NEW bot.', b_tg1: 'Open BotFather',
      s_tg2: 'Paste the token', d_tg2: 'Paste the token from BotFather here. It goes straight into the vault and is never shown.', b_tg2: 'Check and save', ph_tok: 'Bot token',
      s_tg3: 'Pair the chat', d_tg3: 'Send exactly this line to your bot in a private chat. Only that chat is answered:', b_tg3: 'Open bot', copy: 'Copy', copied: 'Copied',
      s_tg4: 'Bridge running', d_tg4: 'From now on Machine God answers in Telegram.', b_off: 'Pause', b_on: 'Resume', paused: 'paused',
      s_wa1: 'Link WhatsApp', d_wa1: "Opens Machine God's own Chrome with WhatsApp Web and shows the QR code here.", b_wa1: 'Link WhatsApp',
      s_wa2: 'Scan the QR code', d_wa2: 'On the phone: WhatsApp > Settings > Linked devices > Link a device. The QR code is yours alone.', wait: 'Waiting for the QR code …',
      s_wa3: 'Linked', d_wa3: 'WhatsApp is connected to Machine God.', s_wa4: 'Test line', d_wa4: 'Writes one line into your own chat and proves delivery.', b_wa4: 'Send test line',
      hi_tg: 'I help you set up Telegram. Tell me where you are stuck, I can see the state on the left.', hi_wa: 'I help you link WhatsApp. Tell me where you are stuck, I can see the state on the left.', done: 'done', open: 'open',
      chrome: 'Set up the browser', hi_chrome: 'I set up my browser with you: desktop icon, default browser and cookies from your other browsers. Ask if anything is unclear.',
      s_ch1: 'Desktop icon', d_ch1: 'Puts "Machine God Chrome" on the desktop and into the application menu.', b_ch1: 'Create icon',
      s_ch2: 'Default browser', d_ch2: "Links from other programs then open in Machine God's Chrome. You can switch back any time.", b_ch2: 'Make default browser',
      s_ch3: 'Import cookies', d_ch3: 'The Chrome profile you used last is preselected. Per site only one profile counts. Google signs copied sessions out: log in there once yourself. The other browsers stay unchanged.', b_ch3: 'Import cookies', cks: 'cookies', doms: 'domains', loading: 'Reading browsers …', nobr: 'No browsers with cookies found.',
      sure: 'Sure?', sure_def: "Machine God Chrome becomes this machine's default browser. Continue?", sure_imp: "Cookies are credentials. They are only copied into Machine God's Chrome. Import now?", yes: 'Yes', no: 'Cancel', imported: 'cookies imported', skipped: 'unreadable', sent: 'sent', finish: 'Done, to the browser'
    }
  };
  var CSS = '.su{position:absolute;inset:0;overflow:auto;background:radial-gradient(1200px 600px at 20% -10%,#241a3d,#15131f 60%);color:#e9e7f3;font:17.5px/1.5 system-ui,sans-serif}' +
    '.su-in{max-width:1180px;margin:0 auto;padding:28px 24px;display:grid;grid-template-columns:minmax(0,1.1fr) minmax(300px,.9fr);gap:22px;align-items:start}' +
    '.su h2{margin:0 0 4px;font-size:25.5px;background:linear-gradient(120deg,#b79cff,#ff7ac0);-webkit-background-clip:text;background-clip:text;color:transparent}' +
    '.su-card{border:1px solid #2f2a45;border-radius:14px;padding:14px 16px;margin:10px 0;background:rgba(24,20,38,.8);transition:border-color .25s,transform .25s;animation:su-in .35s both}' +
    '.su-card.on{border-color:#7a4dff;box-shadow:0 0 0 1px rgba(122,77,255,.35),0 8px 30px -12px rgba(122,77,255,.6)}.su-card.ok{border-color:#2f6b52}' +
    '.su-h{display:flex;align-items:center;gap:10px;font-weight:600}.su-n{width:24px;height:24px;border-radius:50%;display:grid;place-items:center;font-size:15px;background:#2a2442;flex:none}' +
    '.su-card.ok .su-n{background:#2f9e6e;color:#04140d}.su-card.on .su-n{background:linear-gradient(120deg,#7a4dff,#ff2e88)}' +
    '.su-tag{margin-left:auto;font-size:14px;opacity:.65}.su-d{margin:6px 0 8px 34px;opacity:.78;font-size:16px}.su-a{margin-left:34px;display:flex;gap:8px;flex-wrap:wrap;align-items:center}' +
    '.su button{padding:7px 14px;border-radius:999px;border:1px solid #3a3358;background:#1d1830;color:#f1effa;font:600 15px system-ui;cursor:pointer;transition:background .15s,border-color .15s,transform .1s}' +
    '.su button:hover{background:#2a2145;border-color:#7a4dff}.su button:active{transform:scale(.96)}.su button.pri{background:linear-gradient(120deg,#7a4dff,#ff2e88);border-color:transparent}' +
    '.su input{padding:8px 12px;border-radius:10px;border:1px solid #3a3358;background:#0f0c1a;color:#f1effa;font:16px ui-monospace,monospace;min-width:240px}' +
    '.su code{background:#0f0c1a;border:1px solid #2f2a45;border-radius:8px;padding:5px 10px;font:16px ui-monospace,monospace}.su-qr{margin:8px 0 0 34px;width:220px;height:220px;border-radius:12px;background:#fff;padding:8px;animation:su-in .4s both}' +
    '.su-err{color:#ff7a8a;font-size:15px;margin:6px 0 0 34px}.su-chat{position:sticky;top:20px;display:flex;flex-direction:column;height:min(640px,calc(100vh - 80px));border:1px solid #2f2a45;border-radius:16px;background:rgba(18,15,30,.9);overflow:hidden}' +
    '.su-msgs{flex:1;overflow:auto;padding:14px;display:flex;flex-direction:column;gap:8px}.su-m{max-width:86%;padding:9px 13px;border-radius:16px;white-space:pre-wrap;word-break:break-word;animation:su-pop .25s both}' +
    '.su-m.g{align-self:flex-start;background:#251f3d;border-bottom-left-radius:4px}.su-m.u{align-self:flex-end;background:linear-gradient(120deg,#6b3df0,#d12a7c);border-bottom-right-radius:4px}.su-m.t{opacity:.6;font-style:italic}' +
    '.su-row{display:flex;gap:8px;padding:10px;border-top:1px solid #2f2a45}.su-row input{flex:1;min-width:0}' +
    '.su-b{display:flex;align-items:center;gap:8px;padding:6px 0;border-bottom:1px solid #261f3b}.su-b label{flex:1}.su-b input,.su-dl input{min-width:0;width:auto}' +
    '.su-dl{max-height:180px;overflow:auto;margin:4px 0 8px 22px;padding:6px 10px;border:1px solid #2f2a45;border-radius:10px;background:#0f0c1a;font-size:15px}.su-dl label{display:block}' +
    '@keyframes su-in{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}@keyframes su-pop{from{opacity:0;transform:scale(.94)}to{opacity:1;transform:none}}' +
    '@media(max-width:860px){.su-in{grid-template-columns:1fr}.su-chat{position:static;height:480px}}@media(prefers-reduced-motion:reduce){.su *{animation:none!important;transition:none!important}}';

  /* pure: which steps exist, which are done, which is the active one (first not done) */
  function steps(kind, s) {
    s = s || {}; var list;
    if (kind === 'tg') list = [{ id: 'tg1', done: !!s.token }, { id: 'tg2', done: !!s.token }, { id: 'tg3', done: !!s.paired }, { id: 'tg4', done: !!s.paired && s.unit === 'active' && !s.off }];
    else if (kind === 'chrome') list = [{ id: 'ch1', done: !!s.launcher }, { id: 'ch2', done: !!s.default_is_mgd }, { id: 'ch3', done: !!s.imported }];
    else list = [{ id: 'wa1', done: !!s.linked || !!s.qr }, { id: 'wa2', done: !!s.linked }, { id: 'wa3', done: !!s.linked }, { id: 'wa4', done: false }];
    var seen = false; list.forEach(function (x) { x.active = !x.done && !seen; if (x.active) seen = true; });
    return list;
  }

  function mount(node, o) {
    o = o || {}; var kind = o.kind === 'wa' || o.kind === 'chrome' ? o.kind : 'tg', S = STR[o.lang === 'en' ? 'en' : 'de'];
    var base = o.api !== undefined ? o.api : (root.location ? root.location.protocol + '//' + root.location.hostname + ':8879' : '');
    var doc = root.document, st = {}, up = true, timer = 0, busy = false, msg = '', err = '';
    if (!doc.getElementById('su-css')) { var sty = doc.createElement('style'); sty.id = 'su-css'; sty.textContent = CSS; doc.head.appendChild(sty); }
    function el(tag, cls, text) { var e = doc.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
    function api(method, path, body) {
      var init = { method: method, headers: { 'X-MGD': '1', 'Content-Type': 'application/json' } }; if (body) init.body = JSON.stringify(body);
      return root.fetch(base + '/setup/' + kind + path, init).then(function (r) { return r.json(); });
    }
    var wrap = el('div', 'su'), inn = el('div', 'su-in'), left = el('div'), chat = el('div', 'su-chat'), msgs = el('div', 'su-msgs'), row = el('div', 'su-row');
    var inp = el('input'); inp.type = 'text'; inp.placeholder = S.ask; inp.setAttribute('aria-label', S.ask);
    var go = el('button', 'pri', S.send); go.type = 'button';
    row.appendChild(inp); row.appendChild(go); chat.appendChild(msgs); chat.appendChild(row);
    inn.appendChild(left); inn.appendChild(chat); wrap.appendChild(inn); node.appendChild(wrap);
    function bubble(text, who) { var b = el('div', 'su-m ' + who, text); msgs.appendChild(b); msgs.scrollTop = msgs.scrollHeight; return b; }
    bubble(S['hi_' + kind], 'g');
    function say() {
      var text = inp.value.trim(); if (!text) return; inp.value = ''; bubble(text, 'u'); var wait = bubble(S.think, 'g t');
      api('POST', '/chat', { text: text }).then(function (r) {
        if (!r.job) { wait.textContent = r.error || S.down; wait.className = 'su-m g'; return; }
        (function poll() { api('GET', '/chat?job=' + encodeURIComponent(r.job)).then(function (p) { if (p.done) { wait.textContent = String(p.answer || '…').replace(/\*\*|`/g, ''); wait.className = 'su-m g'; msgs.scrollTop = msgs.scrollHeight; } else setTimeout(poll, 1500); }).catch(function () { wait.textContent = S.down; wait.className = 'su-m g'; }); })();
      }).catch(function () { wait.textContent = S.down; wait.className = 'su-m g'; });
    }
    go.onclick = say; inp.onkeydown = function (e) { if (e.key === 'Enter') say(); };

    function card(x, i, body) {
      var c = el('div', 'su-card' + (x.done ? ' ok' : x.active ? ' on' : '')), h = el('div', 'su-h');
      h.appendChild(el('span', 'su-n', x.done ? '✓' : String(i + 1))); h.appendChild(el('span', null, S['s_' + x.id])); h.appendChild(el('span', 'su-tag', x.done ? S.done : S.open));
      c.appendChild(h); c.appendChild(el('div', 'su-d', S['d_' + x.id])); var a = el('div', 'su-a'); body(a); if (a.children.length) c.appendChild(a); return c;
    }
    function btn(t, fn, pri) { var b = el('button', pri ? 'pri' : '', t); b.type = 'button'; b.onclick = fn; return b; }
    function link(t, url) { return btn(t, function () { root.open(url, '_blank', 'noopener'); }); }
    function act(method, path, body) { busy = true; err = ''; return api(method, path, body).then(function (r) { if (r.error) err = r.error; busy = false; poll(); return r; }).catch(function () { busy = false; up = false; render(); }); }

    var pend = '', ck = null, sel = {}, opened = {}, ckRes = null, last = '';
    function confirmBtn(a, id, label, q, fn) {
      if (pend !== id) { a.appendChild(btn(label, function () { pend = id; render(); }, true)); return; }
      a.appendChild(el('span', null, q)); a.appendChild(btn(S.no, function () { pend = ''; render(); })); a.appendChild(btn(S.yes, function () { pend = ''; fn(); }, true));
    }
    function loadCk() {
      ck = { loading: true };
      api('GET', '/browsers').then(function (r) { ck = r; r.browsers.forEach(function (b) { sel[b.id] = sel[b.id] || { on: preselect(b), ex: {} }; }); render(); }).catch(function () { ck = null; up = false; render(); });
    }
    function count() {
      var n = 0; if (ck && ck.browsers) ck.browsers.forEach(function (b) { var s = sel[b.id]; if (s && s.on) b.domains.forEach(function (d) { if (!s.ex[d.d]) n += d.n; }); });
      return n;
    }
    function doImport() {
      var selection = []; ck.browsers.forEach(function (b) { var s = sel[b.id]; if (s && s.on) selection.push({ id: b.id, exclude: Object.keys(s.ex).filter(function (k) { return s.ex[k]; }) }); });
      act('POST', '/import', { nonce: ck.nonce, selection: selection }).then(function (r) { ckRes = r; ck = null; loadCk(); });
    }
    function cookieUI(a) {
      a.style.display = 'block';
      if (!ck || ck.loading) { a.appendChild(el('div', 'su-d', S.loading)); return; }
      if (!ck.browsers.length) a.appendChild(el('div', 'su-d', S.nobr));
      ck.browsers.forEach(function (b) {
        var s = sel[b.id], row = el('div', 'su-b'), cb = el('input'), lab = el('label', null, b.browser + ' · ' + b.profile + ' · ' + b.cookies + ' ' + S.cks + ' · ' + b.domains.length + ' ' + S.doms + (b.error ? ' · ' + b.error : ''));
        cb.type = 'checkbox'; cb.checked = s.on; cb.onchange = function () { s.on = cb.checked; render(); }; row.appendChild(cb); row.appendChild(lab);
        row.appendChild(btn(opened[b.id] ? '▴' : '▾', function () { opened[b.id] = !opened[b.id]; render(); })); a.appendChild(row);
        if (opened[b.id]) { var box = el('div', 'su-dl'); b.domains.slice(0, 300).forEach(function (d) { var l = el('label'), c = el('input'); c.type = 'checkbox'; c.checked = !s.ex[d.d]; c.onchange = function () { s.ex[d.d] = !c.checked; render(); }; l.appendChild(c); l.appendChild(doc.createTextNode(' ' + d.d + ' (' + d.n + ')')); box.appendChild(l); }); a.appendChild(box); }
      });
      var n = count(), bar = el('div', 'su-a'); bar.style.margin = '10px 0 0';
      if (n > 0) confirmBtn(bar, 'imp', S.b_ch3 + ' (' + n + ')', S.sure_imp, doImport);
      if (ckRes && !ckRes.error) bar.appendChild(el('span', null, ckRes.imported + ' ' + S.imported + (ckRes.skipped ? ', ' + ckRes.skipped + ' ' + S.skipped : '') + (ckRes.sent > ckRes.imported ? ' (' + ckRes.sent + ' ' + S.sent + ')' : '')));
      if (ckRes && ckRes.error) bar.appendChild(el('span', 'su-err', ckRes.error));
      a.appendChild(bar);
    }

    function render() {
      left.textContent = ''; left.appendChild(el('h2', null, S[kind]));
      if (!up) { left.appendChild(el('div', 'su-err', S.down)); return; }
      steps(kind, st).forEach(function (x, i) {
        left.appendChild(card(x, i, function (a) {
          if (x.id === 'tg1') a.appendChild(link(S.b_tg1, 'https://t.me/BotFather'));
          if (x.id === 'tg2' && !st.token) {
            var t = el('input'); t.type = 'password'; t.placeholder = S.ph_tok; t.autocomplete = 'off'; t.setAttribute('aria-label', S.ph_tok);
            var ok = btn(S.b_tg2, function () { var v = t.value; t.value = ''; act('POST', '/token', { token: v }); }, true);
            t.onkeydown = function (e) { if (e.key === 'Enter') ok.click(); }; a.appendChild(t); a.appendChild(ok);
          }
          if (x.id === 'tg3' && st.token && !st.paired) {
            var line = '/pair ' + st.code; a.appendChild(el('code', null, line));
            a.appendChild(btn(S.copy, function (e) { try { root.navigator.clipboard.writeText(line); e.target.textContent = S.copied; } catch (z) { /* clipboard blocked */ } }));
            if (st.bot) a.appendChild(link(S.b_tg3, 'https://t.me/' + st.bot));
          }
          if (x.id === 'tg4' && st.paired) a.appendChild(btn(st.off ? S.b_on : S.b_off, function () { act('POST', '/off', { on: !st.off }); }));
          if (x.id === 'wa1' && !st.linked) a.appendChild(btn(S.b_wa1, function () { act('POST', '/start'); }, !st.running));
          if (x.id === 'wa4' && st.linked) a.appendChild(btn(S.b_wa4, function () { act('POST', '/test'); }));
          if (x.id === 'ch1' && !st.launcher) a.appendChild(btn(S.b_ch1, function () { act('POST', '/launcher'); }, true));
          if (x.id === 'ch2' && !st.default_is_mgd) confirmBtn(a, 'def', S.b_ch2, S.sure_def, function () { act('POST', '/default').then(function () { act('POST', '/done', { asked_default: true }); }); });
          if (x.id === 'ch3') cookieUI(a);
        }));
        if (kind === 'chrome' && x.id === 'ch3') left.appendChild(btn(S.finish, function () { act('POST', '/done', { asked_import: true }).then(function () { root.dispatchEvent(new root.CustomEvent('mg-open-view', { detail: 'chrome' })); }); }, true));
        if (x.id === 'wa2' && !st.linked && st.running) {
          if (st.qr) { var im = el('img', 'su-qr'); im.alt = 'QR'; im.src = base + '/setup/wa/qr.png?t=' + Math.floor(Date.now() / 3000); left.appendChild(im); } else left.appendChild(el('div', 'su-err', S.wait));
        }
      });
      if (err) left.appendChild(el('div', 'su-err', err));
    }
    function poll() {
      if (!wrap.isConnected) { clearInterval(timer); return; }
      if (kind === 'chrome' && !ck && up) loadCk();
      api('GET', '/state').then(function (s) {
        var sig = JSON.stringify(s) + (s.qr ? Math.floor(Date.now() / 3000) : '') + up;      // re-render only when something changed (keeps open lists and inputs stable)
        up = true; st = s; if (sig !== last) { last = sig; render(); }
      }).catch(function () { up = false; last = ''; render(); });
    }
    setTimeout(poll, 50); timer = setInterval(function () { if (!busy && !(doc.activeElement && doc.activeElement.type === 'password' && doc.activeElement.value)) poll(); }, 2500);
    return { stop: function () { clearInterval(timer); } };
  }
  // only the profile Chrome last used is ticked: two ticked profiles logged in to one site with different accounts break that login
  function preselect(b) { return !!b.suggested && b.cookies > 0; }
  root.MGSetup = { mount: mount, steps: steps, STR: STR, preselect: preselect };
  if (typeof module !== 'undefined') module.exports = root.MGSetup;
})(typeof window !== 'undefined' ? window : globalThis);
