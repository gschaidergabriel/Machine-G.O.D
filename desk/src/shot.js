/* Ctrl+Z screenshot for the Desk: tap = whole screen as a chat attachment; hold = the frozen screen opens and a box is dragged out freely.
 * The frame comes from the host setup bridge (GET :8879/setup/shot, Retina feed, RAM only); it is attached via MGAttach (-> /api/upload).
 * Pure logic (trigger, box) is node-testable; mount() wires the DOM. Ctrl+Z replaces undo inside the Desk on purpose. */
(function (root) {
  'use strict';
  var HOLD_MS = 350, MIN_PX = 6;
  var S = {
    de: { hint: 'Bereich aufziehen · Enter ganzer Bildschirm · Esc abbrechen', fail: 'Screenshot fehlgeschlagen: ', ok: 'Screenshot angehängt', bridge: 'Setup-Brücke 8879 nicht erreichbar', no_att: 'Anhänge sind hier nicht verfügbar' },
    en: { hint: 'Drag a box · Enter whole screen · Esc cancel', fail: 'Screenshot failed: ', ok: 'Screenshot attached', bridge: 'setup bridge 8879 not reachable', no_att: 'Attachments are not available here' }
  };
  function str(lang, k) { return (S[lang] || S.de)[k]; }
  function isZ(e) { return (e.key || '').toLowerCase() === 'z'; }
  function isTrigger(e) { return !!(e && (e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && isZ(e)); }
  // drag from (x0,y0) to (x1,y1) in screen px of an image shown at (ox,oy) with scale s (shown px per image px) -> image px box or null
  function box(x0, y0, x1, y1, ox, oy, s, iw, ih) {
    var cl = function (v, m) { return Math.max(0, Math.min(m, v)); };
    var ax = cl((Math.min(x0, x1) - ox) / s, iw), ay = cl((Math.min(y0, y1) - oy) / s, ih);
    var bx = cl((Math.max(x0, x1) - ox) / s, iw), by = cl((Math.max(y0, y1) - oy) / s, ih);
    var w = Math.round(bx - ax), h = Math.round(by - ay);
    return w < MIN_PX || h < MIN_PX ? null : { x: Math.round(ax), y: Math.round(ay), w: w, h: h };
  }

  var CSS = '#mgShot{position:fixed;inset:0;z-index:9999;background:#000;cursor:crosshair;user-select:none}' +
    '#mgShot img{position:absolute;pointer-events:none}' +
    '#mgShot .dim{position:absolute;inset:0;background:rgba(0,0,0,.45);pointer-events:none}' +
    '#mgShot .sel{position:absolute;display:none;border:2px solid #ff4d5e;box-shadow:0 0 0 9999px rgba(0,0,0,.45),0 0 18px rgba(255,77,94,.6);pointer-events:none}' +
    '#mgShot .hint{position:absolute;left:50%;top:18px;transform:translateX(-50%);padding:8px 16px;border-radius:999px;background:rgba(20,22,30,.85);color:#fff;font:600 14px system-ui,sans-serif;pointer-events:none}' +
    '#mgShot .sz{position:absolute;padding:2px 6px;border-radius:6px;background:#ff4d5e;color:#fff;font:600 12px system-ui,sans-serif;pointer-events:none}' +
    '.mgShotFlash{position:fixed;inset:0;z-index:9998;background:#fff;opacity:.55;pointer-events:none;animation:mgsf .35s ease-out forwards}@keyframes mgsf{to{opacity:0}}';

  // opts: { att (MGAttach.mount result), toast, inp, bridge (url), lang() }
  function mount(o) {
    var doc = document, win = window, lang = o.lang || function () { return doc.documentElement.lang === 'en' ? 'en' : 'de'; };
    var url = o.bridge || (location.protocol + '//' + location.hostname + ':8879/setup/shot');
    var st = doc.createElement('style'); st.textContent = CSS; doc.head.appendChild(st);
    var down = false, held = false, timer = null, grab = null, ov = null;

    function fetchShot() {
      return fetch(url, { headers: { 'X-MGD': '1' }, cache: 'no-store' }).then(function (r) {
        if (r.ok) return r.blob();
        return r.json().then(function (j) { throw new Error(j.error || ('HTTP ' + r.status)); }, function () { throw new Error('HTTP ' + r.status); });
      }, function () { throw new Error(str(lang(), 'bridge')); });
    }
    function attach(blob) {
      if (!o.att || !o.att.add) { o.toast(str(lang(), 'no_att')); return; }
      o.att.add(new File([blob], 'image.png', { type: 'image/png' }));   // MGAttach names it screenshot-YYYYMMDD-HHMMSS.png
      var f = doc.createElement('div'); f.className = 'mgShotFlash'; doc.body.appendChild(f); setTimeout(function () { f.remove(); }, 400);
      o.toast(str(lang(), 'ok')); if (o.inp) o.inp.focus();
    }
    function fail(e) { o.toast(str(lang(), 'fail') + (e && e.message || e)); }

    function close() { if (ov) { ov.remove(); ov = null; } }
    function select(blob) {
      close();
      var src = URL.createObjectURL(blob), img = new Image();
      img.onload = function () {
        var iw = img.naturalWidth, ih = img.naturalHeight, W = win.innerWidth, H = win.innerHeight, s = Math.min(W / iw, H / ih);
        var ox = (W - iw * s) / 2, oy = (H - ih * s) / 2, p0 = null;
        ov = doc.createElement('div'); ov.id = 'mgShot'; ov.tabIndex = -1;
        img.style.cssText = 'left:' + ox + 'px;top:' + oy + 'px;width:' + iw * s + 'px;height:' + ih * s + 'px';
        var dim = doc.createElement('div'); dim.className = 'dim';
        var sel = doc.createElement('div'); sel.className = 'sel';
        var sz = doc.createElement('div'); sz.className = 'sz'; sz.style.display = 'none';
        var hint = doc.createElement('div'); hint.className = 'hint'; hint.textContent = str(lang(), 'hint');
        [img, dim, sel, sz, hint].forEach(function (n) { ov.appendChild(n); });
        doc.body.appendChild(ov); ov.focus();
        function done(b) {
          var keep = ov; close(); if (!keep) return;
          if (!b) { URL.revokeObjectURL(src); attach(blob); return; }
          var c = doc.createElement('canvas'); c.width = b.w; c.height = b.h;
          c.getContext('2d').drawImage(img, b.x, b.y, b.w, b.h, 0, 0, b.w, b.h);
          URL.revokeObjectURL(src);
          c.toBlob(function (out) { if (out) attach(out); else fail('canvas'); }, 'image/png');
        }
        ov.done = done;
        ov.onpointerdown = function (e) { if (e.button !== 0) return; p0 = [e.clientX, e.clientY]; ov.setPointerCapture(e.pointerId); dim.style.display = 'none'; };
        ov.onpointermove = function (e) {
          if (!p0) return;
          var x = Math.min(p0[0], e.clientX), y = Math.min(p0[1], e.clientY), w = Math.abs(e.clientX - p0[0]), h = Math.abs(e.clientY - p0[1]);
          sel.style.cssText = 'display:block;left:' + x + 'px;top:' + y + 'px;width:' + w + 'px;height:' + h + 'px';
          var b = box(p0[0], p0[1], e.clientX, e.clientY, ox, oy, s, iw, ih);
          sz.style.cssText = 'display:' + (b ? 'block' : 'none') + ';left:' + x + 'px;top:' + Math.max(0, y - 24) + 'px';
          if (b) sz.textContent = b.w + ' × ' + b.h;
        };
        ov.onpointerup = function (e) {
          if (!p0) return;
          var b = box(p0[0], p0[1], e.clientX, e.clientY, ox, oy, s, iw, ih); p0 = null;
          if (b) done(b); else { sel.style.display = 'none'; sz.style.display = 'none'; dim.style.display = ''; }
        };
        ov.oncontextmenu = function (e) { e.preventDefault(); close(); URL.revokeObjectURL(src); };
        ov.cancel = function () { close(); URL.revokeObjectURL(src); };
      };
      img.onerror = function () { URL.revokeObjectURL(src); fail('image'); };
      img.src = src;
    }

    function release() {
      if (!down) return;
      down = false; clearTimeout(timer);
      if (!held) grab.then(attach, fail);   // short tap: whole screen
    }
    // window capture phase: runs before the Desk's own shortcuts (Esc must not stop a running job while the overlay is open)
    win.addEventListener('keydown', function (e) {
      if (ov) {
        if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); ov.cancel(); }
        else if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); ov.done(null); }
        else if (isTrigger(e)) { e.preventDefault(); e.stopPropagation(); }
        return;
      }
      if (!isTrigger(e)) return;
      e.preventDefault(); e.stopPropagation();
      if (e.repeat || down) return;
      down = true; held = false;
      grab = fetchShot();                   // start at once: tap and hold both need the frame
      timer = setTimeout(function () { if (!down) return; held = true; grab.then(select, fail); }, HOLD_MS);
    }, true);
    win.addEventListener('keyup', function (e) { if (down && (isZ(e) || e.key === 'Control' || e.key === 'Meta')) release(); }, true);
    win.addEventListener('blur', release);
    return { isOpen: function () { return !!ov; } };
  }

  var api = { isTrigger: isTrigger, box: box, mount: mount, HOLD_MS: HOLD_MS };
  if (typeof module !== 'undefined') module.exports = api;
  root.MGShot = api;
})(typeof window !== 'undefined' ? window : this);
