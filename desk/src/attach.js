/* Chat attachments for the Desk composer: Ctrl+V of a clipboard image, drag & drop, attach button.
 * Files go to POST /api/upload (VM: ~/.mgd/uploads); on send each one becomes a line "[Anhang: <path>]" so the harness reads it by path.
 * Pure logic (name, check, build) is node-testable; mount() wires the DOM. */
(function (root) {
  'use strict';
  var MAX_FILES = 10, MAX_BYTES = 50 * 1024 * 1024;
  var S = {
    de: { title: 'Datei anhängen (oder Strg+V / hineinziehen)', drop: 'Dateien hier ablegen', busy: 'Anhang lädt noch …', too_big: 'Zu groß (max. 50 MB): ', too_many: 'Höchstens 10 Anhänge', failed: 'Upload fehlgeschlagen: ', remove: 'Anhang entfernen', only: 'Siehe Anhang.' },
    en: { title: 'Attach file (or Ctrl+V / drag in)', drop: 'Drop files here', busy: 'Attachment still uploading …', too_big: 'Too large (max 50 MB): ', too_many: 'At most 10 attachments', failed: 'Upload failed: ', remove: 'Remove attachment', only: 'See attachment.' }
  };
  function str(lang, k) { return (S[lang] || S.de)[k]; }
  function pad(n) { return (n < 10 ? '0' : '') + n; }

  // clipboard images arrive as "image.png": give them a readable, unique-ish name
  function name(file, now) {
    var n = file && file.name, d = now || new Date();
    if (n && !/^image\.(png|jpe?g|gif|webp|bmp)$/i.test(n)) return n;
    var ext = ((file && file.type) || '').split('/')[1] || 'png';
    if (ext === 'jpeg') ext = 'jpg';
    return 'screenshot-' + d.getFullYear() + pad(d.getMonth() + 1) + pad(d.getDate()) + '-' + pad(d.getHours()) + pad(d.getMinutes()) + pad(d.getSeconds()) + '.' + ext.replace(/[^a-z0-9]/gi, '');
  }
  // -> null (ok) or an error key
  function check(size, count) {
    if (count >= MAX_FILES) return 'too_many';
    if (size > MAX_BYTES) return 'too_big';
    return null;
  }
  // final message text: user text + one "[Anhang: path]" line per uploaded file
  function build(text, items, lang) {
    var paths = (items || []).filter(function (a) { return a && a.path; }).map(function (a) { return '[Anhang: ' + a.path + ']'; });
    text = (text || '').trim();
    if (!paths.length) return text;
    return (text || str(lang, 'only')) + '\n\n' + paths.join('\n');
  }

  var CSS = '#attChips{display:none;flex-wrap:wrap;gap:8px;width:100%;max-width:var(--pillw,860px);margin:0 auto 8px;pointer-events:auto}' +
    '#attChips.on{display:flex}' +
    '.att{position:relative;display:flex;align-items:center;gap:8px;max-width:240px;padding:4px 30px 4px 4px;border-radius:12px;background:rgba(20,22,30,.82);border:1px solid rgba(255,255,255,.12);backdrop-filter:blur(8px);font-size:13px;color:var(--text,#eee)}' +
    '.att img{width:44px;height:44px;object-fit:cover;border-radius:8px;flex:none}' +
    '.att .an{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;padding-left:6px}' +
    '.att.up{opacity:.6}.att.up::after{content:"";position:absolute;left:4px;right:4px;bottom:2px;height:2px;background:linear-gradient(90deg,transparent,#ff4d5e,transparent);background-size:200% 100%;animation:attload 1s linear infinite}' +
    '.att.err{border-color:#ff4d5e}' +
    '.att button{position:absolute;top:50%;right:6px;transform:translateY(-50%);width:20px;height:20px;border:0;border-radius:50%;background:rgba(255,255,255,.12);color:inherit;cursor:pointer;font-size:13px;line-height:20px;padding:0}' +
    '.att button:hover{background:#ff4d5e}' +
    '@keyframes attload{to{background-position:-200% 0}}' +
    '#attDrop{position:fixed;inset:0;z-index:90;display:none;align-items:center;justify-content:center;background:rgba(8,9,14,.62);backdrop-filter:blur(3px);pointer-events:none}' +
    '#attDrop.on{display:flex}#attDrop div{padding:28px 44px;border:2px dashed #ff4d5e;border-radius:22px;font-size:22px;font-weight:650;color:#fff;background:rgba(20,22,30,.7)}';

  // opts: { inp, btn, cmpw, before, toast, onChange, lang(), active() }
  function mount(o) {
    var doc = document, items = [], lang = o.lang || function () { return doc.documentElement.lang === 'en' ? 'en' : 'de'; };
    var st = doc.createElement('style'); st.textContent = CSS; doc.head.appendChild(st);
    var chips = doc.createElement('div'); chips.id = 'attChips'; o.cmpw.insertBefore(chips, o.before || o.cmpw.firstChild);
    var drop = doc.createElement('div'); drop.id = 'attDrop'; drop.appendChild(doc.createElement('div')); doc.body.appendChild(drop);
    var pick = doc.createElement('input'); pick.type = 'file'; pick.multiple = true; pick.hidden = true; doc.body.appendChild(pick);
    var active = o.active || function () { return o.cmpw.offsetParent !== null || getComputedStyle(o.cmpw).display !== 'none'; };
    function changed() { render(); if (o.onChange) o.onChange(); }

    function render() {
      chips.textContent = '';
      items.forEach(function (a) {
        var c = doc.createElement('div'); c.className = 'att' + (a.state === 'up' ? ' up' : a.state === 'err' ? ' err' : '');
        c.title = a.state === 'err' ? str(lang(), 'failed') + a.error : (a.path || a.name);
        if (a.url) { var im = doc.createElement('img'); im.src = a.url; im.alt = ''; c.appendChild(im); }
        var n = doc.createElement('span'); n.className = 'an'; n.textContent = a.name; c.appendChild(n);
        var x = doc.createElement('button'); x.type = 'button'; x.textContent = '×'; x.title = x.ariaLabel = str(lang(), 'remove');
        x.onclick = function () { remove(a); }; c.appendChild(x);
        chips.appendChild(c);
      });
      chips.classList.toggle('on', items.length > 0);
    }
    function remove(a) { items = items.filter(function (b) { return b !== a; }); if (a.url) URL.revokeObjectURL(a.url); changed(); }

    function add(file) {
      var err = check(file.size, items.length);
      if (err) { o.toast(str(lang(), err) + (err === 'too_big' ? file.name : '')); return; }
      var a = { name: name(file), state: 'up', url: /^image\//.test(file.type) ? URL.createObjectURL(file) : null };
      items.push(a); changed();
      fetch('/api/upload?name=' + encodeURIComponent(a.name), { method: 'POST', headers: { 'X-MGD': '1', 'Content-Type': 'application/octet-stream' }, body: file, cache: 'no-store' })
        .then(function (r) { return r.text().then(function (tx) { var j; try { j = JSON.parse(tx); } catch (e) { j = { error: tx.slice(0, 120) || ('HTTP ' + r.status) }; } if (!r.ok && !j.error) j.error = 'HTTP ' + r.status; return j; }); })
        .catch(function (e) { return { error: String(e && e.message || e) }; })
        .then(function (j) {
          if (items.indexOf(a) < 0) return;   // removed while uploading
          if (j.error || !j.path) { a.state = 'err'; a.error = j.error || 'no path'; o.toast(str(lang(), 'failed') + a.error); }
          else { a.state = 'ok'; a.path = j.path; a.name = j.name || a.name; }
          changed();
        });
    }
    function addAll(list) { for (var i = 0; i < (list ? list.length : 0); i++) add(list[i]); }
    function filesOf(dt) {
      var out = [];
      if (dt && dt.items) for (var i = 0; i < dt.items.length; i++) { if (dt.items[i].kind === 'file') { var f = dt.items[i].getAsFile(); if (f) out.push(f); } }
      else if (dt && dt.files) for (var k = 0; k < dt.files.length; k++) out.push(dt.files[k]);
      return out;
    }
    function hasFiles(dt) { return !!dt && Array.prototype.indexOf.call(dt.types || [], 'Files') >= 0; }

    o.btn.removeAttribute('aria-disabled');
    o.btn.title = str(lang(), 'title'); o.btn.setAttribute('aria-label', str(lang(), 'title'));
    o.btn.onclick = function () { pick.value = ''; pick.click(); };
    pick.onchange = function () { addAll(pick.files); o.inp.focus(); };

    // paste: only take over when the clipboard carries files (text paste stays normal); not inside other inputs
    doc.addEventListener('paste', function (e) {
      var tg = e.target, files = filesOf(e.clipboardData);
      if (!files.length || !active()) return;
      if (tg && tg !== o.inp && (tg.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(tg.tagName))) return;
      e.preventDefault(); addAll(files); o.inp.focus();
    });
    // drag & drop anywhere while the chat composer is visible; never let Chrome open the dropped file
    var depth = 0;
    doc.addEventListener('dragenter', function (e) { if (!hasFiles(e.dataTransfer) || !active()) return; depth++; drop.firstChild.textContent = str(lang(), 'drop'); drop.classList.add('on'); });
    doc.addEventListener('dragleave', function (e) { if (!hasFiles(e.dataTransfer)) return; depth = Math.max(0, depth - 1); if (!depth) drop.classList.remove('on'); });
    doc.addEventListener('dragover', function (e) { if (hasFiles(e.dataTransfer) && active()) { e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; } });
    doc.addEventListener('drop', function (e) {
      depth = 0; drop.classList.remove('on');
      if (!hasFiles(e.dataTransfer) || !active()) return;
      e.preventDefault(); addAll(filesOf(e.dataTransfer)); o.inp.focus();
    });

    return {
      add: function (file) { add(file); },   // e.g. a Ctrl+Z screenshot (shot.js)
      has: function () { return items.some(function (a) { return a.state === 'ok'; }); },
      busy: function () { return items.some(function (a) { return a.state === 'up'; }); },
      // -> final text and clears the chips; call only when !busy()
      take: function (text) { var out = build(text, items, lang()); items.forEach(function (a) { if (a.url) URL.revokeObjectURL(a.url); }); items = []; changed(); return out; },
      busyText: function () { return str(lang(), 'busy'); }
    };
  }

  var api = { name: name, check: check, build: build, mount: mount, MAX_FILES: MAX_FILES, MAX_BYTES: MAX_BYTES };
  if (typeof module !== 'undefined') module.exports = api;
  root.MGAttach = api;
})(typeof window !== 'undefined' ? window : this);
