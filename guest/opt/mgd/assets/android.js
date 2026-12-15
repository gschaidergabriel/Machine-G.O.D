/* MGD Android Workstation: top-bar button, subpage (phone + chat bubble + sessions), global device popups.
   Talks to the host bridge directly (user port 8877); nothing is downloaded before the user clicks Approve. No eval, textContent only. */
(function () {
  "use strict";
  var BASE = "http://" + location.hostname + ":8877";
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var st = { status: null, ev: -1, shown: false, job: null, jobAfter: 0, sess: "main", sending: false };

  function el(tag, cls, txt) { var e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }
  function api(path, body) {
    var o = body === undefined ? {} : { method: "POST", headers: { "X-MGD": "1", "Content-Type": "application/json" }, body: JSON.stringify(body) };
    return fetch(BASE + path, o).then(function (r) { return r.json(); });
  }
  function gui(path, body) {
    var o = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
    return fetch(path, o).then(function (r) { return r.json(); });
  }
  function hex32() { var a = new Uint8Array(16); crypto.getRandomValues(a); return Array.prototype.map.call(a, function (b) { return ("0" + b.toString(16)).slice(-2); }).join(""); }
  function gb(n) { return (n / 1073741824).toFixed(1) + " GB"; }

  /* ---------- chat bubble ---------- */
  var log, input;
  function say(cls, text) {
    if (!log) return;
    var m = el("div", "and-msg " + cls, text); log.appendChild(m); log.scrollTop = log.scrollHeight; return m;
  }
  var PREAMBLE = "You are working inside the Android Workstation page of Machine God. The owner sees a virtual phone next to this chat. " +
    "Use the shell command `mgd-android` (run `mgd-android --help`): phone start|stop, shot, tap, swipe, key, text, ls/read/write for this session's project folder, " +
    "build, install-apk, install-app frankenstein, run, geo, welt. Build apps with Gradle through `mgd-android build`; install them on the phone and check with `mgd-android shot`. " +
    "Never ask to install the workstation yourself; that is the owner's Approve click. Answer briefly. The owner says: ";
  function conv() { return "android-" + st.sess; }
  function send(text) {
    if (!text || st.sending) return;
    st.sending = true; say("u", text);
    var key = "mgd.android.pre." + st.sess, first = !localStorage.getItem(key);
    gui("/api/chat/send", { text: (first ? PREAMBLE : "") + text, conv: conv(), request_id: hex32() }).then(function (r) {
      if (r.error) { say("e", r.error); st.sending = false; return; }
      if (first) localStorage.setItem(key, "1");
      var after = 0, bubble = say("f", "…");
      (function tick() {
        gui("/api/chat/poll?job=" + encodeURIComponent(r.job) + "&after=" + after).then(function (p) {
          if (p.error) { bubble.textContent = p.error; bubble.className = "and-msg e"; st.sending = false; return; }
          after = p.next;
          p.events.forEach(function (e) {
            if (e.kind === "text" || e.kind === "result") { if (bubble.textContent === "…" || bubble.dataset.k !== "r") bubble.textContent = e.text; if (e.kind === "result") bubble.dataset.k = "r"; log.scrollTop = log.scrollHeight; }
          });
          if (p.done) st.sending = false; else setTimeout(tick, 900);
        }).catch(function () { st.sending = false; });
      })();
    }).catch(function (e) { say("e", "chat unreachable: " + e); st.sending = false; });
  }

  /* ---------- page ---------- */
  var root, left, right, phoneBox, img, info, sessSel, ph, clsSel, meter;
  function build() {
    if (root) return;
    var panes = $("#panes"); if (!panes) return;
    root = el("div", "pane page"); root.id = "p-android"; panes.appendChild(root);
    var wrap = el("div", "and-wrap"); root.appendChild(wrap);
    left = el("div", "and-left"); right = el("div", "and-right"); wrap.appendChild(left); wrap.appendChild(right);
    var P = window.mgdPhone3D, startPhone = function () { api("/android/phone/start", {}).then(function (r) { if (r.error) say("e", r.error); }); };
    var inp = function (b) { return api("/android/input", b).then(function () { setTimeout(screen, 350); }); };
    if (P) {   /* 3D phone (android_phone.js): black model, keys, tilt, shake, portrait/landscape */
      left.classList.add("ph-left");
      ph = P.make({
        onTap: function (x, y) { inp({ kind: "tap", x: x, y: y }); },
        onSwipe: function (x1, y1, x2, y2, ms) { inp({ kind: "swipe", x1: x1, y1: y1, x2: x2, y2: y2, ms: ms }); },
        onKey: function (k, long) { inp({ kind: "key", key: k, long: !!long }); },
        onPower: function (long) { var p = st.status && st.status.phone; if (!p || !p.running) startPhone(); else inp({ kind: "key", key: "KEYCODE_POWER", long: !!long }); },
        onRotate: function (r) { inp({ kind: "rotate", rotation: r }); },
        onShake: function () { inp({ kind: "shake" }); },
        onAccel: function (a) { api("/android/input", { kind: "accel", x: a.x, y: a.y, z: a.z }); }
      });
      img = ph.img; left.appendChild(ph.root);
    } else {
      phoneBox = el("div", "and-phone"); img = el("img"); img.alt = "virtual phone"; img.draggable = false;
      var off = el("div", "and-off", "The virtual phone is off."); off.id = "and-off";
      phoneBox.appendChild(img); phoneBox.appendChild(off); left.appendChild(phoneBox);
      var down = null;
      var pos = function (ev) { var r = img.getBoundingClientRect(); return [Math.round((ev.clientX - r.left) / r.width * (img.naturalWidth || 720)), Math.round((ev.clientY - r.top) / r.height * (img.naturalHeight || 1600))]; };
      img.addEventListener("mousedown", function (ev) { down = pos(ev); ev.preventDefault(); });
      img.addEventListener("mouseup", function (ev) {
        if (!down) return; var u = pos(ev), d = down; down = null;
        var far = Math.abs(u[0] - d[0]) + Math.abs(u[1] - d[1]) > 24;
        api("/android/input", far ? { kind: "swipe", x1: d[0], y1: d[1], x2: u[0], y2: u[1] } : { kind: "tap", x: u[0], y: u[1] });
      });
    }
    var row = el("div", "and-row"); left.appendChild(row);
    [["Start phone", startPhone],
     ["Stop phone", function () { api("/android/phone/stop", {}); }]].concat(P ? [] : [
     ["Back", function () { api("/android/input", { kind: "key", key: "KEYCODE_BACK" }); }],
     ["Home", function () { api("/android/input", { kind: "key", key: "KEYCODE_HOME" }); }]]).forEach(function (b) {
      var x = el("button", "", b[0]); x.type = "button"; x.onclick = b[1]; row.appendChild(x);
    });
    var srow = el("div", "and-row"); left.appendChild(srow);
    sessSel = el("select"); sessSel.title = "Sessions: each has its own project folder; the phone and its apps stay as they are";
    sessSel.onchange = function () { api("/android/session/use", { id: sessSel.value }).then(refresh); };
    srow.appendChild(sessSel);
    var nb = el("button", "", "New session"); nb.type = "button";
    nb.onclick = function () {
      var n = prompt("Name of the new session:", "App " + (sessSel.options.length + 1)); if (!n) return;
      var own = confirm("Give this session its own separate phone (copy of the current one, needs more disk)?\nOK = own phone, Cancel = share the current phone.");
      api("/android/session/new", { name: n, own_phone: own }).then(function (r) { if (r.error) say("e", r.error); }).then(refresh);
    };
    srow.appendChild(nb);
    var crow = el("div", "and-row"); left.appendChild(crow);   /* phone class: 1 weak, 2 like a Redmi 12, 3 flagship with AI */
    clsSel = el("select"); clsSel.title = "Handy-Klasse (nur bei ausgeschaltetem Handy änderbar)";
    clsSel.onchange = function () { api("/android/profile/set", { id: clsSel.value }).then(function (r) { if (r.error) say("e", r.error); }).then(refresh); };
    crow.appendChild(el("span", "and-lbl", "Handy-Klasse")); crow.appendChild(clsSel);
    meter = el("div", "and-meter"); left.appendChild(meter);
    info = el("div", "and-card"); right.appendChild(info);
    var chat = el("div", "and-chat"); right.appendChild(chat);
    log = el("div", "and-log"); chat.appendChild(log);
    var inr = el("div", "and-in"); chat.appendChild(inr);
    input = el("input"); input.placeholder = "Tell Frankenstein what to build on the phone…";
    var sb = el("button", "", "Send"); sb.type = "button";
    var go = function () { var t = input.value.trim(); input.value = ""; send(t); };
    sb.onclick = go; input.onkeydown = function (e) { if (e.key === "Enter") go(); };
    inr.appendChild(input); inr.appendChild(sb);
    say("f", "Hi. This is the Android Workstation. Nothing is installed yet; it stays that way until you click Approve.");
  }

  function renderInfo() {
    var s = st.status; if (!s || !info) return;
    info.textContent = "";
    if (!s.installed) {
      info.appendChild(el("h3", "", s.installing ? "Installing the Android workstation…" : "The Android workstation is not installed"));
      info.appendChild(el("p", "", "To run a real virtual phone I need to download the Java JDK, the Android SDK with emulator and system image, and Gradle. " +
        "About " + gb(s.need_bytes) + " to download (more once unpacked); free disk: " + gb(s.free_bytes) + ". Everything goes to ~/Android on your computer, outside Machine God."));
      if (!s.installing) {
        info.appendChild(el("p", "", "By clicking Approve you allow all downloads and you accept the Android SDK license terms (" + s.licenses + ")."));
        var b = el("button", "and-big", "Approve and install"); b.type = "button";
        b.onclick = function () { b.disabled = true; say("f", "Approved. Starting the downloads…"); api("/android/approve", {}).then(function (r) { if (r.error) say("e", r.error); refresh(); }); };
        info.appendChild(b);
      }
    } else {
      var p = s.phone || {};
      info.appendChild(el("h3", "", "Android workstation ready"));
      info.appendChild(el("p", "", "Phone: " + (p.booted ? "running" : p.running ? "booting…" : "off") + ". Apps and data stay on the phone between sessions, like a real phone. Use Stop phone, not a wipe."));
    }
  }

  function syncSessions() {
    var d = st.status && st.status.sessions; if (!d || !sessSel) return;
    var cur = d.current; sessSel.textContent = "";
    Object.keys(d.sessions).forEach(function (k) { var o = el("option", "", d.sessions[k].name); o.value = k; if (k === cur) o.selected = true; sessSel.appendChild(o); });
    st.sess = cur;
  }

  function syncClass() {
    api("/android/profile").then(function (d) {
      if (!clsSel || !d.classes) return;
      if (!clsSel.options.length) d.classes.forEach(function (c) { var o = el("option", "", c.name); o.value = c.id; o.title = c.like + " · " + c.screen + " · " + c.battery_mah + " mAh"; clsSel.appendChild(o); });
      clsSel.value = d.current; st.cls = d.classes.filter(function (c) { return c.id === d.current; })[0];
      var p = st.status && st.status.phone; clsSel.disabled = !!(p && p.running);
    }).catch(function () {});
  }
  function tickMeter() {
    if (!meter) return;
    api("/android/metrics").then(function (m) {
      meter.textContent = "";
      var c = st.cls ? st.cls.like : "";
      if (!m.running) { meter.appendChild(el("div", "and-mnote", c ? "Gewählt: " + c + ". Starte das Handy, dann erscheint die geschätzte Last." : "")); return; }
      [["Auslastung", m.util_pct, "%"], ["RAM", m.ram_pct, "%"]].forEach(function (r) {
        var row = el("div", "and-mrow"), bar = el("div", "and-mbar"), fill = el("i"); fill.style.width = Math.min(100, r[1]) + "%";
        if (r[1] > 85) fill.className = "hot"; bar.appendChild(fill);
        row.appendChild(el("span", "", r[0])); row.appendChild(bar); row.appendChild(el("b", "", r[1] + " " + r[2])); meter.appendChild(row);
      });
      meter.appendChild(el("div", "and-mrow2", "Leistung ≈ " + (m.power_mw / 1000).toFixed(2) + " W · Akku hält ≈ " + m.runtime_h + " h" + (m.throttled ? " · drosselt (Hitze)" : "")));
      meter.appendChild(el("div", "and-mnote", "Schätzung nach Modell der gewählten Klasse; gemessen wird nur der Emulator auf dem Host (" + m.host_cores + " Kerne, " + m.rss_mb + " MB)."));
    }).catch(function () {});
  }
  function refresh() {
    syncClass();
    return api("/android/status").then(function (s) { st.status = s; syncSessions(); renderInfo(); }).catch(function () {
      if (info) { info.textContent = ""; info.appendChild(el("p", "", "The Android bridge is not reachable. Start Machine God Desktop with its Android bridge (bin/mgd up).")); }
    });
  }
  function events() {
    api("/android/events?after=" + st.ev).then(function (r) {
      (r.events || []).forEach(function (e) { say(e.kind === "error" ? "e" : "f", e.text); st.ev = e.i; });
      if (r.events && r.events.length) refresh();
    }).catch(function () {});
  }
  function screen() {
    var p = st.status && st.status.phone;
    var off = $("#and-off");
    if (p && p.booted) { img.src = BASE + "/android/screen.png?t=" + Date.now(); if (ph) ph.setOn(true); else if (off) off.style.display = "none"; }
    else { var tx = p && p.running ? "The phone is booting…" : "The virtual phone is off."; img.removeAttribute("src"); if (ph) ph.setOn(false, tx); else if (off) { off.style.display = ""; off.textContent = tx; } }
  }
  var t1 = 0, t2 = 0, t3 = 0, t4 = 0;
  function open() {
    build(); if (!root) return;
    document.querySelectorAll(".tab").forEach(function (x) { x.classList.remove("on"); });
    document.querySelectorAll(".pane").forEach(function (x) { x.classList.toggle("on", x === root); });
    st.shown = true; refresh();
    clearInterval(t1); clearInterval(t2); clearInterval(t3); clearInterval(t4);
    t1 = setInterval(function () { if (!root.classList.contains("on")) { st.shown = false; clearInterval(t1); clearInterval(t2); clearInterval(t3); clearInterval(t4); return; } refresh(); }, 3000);
    t2 = setInterval(events, 1200); t3 = setInterval(screen, 1300); t4 = setInterval(tickMeter, 2500);
  }

  /* ---------- global popups (any page) ---------- */
  var pops, shownIds = {}, misses = 0;
  function popup(p) {
    var d = el("div", "and-pop"); d.dataset.id = p.id;
    d.appendChild(el("b", "", p.title)); d.appendChild(el("div", "", p.text));
    if (p.steps && p.steps.length) { var ol = el("ol"); p.steps.forEach(function (s) { ol.appendChild(el("li", "", s)); }); d.appendChild(ol); }
    var row = el("div", "and-row");
    if (p.type === "connected") {
      var ib = el("button", "", "Install Frankenstein app"); ib.type = "button";
      ib.onclick = function () { ib.disabled = true; api("/android/app/install", { app: "frankenstein", serial: p.serial }).then(function (r) { ib.textContent = r.error ? "Failed: " + r.error : "Installed"; }); };
      row.appendChild(ib);
    }
    var x = el("button", "", p.type === "devmode" ? "Not now" : "Dismiss"); x.type = "button";
    x.onclick = function () { api("/android/prompt/dismiss", { id: p.id }); d.remove(); };
    row.appendChild(x); d.appendChild(row); pops.appendChild(d);
  }
  function poll() {
    api("/android/devices").then(function (r) {
      misses = 0; var ids = {};
      (r.prompts || []).forEach(function (p) { ids[p.id] = 1; if (!shownIds[p.id]) { shownIds[p.id] = 1; popup(p); } });
      Array.prototype.forEach.call(pops.children, function (c) { if (!ids[c.dataset.id]) { c.remove(); delete shownIds[c.dataset.id]; } });
      Object.keys(shownIds).forEach(function (k) { if (!ids[k]) delete shownIds[k]; });
    }).catch(function () { misses++; }).then(function () { setTimeout(poll, misses > 3 ? 30000 : 4000); });
  }

  window.mgdAndroid = { open: open };

  function init() {
    var cb = $("#cb"); if (!cb || $("#ab")) return;
    var b = el("button", "", "Android Workstation"); b.id = "ab"; b.type = "button"; b.title = "Virtual Android phone, app development and phone connection";
    b.onclick = open; cb.parentNode.insertBefore(b, cb);
    pops = el("div"); pops.id = "and-pops"; document.body.appendChild(pops); poll();
  }
  document.readyState !== "loading" ? init() : document.addEventListener("DOMContentLoaded", init);
})();
