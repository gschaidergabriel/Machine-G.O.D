/* Machine God Desk: front end logic. Network: same-origin /api/*, /static/* and the read-only /hostapi/* only. Needs mdRender (md.js), MgdConn (conn.js), MgdLage (lage.js) and createStore (store.js) loaded before. */
(function () {
  'use strict';
  var $ = function (s) { return document.querySelector(s); };
  var el = function (tag, cls, txt) { var e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };

  var store;
  try { store = createStore(window.localStorage, 'mgdesk.v1'); } catch (e) { store = createStore(null, 'mgdesk.v1'); }

  var runs = {};           // session id -> {job, after, timer, t0, fails}
  var openTools = {};      // "<sid>:<index>" -> true (expanded tool cards)
  var stick = true;        // auto-scroll to bottom
  var curId = null;        // session shown
  var lastSent = '';
  var classicPort = (document.querySelector('meta[name="mgd-gui-port"]') || {}).content || '';
  var errors = {};         // session id -> {text, retry}
  var sending = {};        // session id -> true while the send request is in flight
  var conn = { key: 'pruefe', fails: 0, timer: null, nextAt: 0, sum: null, seenReady: false };

  /* ---------- api ---------- */
  // Always resolves with an object. On trouble: {error: <German text for humans>, raw, kind: net|timeout|vm|auth|http, status}. Never throws, never hangs (timeouts).
  function api(path, opt) {
    opt = opt || {};
    var h = {}, body, ctl = typeof AbortController !== 'undefined' ? new AbortController() : null, tm;
    if (opt.post) { h['X-MGD'] = '1'; if (opt.body !== undefined) { h['Content-Type'] = 'application/json'; body = JSON.stringify(opt.body); } }
    if (ctl) tm = setTimeout(function () { ctl.abort(); }, opt.timeout || (opt.post ? 30000 : 15000));
    var fail = function (e) {
      clearTimeout(tm);
      var to = !!e && e.name === 'AbortError', kind = to ? 'timeout' : 'net';
      return { error: MgdConn.humanError('', 0, kind), raw: to ? 'timeout' : 'network', kind: kind, status: 0 };
    };
    return fetch(path, { method: opt.post ? 'POST' : 'GET', headers: h, body: body, cache: 'no-store', signal: ctl ? ctl.signal : undefined }).then(function (r) {
      return r.text().then(function (t) {
        clearTimeout(tm);
        var j; try { j = JSON.parse(t); } catch (e) { j = { error: MgdConn.clean(t, 200) || ('HTTP ' + r.status) }; }
        if (!j || typeof j !== 'object' || Array.isArray(j)) j = { error: 'Unerwartete Antwort (HTTP ' + r.status + ')' };
        if (!r.ok && !j.error) j.error = 'HTTP ' + r.status;
        if (j.error) {
          j.raw = String(j.error); j.status = r.status;
          j.kind = (r.status === 502 || r.status === 503 || r.status === 504) ? 'vm' : (r.status === 401 || r.status === 403) ? 'auth' : 'http';
          j.error = MgdConn.humanError(j.raw, r.status, j.kind);
        }
        return j;
      });
    }).catch(fail);
  }

  /* ---------- helpers ---------- */
  function ago(ts) {
    var s = Math.max(0, (Date.now() - ts) / 1000);
    if (s < 45) return 'now';
    if (s < 3600) return Math.round(s / 60) + 'm';
    if (s < 86400) return Math.round(s / 3600) + 'h';
    return Math.round(s / 86400) + 'd';
  }
  function toast(t) { var e = $('#toast'); e.textContent = t; e.classList.add('show'); clearTimeout(toast.t); toast.t = setTimeout(function () { e.classList.remove('show'); }, 2200); }
  function activeId() { var a = store.getActive(); return a && typeof a === 'object' ? a.id : a; }
  function sess(id) { return id ? store.get(id) : null; }
  function isRunning(id) { return !!runs[id]; }
  var LOGO = '<svg viewBox="0 0 32 32" width="100%" height="100%" fill="none" stroke="#ef5359" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="M16 3c-6.1 0-10 4-10 9.4 0 3.2 1.4 5.4 3.4 6.8V25h13.2v-5.8c2-1.4 3.4-3.6 3.4-6.8C26 7 22.100 3 16 3z"/><path d="M12 25v3M16 25v3M20 25v3"/><circle cx="12" cy="13" r="2.200" fill="#a72b32" stroke="none"/><circle cx="20" cy="13" r="2.200" fill="#a72b32" stroke="none"/><path d="M16 15.500l-1.500 3h3z" fill="#ef5359" stroke="none"/></svg>';

  /* ---------- sidebar ---------- */
  function renderList() {
    var box = $('#sess'), q = $('#q').value.trim();
    var items = q ? store.search(q) : store.list();
    box.textContent = '';
    if (!items.length) { box.appendChild(el('div', 'empty-list', q ? 'No session matches.' : 'No sessions yet.')); return; }
    items.sort(function (a, b) { return b.updated - a.updated; });
    items.forEach(function (s) {
      var row = el('div', 'si' + (s.id === curId ? ' on' : '')); row.setAttribute('role', 'listitem'); row.tabIndex = 0;
      if (isRunning(s.id)) row.appendChild(el('span', 'dot'));
      row.appendChild(el('span', 'tt', s.title));
      row.appendChild(el('span', 'tm', ago(s.updated)));
      var acts = el('span', 'acts');
      var rn = el('button', 'ib'); rn.setAttribute('aria-label', 'Rename'); rn.title = 'Rename'; rn.innerHTML = '<svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M2 14l3-.8 8-8-2.200-2.200-8 8z"/></svg>';
      rn.onclick = function (e) { e.stopPropagation(); var t = prompt('Rename session', s.title); if (t != null) { store.rename(s.id, t); refresh(); } };
      var dl = el('button', 'ib'); dl.setAttribute('aria-label', 'Delete'); dl.title = 'Delete'; dl.innerHTML = '<svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M3 4h10M6 4V2.500h4V4M4.500 4l.6 9.500h5.800l.6-9.500"/></svg>';
      dl.onclick = function (e) { e.stopPropagation(); removeSession(s.id); };
      acts.appendChild(rn); acts.appendChild(dl); row.appendChild(acts);
      row.onclick = function () { select(s.id); if (window.innerWidth <= 900) document.body.classList.add('sb-closed'); };
      row.onkeydown = function (e) {
        if (e.target !== row) return;
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select(s.id); }
        else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); var n = e.key === 'ArrowDown' ? row.nextElementSibling : row.previousElementSibling; if (n && n.tabIndex === 0) n.focus(); }
        else if (e.key === 'Delete') { e.preventDefault(); removeSession(s.id); }
      };
      box.appendChild(row);
    });
  }
  function removeSession(id) {
    var s = sess(id); if (!s) return;
    if (!confirm('Delete "' + s.title + '"?')) return;
    stopPoll(id, true);
    store.remove(id);
    var a = activeId();
    if (id === curId) { curId = a || null; if (!curId) { curId = store.create().id; } store.setActive(curId); }
    renderAll(true);
  }

  /* ---------- transcript ---------- */
  var col = $('#col'), tr = $('#tr');
  function nearBottom() { return tr.scrollHeight - tr.scrollTop - tr.clientHeight < 80; }
  function toBottom() { tr.scrollTop = tr.scrollHeight; stick = true; $('#jump').classList.remove('show'); }
  tr.addEventListener('scroll', function () { stick = nearBottom(); $('#jump').classList.toggle('show', !stick); });
  $('#jump').onclick = toBottom;

  function toolParts(text) {
    var m = /^(\S+)\s?([\s\S]*)$/.exec(text || '');
    var name = m ? m[1] : 'tool', args = m ? m[2] : '', sum = args;
    try {
      var o = JSON.parse(args);
      sum = o.command || o.file_path || o.path || o.pattern || o.url || o.query || o.description || Object.keys(o).map(function (k) { return k + '=' + String(o[k]).slice(0, 40); }).join(' ');
    } catch (e) { /* args are cut at ~200 chars by the server, so JSON often does not parse */ sum = args.replace(/^\{"?\w+"?:\s*"?/, ''); }
    return { name: name, args: args, sum: String(sum).replace(/\s+/g, ' ').slice(0, 140) };
  }
  function toolCard(sid, idx, m) {
    var p = toolParts(m.text), key = sid + ':' + idx;
    var c = el('div', 'tool' + (openTools[key] ? ' open' : ''));
    var b = el('button'); b.setAttribute('aria-expanded', openTools[key] ? 'true' : 'false');
    b.innerHTML = '<svg class="chev" width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M4 2l4 4-4 4"/></svg>';
    b.appendChild(el('span', 'nm', p.name)); b.appendChild(el('span', 'sm', p.sum));
    b.onclick = function () { openTools[key] = !openTools[key]; c.classList.toggle('open'); b.setAttribute('aria-expanded', openTools[key] ? 'true' : 'false'); };
    c.appendChild(b); c.appendChild(el('pre', null, p.args));
    return c;
  }
  function bubble(m) {
    var w, d;
    if (m.role === 'user') { w = el('div', 'msg user'); d = el('div', 'b', m.text); w.appendChild(d); return w; }
    w = el('div', 'msg asst');
    var av = el('div', 'av'); av.innerHTML = LOGO; av.firstChild.style.width = '18px'; av.firstChild.style.height = '18px';
    d = el('div', 'md'); d.innerHTML = mdRender(m.text);
    w.appendChild(av); w.appendChild(d); return w;
  }
  function hero() {
    var h = el('div', 'hero'); var lg = el('div', 'lg'); lg.innerHTML = LOGO; h.appendChild(lg);
    h.appendChild(el('h1', null, 'What should Machine God work on?'));
    var chips = el('div', 'chips');
    ['Explain what this machine is doing right now', 'Find large files in my home folder', 'Summarize the project in the current folder', 'Write a script that backs up my documents'].forEach(function (t) {
      var b = el('button', null, t); b.onclick = function () { sendText(t); }; chips.appendChild(b);
    });
    h.appendChild(chips); return h;
  }
  function renderTranscript() {
    var s = sess(curId); col.textContent = '';
    if (!s) return;
    if (!s.msgs.length && !isRunning(curId) && !errors[curId]) col.appendChild(hero());
    s.msgs.forEach(function (m, i) {
      if (m.role === 'tool') col.appendChild(toolCard(s.id, i, m));
      else if (m.role === 'error') col.appendChild(banner(m.text, false));
      else col.appendChild(bubble(m));
    });
    if (errors[curId]) col.appendChild(banner(errors[curId].text, true));
    if (isRunning(curId)) {
      var w = el('div', 'working'); w.appendChild(el('span', 'spin')); w.appendChild(el('span', null, runs[curId].stopping ? 'Stopping…' : 'Working…')); var t = el('span', null, ''); t.id = 'elapsed'; w.appendChild(t); col.appendChild(w); tickElapsed();
    }
    if (stick) toBottom();
  }
  function banner(text, withRetry) {
    var b = el('div', 'banner'); b.setAttribute('role', 'alert'); b.appendChild(el('span', 'tx', text));
    if (withRetry) {
      var r = el('button', null, 'Retry'); r.onclick = function () { var e = errors[curId]; delete errors[curId]; if (e && e.retry) e.retry(); }; b.appendChild(r);
      var x = el('button', 'x', '×'); x.setAttribute('aria-label', 'Fehlermeldung schließen'); x.title = 'Schließen'; x.onclick = function () { delete errors[curId]; renderTranscript(); renderBar(); }; b.appendChild(x);
    }
    return b;
  }
  function tickElapsed() {
    var e = $('#elapsed'), r = runs[curId];
    if (e && r) e.textContent = Math.round((Date.now() - r.t0) / 1000) + ' s' + (r.waiting ? ' · Verbindung unterbrochen, versuche es weiter…' : (Date.now() - r.t0 > 45000 ? ' · dauert gerade länger (VM unter Last). Du kannst weiterarbeiten, die Antwort erscheint hier.' : ''));
  }
  setInterval(function () { tickElapsed(); renderListTimes(); tickNet(); lageAge(); }, 1000);
  var lastListT = 0;
  function renderListTimes() { if (Date.now() - lastListT > 30000) { lastListT = Date.now(); renderList(); } }

  /* ---------- header / composer state ---------- */
  var ICON_SEND = '<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M8 13V3M3.500 7.500 8 3l4.500 4.500"/></svg>';
  var ICON_STOP = '<svg width="14" height="14" viewBox="0 0 14 14" fill="currentColor"><rect x="2.500" y="2.500" width="9" height="9" rx="1.500"/></svg>';
  function renderBar() {
    var s = sess(curId), run = isRunning(curId), snd = !!sending[curId], stopping = run && runs[curId].stopping;
    $('#ttl').textContent = s ? s.title : '';
    var ch = $('#chip');
    ch.textContent = snd ? 'sende…' : stopping ? 'stoppe…' : run ? (runs[curId].waiting ? 'verbinde neu…' : runs[curId].queued ? 'wartet' : 'arbeitet') : 'bereit';
    ch.className = 'chip' + (run || snd ? ' work' : '') + (stopping || (run && runs[curId].waiting) ? ' busy' : '');
    var b = $('#bSend');
    b.classList.toggle('stop', run && !snd); b.classList.toggle('wait', snd || stopping);
    b.title = snd ? 'Sending…' : stopping ? 'Stopping…' : run ? 'Stop (Esc)' : 'Send (Enter)';
    b.setAttribute('aria-label', snd ? 'Sending' : stopping ? 'Stopping' : run ? 'Stop' : 'Send');
    b.innerHTML = (snd || stopping) ? '<span class="spin"></span>' : run ? ICON_STOP : ICON_SEND;
    b.disabled = snd || stopping || (!run && !$('#inp').value.trim());
    $('#inp').setAttribute('aria-busy', run || snd ? 'true' : 'false');
    renderActivity();
  }
  function renderAll(scroll) { renderList(); renderBar(); renderTranscript(); if (scroll) toBottom(); }
  function refresh() { renderList(); renderBar(); }
  function autosize() { var i = $('#inp'); i.style.height = 'auto'; i.style.height = Math.min(240, i.scrollHeight) + 'px'; $('#bSend').disabled = !!sending[curId] || (!isRunning(curId) && !i.value.trim()); }

  function select(id) {
    if (!sess(id)) return;
    curId = id; store.setActive(id); stick = true; renderAll(true); $('#inp').focus();
  }
  function newSession() {
    var cur = sess(curId);
    if (cur && !cur.msgs.length && !isRunning(curId)) { $('#inp').focus(); return; } // reuse the empty one
    var s = store.create(); curId = s.id; stick = true; renderAll(true); $('#inp').focus();
  }

  /* ---------- run loop ---------- */
  function startPoll(id, job, after) {
    stopPoll(id, false);
    runs[id] = { job: job, after: after || 0, t0: Date.now(), fails: 0, queued: false, timer: null };
    store.setJob(id, job);
    schedule(id, 100);
    if (id === curId) { renderBar(); renderTranscript(); }
    renderList();
  }
  function stopPoll(id, silent) {
    var r = runs[id]; if (!r) return;
    clearTimeout(r.timer); delete runs[id];
    if (!silent) { store.setJob(id, null); }
  }
  function schedule(id, ms) { var r = runs[id]; if (r) r.timer = setTimeout(function () { poll(id); }, ms); }
  function finish(id, err) {
    stopPoll(id, false);
    if (document.hidden) { try { document.title = '✓ Antwort fertig · Machine God'; } catch (e) {} }
    if (err) errors[id] = { text: err, retry: function () { sendText(lastSent, id); } };
    if (id === curId) { renderBar(); renderTranscript(); }
    renderList();
  }
  var autoRetried = {};
  function poll(id) {
    var r = runs[id]; if (!r) return;
    api('/api/chat/poll?job=' + encodeURIComponent(r.job) + '&after=' + r.after).then(function (d) {
      if (runs[id] !== r) return; // replaced or stopped meanwhile
      if (d.error) {
        if (d.kind === 'net' || d.kind === 'timeout' || d.kind === 'vm') {   // connection trouble: keep trying with backoff for up to 3 minutes before giving up
          r.down = r.down || Date.now(); r.netFails = (r.netFails || 0) + 1; r.waiting = true;
          if (/unknown job|not found|no such/i.test(d.raw || '')) return finish(id, 'Der Lauf ist nicht mehr da (die VM wurde vermutlich neu gestartet). Nachricht erneut senden.');
          if (Date.now() - r.down > 180000) return finish(id, 'Die Verbindung war über 3 Minuten weg, der Lauf ging verloren. ' + d.error);
          renderBarSoft(id); if (id === curId) tickElapsed();
          probeSoon();
          return schedule(id, MgdConn.nextDelay(r.netFails));
        }
        r.fails++;
        if (d.status === 404 || /unknown job|not found|no such/i.test(d.raw || d.error)) return finish(id, 'Der Lauf ist nicht mehr da (die VM wurde vermutlich neu gestartet). Nachricht erneut senden.');
        if (r.fails > 8) return finish(id, 'Der Lauf ist verloren: ' + d.error);
        return schedule(id, 1500);
      }
      r.fails = 0; r.netFails = 0; r.down = 0; r.waiting = false; r.queued = d.state === 'queued';
      var evs = d.events || [], changed = false;
      evs.forEach(function (e) {
        if (/agent bridge did not initiali|harness exited \(code 22\)/i.test(String(e.text || ''))) { e.text = 'Die Maschine ist noch nicht ganz bereit (Startphase oder hohe Last). Ich versuche es gleich automatisch noch einmal.'; r.notReady = true; }
        if (e.kind === 'text') { store.appendToLast(id, e.text); changed = true; }
        else if (e.kind === 'tool') { store.addMsg(id, { role: 'tool', text: e.text }); changed = true; }
        else if (e.kind === 'result') {
          var s = sess(id), last = s && s.msgs[s.msgs.length - 1];
          // the final answer repeats the last text block: show it only if it is new
          if (!(last && last.role === 'assistant' && String(last.text).replace(/\s+/g, '') === String(e.text).replace(/\s+/g, ''))) { store.addMsg(id, { role: 'assistant', text: e.text }); changed = true; }
        }
      });
      if (typeof d.next === 'number') r.after = d.next;
      if (changed && id === curId) renderTranscript();
      if (changed) renderActivity();
      renderBarSoft(id);
      if (d.done || /^(done|cancelled|error|timeout)$/.test(d.state || '')) {
        var msg = d.state === 'error' ? 'The run failed' + (d.detail ? ': ' + d.detail : '.') : d.state === 'timeout' ? 'The run hit the time limit (15 min).' : d.state === 'cancelled' ? null : null;
        if (d.state === 'cancelled') store.addMsg(id, { role: 'error', text: 'Run stopped.' });
        finish(id, msg);
        if (r.notReady && !autoRetried[id]) { autoRetried[id] = true; setTimeout(function () { if (!isRunning(id) && !sending[id]) postSend(lastSent, id); }, 12000); }
        else if (!r.notReady) delete autoRetried[id];
        return;
      }
      schedule(id, 600);
    });
  }
  function renderBarSoft(id) { if (id === curId) renderBar(); }

  function sendText(text, id) {
    text = (text || '').trim(); if (!text) return;
    id = id || curId;
    if (isRunning(id) || sending[id]) { toast('A run is active in this session. Stop it first.'); return; }
    lastSent = text; delete errors[id];
    store.addMsg(id, { role: 'user', text: text });
    if (id === curId) { stick = true; renderAll(true); }
    postSend(text, id);
  }
  // one send request; also used by Retry (which must not add the user message a second time)
  function postSend(text, id) {
    if (sending[id]) return;
    sending[id] = true; if (id === curId) { renderBar(); renderTranscript(); }
    api('/api/chat/send', { post: true, body: { text: text, conv: id } }).then(function (d) {
      delete sending[id];
      if (d.error || !d.job) { errors[id] = { text: d.error || 'Der Server hat keine Job-Nummer geliefert.', retry: function () { postSend(text, id); } }; if (d.kind === 'net' || d.kind === 'vm' || d.kind === 'timeout') probeSoon(); if (id === curId) { renderBar(); renderTranscript(); } return; }
      startPoll(id, d.job, 0);
      if (d.queued && runs[id]) runs[id].queued = true;
      renderBar();
    });
  }
  function stopRun() {
    var r = runs[curId]; if (!r || r.stopping) return;
    r.stopping = true; renderBar();
    api('/api/chat/cancel', { post: true, body: { job: r.job } }).then(function (d) { if (d.error) { toast(d.error); if (runs[curId] === r) { r.stopping = false; renderBar(); } } });
  }
  function onSend() { if (sending[curId]) return; if (isRunning(curId)) return stopRun(); var i = $('#inp'), t = i.value; if (!t.trim()) return; i.value = ''; autosize(); sendText(t); }

  /* ---------- models / auth ---------- */
  var modelsOk = false;
  function loadModels() {
    var sel = $('#mdl');
    if (!modelsOk) { sel.textContent = ''; sel.appendChild(new Option('Modelle laden…', '')); sel.disabled = true; }
    api('/api/models').then(function (d) {
      if (d.error || !d.groups) { if (!modelsOk) { sel.textContent = ''; sel.appendChild(new Option('Modelle nicht verfügbar', '')); sel.disabled = true; sel.title = d.error || ''; } return; }
      modelsOk = true; sel.title = 'Model'; sel.textContent = '';
      d.groups.forEach(function (g) {
        var og = document.createElement('optgroup'); og.label = g.group;
        (g.models || []).forEach(function (m) { if (m.usable === false) return; var o = new Option(m.id + (m.usable === false ? ' (n/a)' : ''), m.id); o.disabled = m.usable === false; og.appendChild(o); });
        sel.appendChild(og);
      });
      sel.value = d.current; sel.disabled = false; $('#stLab').dataset.model = d.current; renderStatus();
    });
  }
  $('#mdl').onchange = function () {
    var v = this.value;
    api('/api/model?set=' + encodeURIComponent(v), { post: true }).then(function (d) { if (d.error) toast(d.error); else { toast('Model: ' + v); $('#stLab').dataset.model = v; renderStatus(); } });
  };
  var authState = null;
  function loadAuth() {
    api('/api/auth').then(function (d) { authState = d.error ? { error: d.error } : d; renderStatus(); });
  }
  function renderStatus() {
    var a = authState, dot = $('#stDot'), lab = $('#stLab'), m = lab.dataset.model || '';
    var sum = conn.sum;
    if (sum && sum.key !== 'bereit' && sum.key !== 'omnigetrennt' && sum.key !== 'pruefe') { dot.className = 'st ' + (sum.level === 'warn' ? 'warn' : 'bad'); lab.textContent = sum.label; return; }
    if (!a) { lab.textContent = 'connecting…'; return; }
    if (a.error) { dot.className = 'st bad'; lab.textContent = 'Machine God offline'; lab.title = a.error; return; }
    lab.title = '';
    var ok = a.effective === 'omni' ? a.omnibrain_ok : true;
    dot.className = 'st ' + (ok ? 'ok' : 'bad');
    lab.textContent = (a.effective === 'omni' ? 'Omni Brain ' + (ok ? 'ok' : 'down') : 'Subscription') + (m ? ' · ' + m : '');
    $('#hint').textContent = ok ? '' : 'Omni-Brain getrennt: Antworten schlagen fehl';
  }

  /* ---------- connection monitor: desk server / VM / Omni-Brain, auto reconnect with backoff ---------- */
  function connDown() { return !!conn.sum && (conn.sum.key === 'deskaus' || conn.sum.key === 'vmaus'); }   // nothing to ask while the desk server or the VM is off: no request storm, no console spam
  function connPill(sum) {
    var b = $('#conn'); b.className = 'conn ' + (sum.level === 'off' ? '' : sum.level);
    $('#connTx').textContent = sum.label;
  }
  function renderNetbar() {
    var sum = conn.sum, bar = $('#netbar');
    var show = sum && sum.key !== 'bereit' && sum.key !== 'pruefe';
    bar.classList.toggle('show', !!show);
    if (!show) { $('#howto').classList.remove('show'); $('#bHow').setAttribute('aria-expanded', 'false'); return; }
    $('#netTx').textContent = sum.label + '. ' + sum.hint;
    $('#bHow').style.display = sum.cmd ? '' : 'none';
    $('#netCmd').textContent = sum.cmd || '';
    $('#howTx').textContent = 'Im Terminal (Strg+Alt+T) eingeben und Enter drücken:';
    tickNet();
  }
  function tickNet() {
    var n = $('#netNx'); if (!n) return;
    var left = conn.nextAt ? Math.max(0, Math.round((conn.nextAt - Date.now()) / 1000)) : 0;
    n.textContent = conn.checking ? 'prüfe…' : (conn.sum && conn.sum.key !== 'bereit' && conn.nextAt ? 'nächster Versuch in ' + left + ' s' : '');
  }
  function setConn(sum) {
    var prev = conn.sum ? conn.sum.key : null, ready = function (k) { return k === 'bereit' || k === 'omnigetrennt'; };
    conn.sum = sum; connPill(sum); renderNetbar(); renderStatus();
    if (prev !== sum.key) { var h = $('#conn'); h.title = sum.hint || ('Verbindung: ' + sum.label); }
    if (ready(sum.key)) {
      var first = !conn.seenReady; conn.seenReady = true;
      if (prev && !ready(prev)) onReconnected(); else if (first) { loadModels(); loadAuth(); }
    }
  }
  function onReconnected() {
    toast('Verbindung wieder da');
    loadModels(); loadAuth(); loadOrgans(); lageFetch(true); reloadConsole();
    Object.keys(runs).forEach(function (id) { var r = runs[id]; if (r && r.waiting) { clearTimeout(r.timer); schedule(id, 100); } });
  }
  function probe() {
    clearTimeout(conn.timer); if (conn.checking) return; conn.checking = true; tickNet();
    api('/hostapi/desk', { timeout: 6000 }).then(function (d) {
      var p;
      if (d.status === 404) {                   // older desk server without /hostapi/desk: judge by /api/auth alone
        return api('/api/auth', { timeout: 6000 }).then(function (a) { return { desk: true, gui: a.error ? (a.kind === 'net' ? null : 'startet') : 'bereit', auth: a }; });
      }
      if (d.error) return { desk: false };
      p = { desk: true, gui: MgdConn.guiState(d.gui) };
      if (p.gui !== 'bereit') return p;
      return api('/api/auth', { timeout: 6000 }).then(function (a) { p.auth = a; authState = a.error ? { error: a.error } : a; return p; });
    }).then(function (p) {
      conn.checking = false;
      var sum = MgdConn.summarize(p);
      if (p.desk === false || sum.key === 'vmaus' || sum.key === 'startet') conn.fails++; else conn.fails = 0;
      setConn(sum);
      var d = MgdConn.nextDelay(conn.fails, 6000); if (document.hidden) d = Math.max(d, 20000);
      conn.nextAt = Date.now() + d; conn.timer = setTimeout(probe, d); tickNet();
    });
  }
  function probeSoon() { if (conn.checking) return; clearTimeout(conn.timer); conn.timer = setTimeout(probe, 300); }
  document.addEventListener('visibilitychange', function () { if (!document.hidden) probeSoon(); });
  window.addEventListener('online', probeSoon);
  $('#bHow').onclick = function () { var h = $('#howto'), on = !h.classList.contains('show'); h.classList.toggle('show', on); this.setAttribute('aria-expanded', on ? 'true' : 'false'); };
  $('#bCopy').onclick = function () {
    var t = $('#netCmd').textContent, b = this;
    if (navigator.clipboard && t) navigator.clipboard.writeText(t).then(function () { b.textContent = 'Kopiert'; setTimeout(function () { b.textContent = 'Befehl kopieren'; }, 1400); }, function () { toast('Kopieren nicht möglich: bitte den Befehl abtippen'); });
    else toast('Kopieren nicht möglich: bitte den Befehl abtippen');
  };
  $('#conn').onclick = function () { toggleRp(true); openTab('lage'); $('#t-lage').focus(); };

  /* ---------- right pane ---------- */
  function renderActivity() {
    var p = $('#p-act'); if (!document.body.classList.contains('rp-open')) return;
    var s = sess(curId); p.textContent = '';
    var tools = s ? s.msgs.filter(function (m) { return m.role === 'tool'; }).reverse() : [];
    if (!tools.length) { p.appendChild(el('div', 'note', 'No tool calls in this session yet.')); return; }
    tools.forEach(function (m) {
      var t = toolParts(m.text), a = el('div', 'act'), h = el('div', 'h');
      h.appendChild(el('span', 'n', t.name)); h.appendChild(el('span', null, new Date(m.ts).toLocaleTimeString()));
      a.appendChild(h); a.appendChild(el('div', 'd', t.sum)); p.appendChild(a);
    });
  }
  function kvRows(box, o, prefix) {
    Object.keys(o).forEach(function (k) {
      var v = o[k];
      if (v && typeof v === 'object' && !Array.isArray(v)) { box.appendChild(el('div', 'sec', prefix + k)); kvRows(box, v, ''); }
      else { box.appendChild(el('div', 'k', k)); box.appendChild(el('div', 'v', Array.isArray(v) ? (v.length ? v.join(', ') : '[]') : String(v))); }
    });
  }
  function loadOrgans() {
    if (connDown()) return;
    if (!document.body.classList.contains('rp-open') || !$('#p-org').classList.contains('on')) return;
    api('/api/gwt/status').then(function (d) {
      var p = $('#p-org'); p.textContent = '';
      if (d.error) { p.appendChild(el('div', 'note', 'Organ status unavailable: ' + d.error)); return; }
      var g = el('div', 'kv'); kvRows(g, d, ''); p.appendChild(g);
    });
  }
  var TABS = ['act', 'org', 'lage', 'con'];
  function openTab(t) {
    document.querySelectorAll('.tabs [role=tab]').forEach(function (b) { var on = b.dataset.t === t; b.classList.toggle('on', on); b.setAttribute('aria-selected', on ? 'true' : 'false'); b.tabIndex = on ? 0 : -1; });
    TABS.forEach(function (x) { $('#p-' + x).classList.toggle('on', x === t); });
    if (t === 'act') renderActivity();
    if (t === 'org') loadOrgans();
    if (t === 'lage') lageFetch(true);
    if (t === 'con') loadConsole();
  }
  function consoleUrl() { return location.port === '8861' ? '/' : (classicPort && /^\d+$/.test(classicPort) ? 'http://' + location.hostname + ':' + classicPort + '/' : ''); }
  function loadConsole() {
    var p = $('#p-con'); if (p.firstChild) return;
    var u = consoleUrl();
    if (!u) { p.appendChild(el('div', 'note', 'The classic console is not available here.')); return; }
    var f = document.createElement('iframe'); f.src = u; f.title = 'Classic console'; p.appendChild(f);
  }
  function reloadConsole() { var f = document.querySelector('#p-con iframe'); if (f) f.src = f.src; }   // the classic console loses its bridge when the VM restarts

  /* ---------- Systemlage (read-only cockpit, polled every 7 s while visible) ---------- */
  var LAGE_SRC = { auth: '/api/auth', okulus: '/api/gwt/okulus', vorstufe: '/api/gwt/vorstufe', vorfilter: '/api/gwt/vorfilter', devices: '/api/retina/devices', kanaele: '/api/kanaele', inhalt: '/api/inhalt', kamera: '/api/kamera/status', route: '/hostapi/route', chatgpt: '/hostapi/chatgpt', db: '/api/export/info' };
  var lage = { busy: false, at: 0, els: {}, sig: {}, built: false, skip: {}, last: {} };
  var LV_WORD = { ok: 'OK', warn: 'Achtung', bad: 'Fehler', off: 'keine Daten' };
  function lageActive() { return document.body.classList.contains('rp-open') && $('#p-lage').classList.contains('on') && !document.hidden; }
  function lageSkeleton() {
    var p = $('#p-lage'); if (lage.built) return; lage.built = true; p.textContent = '';
    var h = el('div', 'lhead'); h.appendChild(el('span', 'ov', 'Systemlage lädt…')); h.firstChild.id = 'lov'; h.appendChild(el('span', 'sp')); h.appendChild(el('span', null, '')); h.lastChild.id = 'lage-age';
    var b = el('button', null, 'Jetzt prüfen'); b.onclick = function () { lageFetch(true); }; h.appendChild(b); p.appendChild(h);
    var box = el('div'); box.id = 'lbox'; p.appendChild(box);
    box.appendChild(el('div', 'ld', 'Kacheln werden geladen…'));
  }
  function lageTile(t) {
    var box = $('#lbox'), e = lage.els[t.id];
    if (!e) {
      e = el('section', 'tile'); e.setAttribute('aria-labelledby', 'lh-' + t.id);
      var th = el('div', 'th'), h3 = el('h3'); h3.id = 'lh-' + t.id; th.appendChild(h3); th.appendChild(el('span', 'bd')); e.appendChild(th);
      e.appendChild(el('p')); var d = el('details'); d.appendChild(el('summary', null, 'Zahlen')); d.appendChild(el('div', 'kv')); e.appendChild(d);
      lage.els[t.id] = e; box.appendChild(e);
    }
    e.className = 'tile lv-' + t.level;
    e.querySelector('h3').textContent = t.title;
    var bd = e.querySelector('.bd'); bd.textContent = LV_WORD[t.level] || t.level;
    e.querySelector('p').textContent = t.text;
    var sig = JSON.stringify(t.rows);
    if (lage.sig[t.id] !== sig) {
      lage.sig[t.id] = sig; var kv = e.querySelector('.kv'); kv.textContent = '';
      t.rows.forEach(function (r) { kv.appendChild(el('div', 'k', String(r[0]))); kv.appendChild(el('div', 'v', String(r[1]))); });
    }
    e.querySelector('details').style.display = t.rows.length ? '' : 'none';
  }
  function lageFetch(force) {
    if (lage.busy || connDown() || (!force && !lageActive())) return;
    lageSkeleton(); lage.busy = true;
    var keys = Object.keys(LAGE_SRC);
    // a source that answered 404 (endpoint not in this VM image) or 502 (host service not running) is asked again only once a minute: no console spam
    Promise.all(keys.map(function (k) {
      if (lage.skip[k] > Date.now() && lage.last[k]) return Promise.resolve(lage.last[k]);
      return api(LAGE_SRC[k], { timeout: 8000 }).then(function (r) {
        if (r.error && (r.status === 404 || (/^\/hostapi\//.test(LAGE_SRC[k]) && (r.status === 502 || r.status === 503)))) lage.skip[k] = Date.now() + 60000; else delete lage.skip[k];
        lage.last[k] = r; return r;
      });
    })).then(function (rs) {
      lage.busy = false; var data = {}; keys.forEach(function (k, i) { data[k] = rs[i]; });
      var tiles = MgdLage.buildTiles(data), ov = MgdLage.overall(tiles), c = ov.counts;
      if (!$('#lbox')) return;
      var first = $('#lbox').querySelector('.ld'); if (first) first.remove();
      tiles.forEach(lageTile);
      lage.at = Date.now();
      var o = $('#lov'); o.textContent = c.bad ? c.bad + ' Fehler, ' + c.warn + ' Achtung' : c.warn ? c.warn + ' Achtung' : 'Alles in Ordnung'; o.style.color = c.bad ? 'var(--red)' : c.warn ? 'var(--warn)' : 'var(--ok)';
      if (c.off) o.textContent += ' · ' + c.off + ' ohne Daten';
      $('#p-lage').setAttribute('aria-busy', 'false'); lageAge();
    });
  }
  function lageAge() { var a = $('#lage-age'); if (a && lage.at) a.textContent = 'aktualisiert vor ' + Math.max(0, Math.round((Date.now() - lage.at) / 1000)) + ' s'; }
  setInterval(function () { lageFetch(false); }, 7000);
  document.querySelectorAll('.tabs [role=tab]').forEach(function (b) {
    b.onclick = function () { openTab(b.dataset.t); };
    b.onkeydown = function (e) {
      var i = TABS.indexOf(b.dataset.t), n = e.key === 'ArrowRight' ? i + 1 : e.key === 'ArrowLeft' ? i - 1 : e.key === 'Home' ? 0 : e.key === 'End' ? TABS.length - 1 : -1;
      if (n < 0) return; e.preventDefault(); n = (n + TABS.length) % TABS.length; openTab(TABS[n]); $('#t-' + TABS[n]).focus();
    };
  });
  function toggleRp(force) {
    var open = force != null ? force : !document.body.classList.contains('rp-open');
    document.body.classList.toggle('rp-open', open);
    if (open) { var t = document.querySelector('.tabs [role=tab].on'); openTab(t ? t.dataset.t : 'act'); }
  }
  setInterval(loadOrgans, 10000);
  setInterval(function () { if (!conn.sum || conn.sum.key === 'pruefe') loadAuth(); }, 15000);

  /* ---------- wiring ---------- */
  $('#bNew').onclick = newSession;
  $('#bSb').onclick = function () { document.body.classList.toggle('sb-closed'); };
  $('#ov').onclick = function () { document.body.classList.add('sb-closed'); };
  $('#bRp').onclick = function () { toggleRp(); };
  $('#bRpX').onclick = function () { toggleRp(false); $('#bRp').focus(); };
  $('#bSend').onclick = onSend;
  $('#q').oninput = renderList;
  $('#ttl').onclick = function () {
    var s = sess(curId); if (!s) return;
    var i = el('input', 'ttl-in'); i.value = s.title; i.maxLength = 80; i.setAttribute('aria-label', 'Session title');
    var t = $('#ttl'); t.replaceWith(i); i.focus(); i.select();
    var done = function (save) { if (save) store.rename(curId, i.value); i.replaceWith(t); refresh(); };
    i.onkeydown = function (e) { if (e.key === 'Enter') done(true); else if (e.key === 'Escape') done(false); };
    i.onblur = function () { if (i.isConnected) done(true); };
  };
  $('#ttl').onkeydown = function (e) { if (e.key === 'Enter') this.click(); };
  $('#bGear').setAttribute('aria-haspopup', 'menu');
  $('#bGear').onclick = function (e) { e.stopPropagation(); var u = consoleUrl(); $('#aClassic').href = u || '#'; var on = $('#pop').classList.toggle('show'); this.setAttribute('aria-expanded', on ? 'true' : 'false'); if (on) $('#aClassic').focus(); };
  document.addEventListener('click', function () { $('#pop').classList.remove('show'); });
  $('#bReset').onclick = function () {
    if (!confirm('Delete all sessions stored in this browser? (Machine God keeps its own memory.)')) return;
    Object.keys(runs).forEach(function (id) { stopPoll(id, true); });
    store.clearAll(); curId = store.create().id; store.setActive(curId); renderAll(true);
  };
  col.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('button[data-copy]'); if (!b) return;
    var code = b.closest('.code'), t = code && code.querySelector('code');
    if (t && navigator.clipboard) navigator.clipboard.writeText(t.textContent).then(function () { b.textContent = 'Copied'; setTimeout(function () { b.textContent = 'Copy'; }, 1400); }, function () { toast('Copy failed'); });
  });
  var inp = $('#inp');
  inp.addEventListener('input', autosize);
  inp.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); onSend(); }
    else if (e.key === 'ArrowUp' && !inp.value && lastSent) { e.preventDefault(); inp.value = lastSent; autosize(); }
  });
  document.addEventListener('keydown', function (e) {
    var k = e.key.toLowerCase(), ctrl = e.ctrlKey || e.metaKey;
    if (e.key === 'Escape') {
      var pop = $('#pop');
      if (pop.classList.contains('show')) { pop.classList.remove('show'); $('#bGear').focus(); return; }
      if (isRunning(curId)) { stopRun(); return; }
      if (window.innerWidth <= 1100 && document.body.classList.contains('rp-open')) { toggleRp(false); $('#bRp').focus(); return; }
      if (window.innerWidth <= 900 && !document.body.classList.contains('sb-closed')) { document.body.classList.add('sb-closed'); $('#bSb').focus(); return; }
    }
    if (e.altKey && !ctrl) {
      var ai = { '1': 'act', '2': 'org', '3': 'lage', '4': 'con' }[e.key];
      if (ai || k === 'l') { e.preventDefault(); toggleRp(true); openTab(ai || 'lage'); $('#t-' + (ai || 'lage')).focus(); return; }
    }
    if (!ctrl) return;
    if (k === 'b') { e.preventDefault(); document.body.classList.toggle('sb-closed'); }
    else if (k === 'j') { e.preventDefault(); toggleRp(); }
    else if (k === 'n') { e.preventDefault(); newSession(); }
    else if (k === 'k') { e.preventDefault(); document.body.classList.remove('sb-closed'); $('#q').focus(); }
  });

  /* ---------- boot ---------- */
  if (window.innerWidth <= 900) document.body.classList.add('sb-closed');
  var a0 = activeId(); curId = a0 && sess(a0) ? a0 : (store.list()[0] || store.create()).id; store.setActive(curId);
  renderAll(true); autosize(); (function () { var m = $('#mdl'); m.appendChild(new Option('Modelle laden…', '')); m.disabled = true; })(); probe();   // models/auth load as soon as the first probe says the VM is ready
  // resume runs that were still going when the page was closed
  store.list().forEach(function (s) {
    if (!s.job) return;
    api('/api/chat/poll?job=' + encodeURIComponent(s.job) + '&after=0').then(function (d) {
      if (d.error || !d.state) { store.setJob(s.id, null); return; }
      if (/^(running|queued)$/.test(d.state)) {
        // events already stored are replayed from 0 only if the stored transcript lacks them: keep it simple and continue from now
        startPoll(s.id, s.job, typeof d.next === 'number' ? d.next : 0);
      } else store.setJob(s.id, null);
    });
  });
  window.addEventListener('beforeunload', function () { /* runs live on the server; nothing to flush */ });
})();

document.addEventListener('visibilitychange', function () { if (!document.hidden) document.title = 'Machine God'; });
