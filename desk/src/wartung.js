/* Maintenance page (Wartung) native in the Desk: measured state of the computer and SAFE clean-up, every action as a
   preview first (what exactly, how many bytes) and only after a second click. Real data (backups, worktrees, VM disks,
   databases, models) is only listed: Gabriel decides; backups/snapshots can at most be MOVED to the trash after he
   ticks them. Vanilla ES5, textContent only. window.MGWartung = { mount, fmtB, STR }. Talks to the host bridge
   sync/mgd_wartung.py (port 8883). */
(function (root) {
  'use strict';
  var STR = {
    de: {
      title: 'Wartung', sub: 'Aufräumen und Pflege, sicher: erst Vorschau, dann ein Klick. Gelöscht werden nur Caches, die sich selbst neu bauen. Echte Daten entscheidet Gabriel.',
      down: 'Wartungs-Brücke 8883 nicht erreichbar (mgd up oder systemctl --user start mgd-wartung).', reload: 'Aktualisieren', measure: 'Neu messen', health: 'Gesundheits-Check',
      disk: 'Platte', ram: 'RAM frei', swap: 'Swap frei', load: 'Last', temp: 'Temperatur', free: 'frei', of: 'von',
      caches: 'Caches (neu erzeugbar)', journal: 'Systemprotokoll (Journal, Benutzer)', apt: 'apt-Paketcache', units: 'Fehlgeschlagene Dienste (Benutzer)', procs: 'Größte Prozesse (RAM)',
      dirs: 'Größte Ordner in ~', cdirs: 'Größte Ordner in ~/.cache', real: 'Echte Daten: Gabriel entscheidet', backups: 'Backups', snaps: 'Alte VM-Schnappschüsse', live: 'Laufende VM-Platten (nie angefasst)',
      wts: 'Git-Worktrees (nur Liste)', cont: 'Container', log: 'Protokoll', none: 'nichts', measuring: 'wird gemessen …', busy: 'läuft gerade: ',
      preview: 'Vorschau', run: 'Jetzt ausführen', cancel: 'Abbrechen', restart: 'Neu starten', end: 'Beenden (TERM)', prot: 'geschützt',
      p_clean: '{n} Dateien, {b} werden aus {p} gelöscht (Cache, baut sich neu).', p_skip: '{n} geschützte Dateien bleiben.',
      p_journal: 'Journal jetzt {b}. Befehl: {c}', p_unit: 'Befehl: {c}', p_kill: 'Prozess {pid} ({c}) mit {b} RAM wird mit TERM beendet.',
      p_trash: '{n} Einträge ({b}) kommen in den Papierkorb, nichts wird gelöscht. Platz wird erst frei, wenn der Papierkorb geleert wird.',
      refused: 'abgelehnt', freed: 'Frei geworden (gemessen auf der Platte): {b}', before: 'vorher {a}, nachher {b}', moved: '{n} in den Papierkorb verschoben',
      trash_sel: 'Ausgewählte in den Papierkorb …', only_cmd: 'nur als Befehl für Gabriel:', copy: 'Kopieren', days: 'älter als', ok: 'ok', warn: 'prüfen',
      dry: 'Probelauf (nichts geändert)', at: 'gemessen', keep: 'Gabriel entscheidet', unit_active: 'Status danach: '
    },
    en: {
      title: 'Maintenance', sub: 'Clean up and look after the computer, safely: preview first, then one click. Only caches that rebuild themselves are deleted. Real data is Gabriel\'s call.',
      down: 'Maintenance bridge 8883 not reachable (mgd up or systemctl --user start mgd-wartung).', reload: 'Refresh', measure: 'Measure again', health: 'Health check',
      disk: 'Disk', ram: 'RAM free', swap: 'Swap free', load: 'Load', temp: 'Temperature', free: 'free', of: 'of',
      caches: 'Caches (regenerable)', journal: 'System log (journal, user)', apt: 'apt package cache', units: 'Failed services (user)', procs: 'Biggest processes (RAM)',
      dirs: 'Biggest folders in ~', cdirs: 'Biggest folders in ~/.cache', real: 'Real data: Gabriel decides', backups: 'Backups', snaps: 'Old VM snapshots', live: 'Running VM disks (never touched)',
      wts: 'Git worktrees (list only)', cont: 'Containers', log: 'Log', none: 'nothing', measuring: 'measuring …', busy: 'running now: ',
      preview: 'Preview', run: 'Run now', cancel: 'Cancel', restart: 'Restart', end: 'End (TERM)', prot: 'protected',
      p_clean: '{n} files, {b} will be deleted from {p} (cache, rebuilds itself).', p_skip: '{n} protected files stay.',
      p_journal: 'Journal is {b} now. Command: {c}', p_unit: 'Command: {c}', p_kill: 'Process {pid} ({c}) using {b} RAM gets TERM.',
      p_trash: '{n} items ({b}) go to the trash, nothing is deleted. Space only comes back when the trash is emptied.',
      refused: 'refused', freed: 'Freed (measured on disk): {b}', before: 'before {a}, after {b}', moved: '{n} moved to the trash',
      trash_sel: 'Move selected to the trash …', only_cmd: 'command for Gabriel only:', copy: 'Copy', days: 'older than', ok: 'ok', warn: 'check',
      dry: 'dry run (nothing changed)', at: 'measured', keep: 'Gabriel decides', unit_active: 'state after: '
    }
  };
  var CSS = '.wt{position:absolute;inset:0;overflow:auto;background:radial-gradient(1200px 600px at 20% -10%,#1d2b25,#15131f 60%);color:#e9e7f3;font:16.5px/1.5 system-ui,sans-serif}' +
    '.wt-in{max-width:1040px;margin:0 auto;padding:26px 22px 60px}.wt h2{margin:0 0 4px;font-size:28px;background:linear-gradient(120deg,#5cf0a0,#3ddcff);-webkit-background-clip:text;background-clip:text;color:transparent}' +
    '.wt-sub{opacity:.78;margin:0 0 12px}.wt-bar{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:14px}' +
    '.wt-tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:10px}.wt-tile{border:1px solid #2f2a45;border-radius:14px;padding:10px 14px;background:rgba(24,20,38,.8)}' +
    '.wt-tile b{display:block;font-size:22px}.wt-tile small{opacity:.7}.wt-tile.bad{border-color:#b04a5a}.wt-meter{height:6px;border-radius:3px;background:#2a2540;margin-top:6px;overflow:hidden}.wt-meter i{display:block;height:100%;background:linear-gradient(90deg,#5cf0a0,#ffc94d,#ff4d5e)}' +
    '.wt-sec{margin-top:22px}.wt-sec h3{margin:0 0 6px;font:700 14px system-ui;letter-spacing:.08em;text-transform:uppercase;opacity:.75}' +
    '.wt-row{display:flex;gap:12px;align-items:center;flex-wrap:wrap;border:1px solid #2a2540;border-radius:12px;padding:8px 12px;margin:6px 0;background:rgba(20,17,32,.75)}' +
    '.wt-row .n{flex:1 1 260px;min-width:0}.wt-row .n small{display:block;opacity:.6;font:13px ui-monospace,monospace;word-break:break-all}.wt-row .s{font-variant-numeric:tabular-nums;min-width:86px;text-align:right}' +
    '.wt-pv{flex-basis:100%;border-left:3px solid #ffc94d;padding:6px 10px;background:#1b1726;border-radius:8px;display:flex;flex-direction:column;gap:6px}.wt-pv .acts{display:flex;gap:8px;flex-wrap:wrap}' +
    '.wt-res{flex-basis:100%;border-left:3px solid #5cf0a0;padding:6px 10px;background:#14201b;border-radius:8px}.wt-err{color:#ff7a8a}.wt-dim{opacity:.6}' +
    '.wt button.b{padding:6px 14px;border-radius:999px;border:1px solid #3a3358;background:#1d1830;color:#f1effa;font:600 14.5px system-ui;cursor:pointer}.wt button.b:hover{border-color:#5cf0a0}' +
    '.wt button.pri{background:linear-gradient(120deg,#1fa070,#1f8fd0);border-color:transparent}.wt button.dng{background:linear-gradient(120deg,#c0405a,#d07a1f);border-color:transparent}.wt button:disabled{opacity:.5;cursor:wait}' +
    '.wt code{font:13.5px ui-monospace,monospace;background:#0f0c1a;padding:2px 6px;border-radius:6px}.wt select{padding:4px 8px;border-radius:8px;border:1px solid #3a3358;background:#0f0c1a;color:#f1effa}' +
    '.wt-hbar{height:8px;border-radius:4px;background:linear-gradient(90deg,#3ddcff,#b79cff);min-width:2px}.wt-ok{color:#5cf0a0}.wt-no{color:#ffc94d}' +
    '@media(prefers-reduced-motion:reduce){.wt *{transition:none!important;animation:none!important}}';

  /* pure: bytes as text (1024 steps), null -> '…' */
  function fmtB(b) {
    if (b == null || isNaN(b)) return '…';
    var u = ['B', 'KB', 'MB', 'GB', 'TB'], i = 0, v = Math.abs(b);
    while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
    return (b < 0 ? '-' : '') + (i === 0 ? String(v) : v.toFixed(v < 10 ? 1 : 0)) + ' ' + u[i];
  }
  function fmt(s, o) { return s.replace(/\{(\w+)\}/g, function (_, k) { return o[k] == null ? '' : String(o[k]); }); }

  function mount(node, o) {
    o = o || {}; var S = STR[o.lang === 'en' ? 'en' : 'de'], doc = node.ownerDocument || root.document;
    var base = o.api !== undefined ? o.api : (root.location ? root.location.protocol + '//' + root.location.hostname + ':8883' : '');
    if (!doc.getElementById('wt-css')) { var sty = doc.createElement('style'); sty.id = 'wt-css'; sty.textContent = CSS; doc.head.appendChild(sty); }
    function E(tag, cls, txt) { var e = doc.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }
    function B(txt, cls, fn) { var b = E('button', 'b' + (cls ? ' ' + cls : ''), txt); b.type = 'button'; b.onclick = fn; return b; }
    function api(path, body) {
      var init = body ? { method: 'POST', headers: { 'X-MGD': '1', 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : { headers: { 'X-MGD': '1' } };
      return root.fetch(base + '/wartung/' + path, init).then(function (r) { return r.json(); });
    }
    node.textContent = '';
    var wrap = E('div', 'wt'), inn = E('div', 'wt-in'); wrap.appendChild(inn); node.appendChild(wrap);
    inn.appendChild(E('h2', null, S.title)); inn.appendChild(E('p', 'wt-sub', S.sub));
    var bar = E('div', 'wt-bar'), out = E('div'), hl = E('div'), stamp = E('span', 'wt-dim');
    bar.appendChild(B(S.reload, null, function () { load(); }));
    bar.appendChild(B(S.measure, null, function () { api('measure', {}).then(function () { load(); setTimeout(load, 8000); }); }));
    bar.appendChild(B(S.health, 'pri', health)); bar.appendChild(stamp);
    inn.appendChild(bar); inn.appendChild(hl); inn.appendChild(out);

    function sec(title) { var s = E('div', 'wt-sec'); s.appendChild(E('h3', null, title)); out.appendChild(s); return s; }
    function row(parent, name, sub, size) {
      var r = E('div', 'wt-row'), n = E('div', 'n', name); if (sub) n.appendChild(E('small', null, sub));
      r.appendChild(n); if (size !== undefined) r.appendChild(E('span', 's', size)); parent.appendChild(r); return r;
    }
    function cmdLine(parent, label, cmd) {
      var p = E('div', 'wt-dim'); p.appendChild(doc.createTextNode(label + ' ')); p.appendChild(E('code', null, cmd));
      var cb = B(S.copy, null, function () { try { root.navigator.clipboard.writeText(cmd); cb.textContent = '✓'; } catch (e) { /* no clipboard */ } }); p.appendChild(doc.createTextNode(' ')); p.appendChild(cb);
      parent.appendChild(p);
    }
    /* preview box under a row: describe(r) -> text; on "Run now" the nonce goes to /run with dry_run:false */
    function flow(r, kind, body, describe, danger) {
      var old = r.querySelector('.wt-pv,.wt-res'); if (old) old.remove();
      var pv = E('div', 'wt-pv', S.dry + ' …'); r.appendChild(pv);
      api('preview', Object.assign({ kind: kind }, body)).then(function (p) {
        pv.textContent = '';
        if (p.error) { pv.appendChild(E('div', 'wt-err', p.error)); pv.appendChild(B(S.cancel, null, function () { pv.remove(); })); return; }
        pv.appendChild(E('div', null, S.dry + ': ' + describe(p)));
        var acts = E('div', 'acts'), go = B(S.run, danger ? 'dng' : 'pri', function () {
          go.disabled = true;
          api('run', { nonce: p.nonce, dry_run: false }).then(function (res) { pv.remove(); result(r, res); }, function (e) { pv.textContent = e.message; });
        });
        acts.appendChild(go); acts.appendChild(B(S.cancel, null, function () { pv.remove(); })); pv.appendChild(acts);
      }, function (e) { pv.textContent = S.down + ' ' + e.message; });
    }
    function result(r, res) {
      var box = E('div', 'wt-res'); r.appendChild(box);
      if (res.error) { box.className = 'wt-res wt-err'; box.textContent = res.error; return; }
      box.appendChild(E('div', null, fmt(S.freed, { b: fmtB(res.freed_bytes) })));
      if (res.bytes_before != null) box.appendChild(E('div', 'wt-dim', fmt(S.before, { a: fmtB(res.bytes_before), b: fmtB(res.bytes_after) })));
      if (res.moved) box.appendChild(E('div', null, fmt(S.moved, { n: res.moved.length })));
      (res.refused || []).forEach(function (x) { box.appendChild(E('div', 'wt-err', S.refused + ': ' + x.path + ' (' + x.why + ')')); });
      if (res.active) box.appendChild(E('div', null, S.unit_active + res.active));
      if (res.text) box.appendChild(E('div', 'wt-dim', res.text));
      setTimeout(load, 1500);
    }
    function tile(parent, label, big, small, pct, bad) {
      var t = E('div', 'wt-tile' + (bad ? ' bad' : '')); t.appendChild(E('small', null, label)); t.appendChild(E('b', null, big)); if (small) t.appendChild(E('small', null, small));
      if (pct != null) { var m = E('div', 'wt-meter'), i = E('i'); i.style.width = Math.max(0, Math.min(100, pct)) + '%'; m.appendChild(i); t.appendChild(m); }
      parent.appendChild(t);
    }
    function hbars(parent, list) {
      if (!list) { parent.appendChild(E('div', 'wt-dim', S.measuring)); return; }
      var max = list.length ? list[0][1] : 1;
      list.forEach(function (x) { var r = row(parent, x[0], null, fmtB(x[1])), h = E('div', 'wt-hbar'); h.style.width = Math.round(160 * x[1] / max) + 'px'; r.insertBefore(h, r.lastChild); });
    }

    function render(d) {
      out.textContent = '';
      if (!d || d.error) { out.appendChild(E('div', 'wt-err', S.down)); return; }
      stamp.textContent = d.measured_at ? S.at + ' ' + new Date(d.measured_at * 1000).toLocaleTimeString() + (d.measuring ? ' · ' + S.measuring : '') : S.measuring;
      var ti = E('div', 'wt-tiles'); out.appendChild(ti); var m = d.mem, k = d.disk;
      tile(ti, S.disk, k.pct + ' %', fmtB(k.free) + ' ' + S.free + ' ' + S.of + ' ' + fmtB(k.total), k.pct, k.pct >= 90);
      tile(ti, S.ram, fmtB(m.ram_avail), S.of + ' ' + fmtB(m.ram_total), 100 - 100 * m.ram_avail / m.ram_total, m.ram_avail / m.ram_total < 0.15);
      tile(ti, S.swap, fmtB(m.swap_free), S.of + ' ' + fmtB(m.swap_total), m.swap_total ? 100 - 100 * m.swap_free / m.swap_total : 0, m.swap_total && m.swap_free / m.swap_total < 0.2);
      tile(ti, S.load, m.load.map(function (x) { return x.toFixed(1); }).join(' / '), m.cpus + ' CPUs', 100 * m.load[0] / m.cpus, m.load[1] >= m.cpus);
      var tmax = (d.temps || []).reduce(function (a, x) { return Math.max(a, x.c); }, 0);
      tile(ti, S.temp, tmax ? Math.round(tmax) + ' °C' : '–', 'max', tmax, tmax >= 90);

      var sc = sec(S.caches);
      d.caches.filter(function (c) { return c.exists; }).forEach(function (c) {
        var r = row(sc, c.label, c.path, fmtB(c.bytes));
        if (c.busy && c.busy.length) { r.appendChild(E('span', 'wt-dim', S.busy + c.busy.join(', '))); return; }
        r.appendChild(B(S.preview, null, function () { flow(r, 'clean', { id: c.id }, function (p) { return fmt(S.p_clean, { n: p.files, b: fmtB(p.bytes), p: p.path }) + (p.skipped_protected ? ' ' + fmt(S.p_skip, { n: p.skipped_protected }) : ''); }, c.id === 'trash'); }));
      });

      var sj = sec(S.journal), jr = row(sj, S.journal, d.journal.text, fmtB(d.journal.bytes)), sel = E('select');
      [7, 14, 30, 90].forEach(function (n) { var op = E('option', null, S.days + ' ' + n + ' d'); op.value = n; if (n === 14) op.selected = true; sel.appendChild(op); });
      jr.appendChild(sel); jr.appendChild(B(S.preview, null, function () { flow(jr, 'journal', { days: +sel.value }, function (p) { return fmt(S.p_journal, { b: fmtB(p.bytes_now), c: p.cmd }) + ' ' + p.note; }); }));
      var ar = row(sj, S.apt, null, fmtB(d.apt.bytes)); cmdLine(ar, S.only_cmd, d.apt.cmd);

      var su = sec(S.units);
      if (!d.units.length) su.appendChild(E('div', 'wt-dim', S.none));
      d.units.forEach(function (u) { var r = row(su, u, 'journalctl --user -u ' + u); r.appendChild(B(S.restart, null, function () { flow(r, 'unit', { unit: u }, function (p) { return fmt(S.p_unit, { c: p.cmd }); }); })); });

      var sp = sec(S.procs);
      d.procs.forEach(function (p) {
        var r = row(sp, p.comm + ' · ' + p.pid, p.cmd + (p.unit ? '  [' + p.unit + ']' : ''), fmtB(p.rss));
        if (p.protected) r.appendChild(E('span', 'wt-dim', S.prot));
        else r.appendChild(B(S.end, null, function () { flow(r, 'kill', { pid: p.pid }, function (x) { return fmt(S.p_kill, { pid: x.pid, c: x.comm, b: fmtB(x.rss) }); }, true); }));
      });

      hbars(sec(S.dirs), d.home_dirs); hbars(sec(S.cdirs), d.cache_dirs);

      var sr = sec(S.real), picked = {};
      function realList(title, list, canPick) {
        sr.appendChild(E('div', 'wt-dim', title));
        if (!list.length) sr.appendChild(E('div', 'wt-dim', S.none));
        list.slice().sort(function (a, b) { return (b.bytes || 0) - (a.bytes || 0); }).forEach(function (e) {
          var r = row(sr, e.name || e.path, e.path + (e.mtime ? '  ·  ' + new Date(e.mtime * 1000).toLocaleDateString() : '') + (e.branch ? '  ·  ' + e.branch : ''), fmtB(e.bytes));
          if (canPick && e.trash_ok) { var cb = E('input'); cb.type = 'checkbox'; cb.setAttribute('aria-label', e.path); cb.onchange = function () { if (cb.checked) picked[e.path] = 1; else delete picked[e.path]; }; r.insertBefore(cb, r.firstChild); }
          else r.appendChild(E('span', 'wt-dim', e.why || S.keep));
          if (e.cmd) cmdLine(r, S.only_cmd, e.cmd);
        });
      }
      realList(S.backups, d.backups, true); realList(S.snaps, d.snapshots, true); realList(S.live, d.live_images, false);
      var tr = E('div', 'wt-row'); sr.appendChild(tr);
      tr.appendChild(B(S.trash_sel, 'dng', function () {
        flow(tr, 'trash', { paths: Object.keys(picked) }, function (p) {
          return fmt(S.p_trash, { n: p.items.length, b: fmtB(p.bytes) }) + ' ' + p.items.map(function (i) { return i.path + ' (' + fmtB(i.bytes) + ')'; }).join(', ') +
            (p.refused.length ? ' · ' + S.refused + ': ' + p.refused.map(function (x) { return x.path + ' (' + x.why + ')'; }).join(', ') : '');
        }, true);
      }));
      realList(S.wts, d.worktrees, false);
      if (d.containers.length) { var sk = sec(S.cont); d.containers.forEach(function (c) { var r = row(sk, c.tool, c.text); cmdLine(r, S.only_cmd, c.cmd); }); }

      var sl = sec(S.log + ' · ' + d.log);
      api('log').then(function (l) {
        if (!l.entries.length) sl.appendChild(E('div', 'wt-dim', S.none));
        l.entries.slice().reverse().slice(0, 12).forEach(function (x) { row(sl, x.ts + ' · ' + x.kind + ' ' + (x.id || x.unit || x.pid || (x.moved ? x.moved.length : '')), x.path || x.text || '', fmtB(x.freed_bytes)); });
      }, function () { /* log optional */ });
    }
    function health() {
      hl.textContent = S.measuring;
      api('health').then(function (h) {
        hl.textContent = ''; var s = E('div', 'wt-sec'); s.appendChild(E('h3', null, S.health)); hl.appendChild(s);
        h.checks.forEach(function (c) { var r = row(s, c.name, c.text); r.appendChild(E('span', c.ok ? 'wt-ok' : 'wt-no', c.ok ? S.ok : S.warn)); });
      }, function () { hl.textContent = S.down; });
    }
    function load() { return api('state').then(render, function () { render(null); }); }
    load();
    return { reload: load };
  }

  root.MGWartung = { mount: mount, fmtB: fmtB, STR: STR };
  if (typeof module !== 'undefined') module.exports = root.MGWartung;
})(typeof window !== 'undefined' ? window : globalThis);
