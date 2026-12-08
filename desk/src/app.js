/* Machine God Desk: front end logic. Needs mdRender (md.js) and createStore (store.js) loaded before. No network except same-origin /api/*. */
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

  /* ---------- api ---------- */
  function api(path, opt) {
    opt = opt || {};
    var h = {}, body;
    if (opt.post) { h['X-MGD'] = '1'; if (opt.body !== undefined) { h['Content-Type'] = 'application/json'; body = JSON.stringify(opt.body); } }
    return fetch(path, { method: opt.post ? 'POST' : 'GET', headers: h, body: body, cache: 'no-store' }).then(function (r) {
      return r.text().then(function (t) {
        var j; try { j = JSON.parse(t); } catch (e) { j = { error: (t || '').slice(0, 200) || ('HTTP ' + r.status) }; }
        if (!r.ok && !j.error) j.error = 'HTTP ' + r.status;
        return j;
      });
    }).catch(function () { return { error: 'Machine God is not reachable (network). Is the VM running?' }; });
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
      row.onkeydown = function (e) { if (e.key === 'Enter') select(s.id); };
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
      var b = el('button', null, t); b.onclick = function () { var i = $('#inp'); i.value = t; autosize(); i.focus(); }; chips.appendChild(b);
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
      var w = el('div', 'working'); w.appendChild(el('span', 'spin')); w.appendChild(el('span', null, 'Working…')); var t = el('span', null, ''); t.id = 'elapsed'; w.appendChild(t); col.appendChild(w); tickElapsed();
    }
    if (stick) toBottom();
  }
  function banner(text, withRetry) {
    var b = el('div', 'banner'); b.setAttribute('role', 'alert'); b.appendChild(el('span', 'tx', text));
    if (withRetry) { var r = el('button', null, 'Retry'); r.onclick = function () { var e = errors[curId]; delete errors[curId]; if (e && e.retry) e.retry(); }; b.appendChild(r); }
    return b;
  }
  function tickElapsed() {
    var e = $('#elapsed'), r = runs[curId];
    if (e && r) e.textContent = Math.round((Date.now() - r.t0) / 1000) + ' s';
  }
  setInterval(function () { tickElapsed(); renderListTimes(); }, 1000);
  var lastListT = 0;
  function renderListTimes() { if (Date.now() - lastListT > 30000) { lastListT = Date.now(); renderList(); } }

  /* ---------- header / composer state ---------- */
  function renderBar() {
    var s = sess(curId), run = isRunning(curId);
    $('#ttl').textContent = s ? s.title : '';
    var ch = $('#chip'); ch.textContent = run ? (runs[curId].queued ? 'queued' : 'working') : 'idle'; ch.className = 'chip' + (run ? ' work' : '');
    var b = $('#bSend');
    b.classList.toggle('stop', run);
    b.title = run ? 'Stop (Esc)' : 'Send (Enter)'; b.setAttribute('aria-label', run ? 'Stop' : 'Send');
    b.innerHTML = run ? '<svg width="14" height="14" viewBox="0 0 14 14" fill="currentColor"><rect x="2.500" y="2.500" width="9" height="9" rx="1.500"/></svg>' : '<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M8 13V3M3.500 7.500 8 3l4.500 4.500"/></svg>';
    b.disabled = !run && !$('#inp').value.trim();
    renderActivity();
  }
  function renderAll(scroll) { renderList(); renderBar(); renderTranscript(); if (scroll) toBottom(); }
  function refresh() { renderList(); renderBar(); }
  function autosize() { var i = $('#inp'); i.style.height = 'auto'; i.style.height = Math.min(240, i.scrollHeight) + 'px'; $('#bSend').disabled = !isRunning(curId) && !i.value.trim(); }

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
    if (err) errors[id] = { text: err, retry: function () { sendText(lastSent, id); } };
    if (id === curId) { renderBar(); renderTranscript(); }
    renderList();
  }
  function poll(id) {
    var r = runs[id]; if (!r) return;
    api('/api/chat/poll?job=' + encodeURIComponent(r.job) + '&after=' + r.after).then(function (d) {
      if (runs[id] !== r) return; // replaced or stopped meanwhile
      if (d.error) {
        r.fails++;
        if (/unknown job|not found|no such/i.test(d.error) || r.fails > 8) return finish(id, 'Lost the run: ' + d.error);
        return schedule(id, 1500);
      }
      r.fails = 0; r.queued = d.state === 'queued';
      var evs = d.events || [], changed = false;
      evs.forEach(function (e) {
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
        return finish(id, msg);
      }
      schedule(id, 600);
    });
  }
  function renderBarSoft(id) { if (id === curId) renderBar(); }

  function sendText(text, id) {
    text = (text || '').trim(); if (!text) return;
    id = id || curId;
    if (isRunning(id)) { toast('A run is active in this session. Stop it first.'); return; }
    lastSent = text; delete errors[id];
    store.addMsg(id, { role: 'user', text: text });
    if (id === curId) { stick = true; renderAll(true); }
    api('/api/chat/send', { post: true, body: { text: text, conv: id } }).then(function (d) {
      if (d.error || !d.job) { errors[id] = { text: d.error || 'The server did not return a job id.', retry: function () { retrySend(text, id); } }; if (id === curId) { renderBar(); renderTranscript(); } return; }
      startPoll(id, d.job, 0);
      if (d.queued && runs[id]) runs[id].queued = true;
      renderBar();
    });
  }
  // retry without adding the user message a second time
  function retrySend(text, id) {
    api('/api/chat/send', { post: true, body: { text: text, conv: id } }).then(function (d) {
      if (d.error || !d.job) { errors[id] = { text: d.error || 'The server did not return a job id.', retry: function () { retrySend(text, id); } }; if (id === curId) renderTranscript(); return; }
      startPoll(id, d.job, 0);
    });
  }
  function stopRun() {
    var r = runs[curId]; if (!r) return;
    api('/api/chat/cancel', { post: true, body: { job: r.job } }).then(function (d) { if (d.error) toast(d.error); });
  }
  function onSend() { if (isRunning(curId)) return stopRun(); var i = $('#inp'), t = i.value; if (!t.trim()) return; i.value = ''; autosize(); sendText(t); }

  /* ---------- models / auth ---------- */
  function loadModels() {
    api('/api/models').then(function (d) {
      var sel = $('#mdl'); sel.textContent = '';
      if (d.error || !d.groups) { sel.appendChild(new Option('model unavailable', '')); sel.disabled = true; return; }
      d.groups.forEach(function (g) {
        var og = document.createElement('optgroup'); og.label = g.group;
        (g.models || []).forEach(function (m) { var o = new Option(m.id + (m.usable === false ? ' (n/a)' : ''), m.id); o.disabled = m.usable === false; og.appendChild(o); });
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
    if (!a) { lab.textContent = 'connecting…'; return; }
    if (a.error) { dot.className = 'st bad'; lab.textContent = 'Machine God offline'; return; }
    var ok = a.effective === 'omni' ? a.omnibrain_ok : true;
    dot.className = 'st ' + (ok ? 'ok' : 'bad');
    lab.textContent = (a.effective === 'omni' ? 'Omni Brain ' + (ok ? 'ok' : 'down') : 'Subscription') + (m ? ' · ' + m : '');
    $('#hint').textContent = ok ? '' : 'Omni Brain is down: answers will fail';
  }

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
    if (!document.body.classList.contains('rp-open') || !$('#p-org').classList.contains('on')) return;
    api('/api/gwt/status').then(function (d) {
      var p = $('#p-org'); p.textContent = '';
      if (d.error) { p.appendChild(el('div', 'note', 'Organ status unavailable: ' + d.error)); return; }
      var g = el('div', 'kv'); kvRows(g, d, ''); p.appendChild(g);
    });
  }
  function openTab(t) {
    document.querySelectorAll('.tabs button').forEach(function (b) { b.classList.toggle('on', b.dataset.t === t); });
    ['act', 'org', 'con'].forEach(function (x) { $('#p-' + x).classList.toggle('on', x === t); });
    if (t === 'act') renderActivity();
    if (t === 'org') loadOrgans();
    if (t === 'con') loadConsole();
  }
  function consoleUrl() { return location.port === '8861' ? '/' : (classicPort && /^\d+$/.test(classicPort) ? 'http://' + location.hostname + ':' + classicPort + '/' : ''); }
  function loadConsole() {
    var p = $('#p-con'); if (p.firstChild) return;
    var u = consoleUrl();
    if (!u) { p.appendChild(el('div', 'note', 'The classic console is not available here.')); return; }
    var f = document.createElement('iframe'); f.src = u; f.title = 'Classic console'; p.appendChild(f);
  }
  document.querySelectorAll('.tabs button').forEach(function (b) { b.onclick = function () { openTab(b.dataset.t); }; });
  function toggleRp(force) {
    var open = force != null ? force : !document.body.classList.contains('rp-open');
    document.body.classList.toggle('rp-open', open);
    if (open) { var t = document.querySelector('.tabs button.on'); openTab(t ? t.dataset.t : 'act'); }
  }
  setInterval(loadOrgans, 10000);
  setInterval(loadAuth, 15000);

  /* ---------- wiring ---------- */
  $('#bNew').onclick = newSession;
  $('#bSb').onclick = function () { document.body.classList.toggle('sb-closed'); };
  $('#ov').onclick = function () { document.body.classList.add('sb-closed'); };
  $('#bRp').onclick = function () { toggleRp(); };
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
  $('#bGear').onclick = function (e) { e.stopPropagation(); var u = consoleUrl(); $('#aClassic').href = u || '#'; $('#pop').classList.toggle('show'); };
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
    if (e.key === 'Escape' && isRunning(curId)) { stopRun(); return; }
    if (!ctrl) return;
    if (k === 'b') { e.preventDefault(); document.body.classList.toggle('sb-closed'); }
    else if (k === 'j') { e.preventDefault(); toggleRp(); }
    else if (k === 'n') { e.preventDefault(); newSession(); }
    else if (k === 'k') { e.preventDefault(); document.body.classList.remove('sb-closed'); $('#q').focus(); }
  });

  /* ---------- boot ---------- */
  if (window.innerWidth <= 900) document.body.classList.add('sb-closed');
  var a0 = activeId(); curId = a0 && sess(a0) ? a0 : (store.list()[0] || store.create()).id; store.setActive(curId);
  renderAll(true); autosize(); loadModels(); loadAuth();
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
