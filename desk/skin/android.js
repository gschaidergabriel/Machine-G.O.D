/* MGD Android Workbench: toolbar, the virtual phone (fitted to its cell, never over text), a docked Machine God chat (a floating bubble on
   narrow screens), "Setup everything" with live per-step status, app templates and Build & run. Global device popups on any page.
   Talks to the host bridge directly (user port 8877). No eval, no innerHTML, textContent only. */
(function () {
  "use strict";
  var BASE = "http://" + location.hostname + ":8877";
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var st = { status: null, ev: -1, shown: false, sess: "main", sending: false, setup: null, proj: "", tpls: null };
  var L = (function () { var en = false; try { en = localStorage.getItem("mgdesk.lang") === "en"; } catch (e) { /* storage blocked */ } return function (de, e) { return en ? e : de; }; })();

  function el(tag, cls, txt) { var e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }
  function button(cls, txt, title, fn) { var b = el("button", cls, txt); b.type = "button"; if (title) b.title = title; b.onclick = fn; return b; }
  function api(path, body) {
    var o = body === undefined ? {} : { method: "POST", headers: { "X-MGD": "1", "Content-Type": "application/json" }, body: JSON.stringify(body) };
    return fetch(BASE + path, o).then(function (r) { return r.json(); });
  }
  function gui(path, body) {
    var o = body === undefined ? {} : { method: "POST", headers: { "X-MGD": "1", "Content-Type": "application/json" }, body: JSON.stringify(body) };   // the Desk answers 404 to a POST without X-MGD
    return fetch(path, o).then(function (r) { return r.json(); });
  }
  function hex32() { var a = new Uint8Array(16); crypto.getRandomValues(a); return Array.prototype.map.call(a, function (b) { return ("0" + b.toString(16)).slice(-2); }).join(""); }
  function gb(n) { return (n / 1073741824).toFixed(1) + " GB"; }
  function store(k, v) { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { return null; } }

  /* ---------- Machine God chat (the same chat backend as the Desk chat: /api/chat/send + /api/chat/poll) ---------- */
  var log, input, chatBox, fab, typing;
  function say(cls, text) {
    if (!log) return;
    var m = el("div", "and-msg " + cls, text); log.appendChild(m); log.scrollTop = log.scrollHeight; return m;
  }
  var PREAMBLE = "You are working inside the Android Workbench page of Machine God. The owner sees a virtual phone next to this chat. " +
    "Use the shell command `mgd-android` (run `mgd-android --help`): phone start|stop, shot, tap, swipe, key, text, ls/read/write for this session's project folder, " +
    "build, install-apk, install-app frankenstein, run, geo, welt. Any kind of app is fine: native Kotlin/Compose, Java, web/PWA in a WebView, 2D games, Flutter, React Native. " +
    "Build apps with Gradle through `mgd-android build <project>`; install them on the phone and check with `mgd-android shot`. " +
    "The owner's 'Setup everything' button installs and repairs the toolchain; never ask them to install things by hand. Answer briefly. The owner says: ";
  function conv() { return "android-" + st.sess; }
  function send(text) {
    if (!text || st.sending) return;
    st.sending = true; say("u", text); openChat(true);
    var key = "mgd.android.pre." + st.sess, first = !store(key);
    var ctx = st.proj ? "[current project folder: " + st.proj + "] " : "";
    if (typing) typing.hidden = false;
    var done = function () { st.sending = false; if (typing) typing.hidden = true; };
    gui("/api/chat/send", { text: (first ? PREAMBLE : "") + ctx + text, conv: conv(), request_id: hex32() }).then(function (r) {
      if (r.error) { say("e", r.error); done(); return; }
      if (first) store(key, "1");
      var after = 0, bubble = null;
      (function tick() {
        gui("/api/chat/poll?job=" + encodeURIComponent(r.job) + "&after=" + after).then(function (p) {
          if (p.error) { say("e", p.error); done(); return; }
          after = p.next;
          p.events.forEach(function (e) {
            if (e.kind !== "text" && e.kind !== "result") return;
            if (!bubble) bubble = say("f", "");
            if (!bubble.dataset.k || e.kind === "result") bubble.textContent = e.text;
            if (e.kind === "result") bubble.dataset.k = "r";
            log.scrollTop = log.scrollHeight;
          });
          if (p.done) done(); else setTimeout(tick, 900);
        }).catch(function () { say("e", L("Chat-Verbindung unterbrochen.", "Chat connection lost.")); done(); });
      })();
    }).catch(function (e) { say("e", L("Chat nicht erreichbar: ", "Chat unreachable: ") + e); done(); });
  }
  function openChat(on) {
    if (!root) return;
    root.classList.toggle("chat-open", on === undefined ? !root.classList.contains("chat-open") : !!on);
    if (root.classList.contains("chat-open") && input && on !== true) input.focus();
  }

  /* ---------- page ---------- */
  var root, grid, phoneCell, fit, side, img, ph, info, sessSel, clsSel, meter, setupBox, setupPill, setupBtn, tplBox, projSel, projOut;
  function build() {
    if (root) return;
    var panes = $("#panes"); if (!panes) return;
    root = el("div", "pane page and-root"); root.id = "p-android"; panes.appendChild(root);

    /* toolbar: everything that changes the workbench, in one row that wraps */
    var top = el("div", "and-top"); root.appendChild(top);
    top.appendChild(el("b", "and-title", L("Android-Werkbank", "Android Workbench")));
    setupBtn = button("and-setup-btn", L("⚡ Alles einrichten", "⚡ Setup everything"),
      L("Prüft alles (SDK, Emulator, Handy, Gradle/JDK, Vorlagen) und richtet Fehlendes sofort ein, ohne Rückfrage", "Checks everything (SDK, emulator, phone, Gradle/JDK, templates) and installs what is missing right away, no questions"), runSetup);
    top.appendChild(setupBtn);
    setupPill = el("span", "and-pill", L("nicht geprüft", "not checked")); top.appendChild(setupPill);
    var grow = el("span", "and-grow"); top.appendChild(grow);
    sessSel = el("select"); sessSel.title = L("Sitzung: jede hat ihren eigenen Projektordner", "Session: each has its own project folder");
    sessSel.onchange = function () { api("/android/session/use", { id: sessSel.value }).then(function () { refresh(); syncProjects(); }); };
    top.appendChild(sessSel);
    top.appendChild(button("", L("+ Sitzung", "+ Session"), L("Neue Sitzung", "New session"), function () {
      var n = prompt(L("Name der neuen Sitzung:", "Name of the new session:"), "App " + (sessSel.options.length + 1)); if (!n) return;
      api("/android/session/new", { name: n, own_phone: false }).then(function (r) { if (r.error) say("e", r.error); }).then(refresh);
    }));
    clsSel = el("select"); clsSel.title = L("Handy-Klasse (nur bei ausgeschaltetem Handy änderbar)", "Phone class (only while the phone is off)");
    clsSel.onchange = function () { api("/android/profile/set", { id: clsSel.value }).then(function (r) { if (r.error) say("e", r.error); }).then(refresh); };
    top.appendChild(clsSel);
    top.appendChild(button("and-go", L("▶ Handy an", "▶ Phone on"), "", startPhone));
    top.appendChild(button("", L("■ Aus", "■ Off"), L("Handy ausschalten (Apps und Daten bleiben)", "Stop the phone (apps and data stay)"), function () { api("/android/phone/stop", {}); }));

    grid = el("div", "and-grid"); root.appendChild(grid);
    phoneCell = el("div", "and-cell and-phonecell"); grid.appendChild(phoneCell);
    fit = el("div", "and-fit"); phoneCell.appendChild(fit);
    var P = window.mgdPhone3D;
    var inp = function (b) { return api("/android/input", b).then(function () { setTimeout(screen, 350); }); };
    if (P) {   /* 3D phone (android_phone.js): black model, keys, tilt, shake, portrait/landscape */
      ph = P.make({
        onTap: function (x, y) { inp({ kind: "tap", x: x, y: y }); },
        onSwipe: function (x1, y1, x2, y2, ms) { inp({ kind: "swipe", x1: x1, y1: y1, x2: x2, y2: y2, ms: ms }); },
        onKey: function (k, long) { inp({ kind: "key", key: k, long: !!long }); },
        onPower: function (long) { var p = st.status && st.status.phone; if (!p || !p.running) startPhone(); else inp({ kind: "key", key: "KEYCODE_POWER", long: !!long }); },
        onRotate: function (r) { inp({ kind: "rotate", rotation: r }); },
        onShake: function () { inp({ kind: "shake" }); },
        onAccel: function (a) { api("/android/input", { kind: "accel", x: a.x, y: a.y, z: a.z }); }
      });
      img = ph.img; fit.appendChild(ph.root);
      new MutationObserver(layout).observe(ph.dev, { attributes: true, attributeFilter: ["class"] });   /* rotate -> rearrange */
    } else {
      var box = el("div", "and-phone"); img = el("img"); img.alt = "virtual phone"; img.draggable = false;
      var off = el("div", "and-off", L("Das virtuelle Handy ist aus.", "The virtual phone is off.")); off.id = "and-off";
      box.appendChild(img); box.appendChild(off); fit.appendChild(box);
      var down = null;
      var pos = function (ev) { var r = img.getBoundingClientRect(); return [Math.round((ev.clientX - r.left) / r.width * (img.naturalWidth || 720)), Math.round((ev.clientY - r.top) / r.height * (img.naturalHeight || 1600))]; };
      img.addEventListener("mousedown", function (ev) { down = pos(ev); ev.preventDefault(); });
      img.addEventListener("mouseup", function (ev) {
        if (!down) return; var u = pos(ev), d = down; down = null;
        var far = Math.abs(u[0] - d[0]) + Math.abs(u[1] - d[1]) > 24;
        api("/android/input", far ? { kind: "swipe", x1: d[0], y1: d[1], x2: u[0], y2: u[1] } : { kind: "tap", x: u[0], y: u[1] });
      });
    }

    /* chat: docked panel; on narrow screens a drawer opened by the bubble */
    chatBox = el("div", "and-cell and-chat"); grid.appendChild(chatBox);
    var ch = el("div", "and-chathead"); chatBox.appendChild(ch);
    ch.appendChild(el("span", "and-bubble-ico", "💬"));
    ch.appendChild(el("b", "", "Machine God"));
    ch.appendChild(el("span", "and-chatsub", L("baut mit dir an deiner App", "builds your app with you")));
    ch.appendChild(button("and-x", "×", L("Chat schließen", "Close chat"), function () { openChat(false); }));
    log = el("div", "and-log"); chatBox.appendChild(log);
    typing = el("div", "and-typing", L("Machine God arbeitet …", "Machine God is working …")); typing.hidden = true; chatBox.appendChild(typing);
    var chips = el("div", "and-chips"); chatBox.appendChild(chips);
    [[L("Bauen & aufs Handy", "Build & install"), L("Baue das aktuelle Projekt, installiere es auf dem Handy, starte es und prüfe mit einem Screenshot, ob es läuft.", "Build the current project, install it on the phone, start it and check with a screenshot that it runs.")],
     [L("Was siehst du?", "What do you see?"), L("Mach einen Screenshot vom Handy und beschreibe kurz, was zu sehen ist.", "Take a screenshot of the phone and briefly describe what is on it.")],
     [L("Fehler beheben", "Fix errors"), L("Bau das aktuelle Projekt und behebe alle Build-Fehler, bis es grün ist.", "Build the current project and fix every build error until it is green.")]].forEach(function (c) {
      chips.appendChild(button("and-chip", c[0], c[1], function () { send(c[1]); }));
    });
    var inr = el("div", "and-in"); chatBox.appendChild(inr);
    input = el("textarea"); input.rows = 2; input.placeholder = L("Sag Machine God, welche App er bauen soll … (Enter senden, Shift+Enter neue Zeile)", "Tell Machine God what app to build … (Enter sends, Shift+Enter new line)");
    var go = function () { var t = input.value.trim(); input.value = ""; send(t); };
    input.onkeydown = function (e) { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); go(); } };
    inr.appendChild(input); inr.appendChild(button("and-send", L("Senden", "Send"), "", go));

    /* side: setup steps, templates + projects, status, load meter */
    side = el("div", "and-cell and-side"); grid.appendChild(side);
    info = el("div", "and-card"); side.appendChild(info);
    setupBox = el("div", "and-card and-setup"); side.appendChild(setupBox);
    tplBox = el("div", "and-card and-tpls"); side.appendChild(tplBox);
    meter = el("div", "and-meter"); side.appendChild(meter);

    fab = button("and-fab", "💬", L("Mit Machine God sprechen", "Talk to Machine God"), function () { openChat(); });
    root.appendChild(fab);

    say("f", L("Hallo. Sag mir, welche App du willst – nativ, Web/PWA, Spiel, Flutter oder React Native – und ich baue sie auf dem Handy. „Alles einrichten“ prüft und installiert vorher alles Nötige.",
      "Hi. Tell me what app you want – native, web/PWA, game, Flutter or React Native – and I build it on the phone. 'Setup everything' checks and installs everything it needs first."));
    renderSetup(); renderTemplates();
    if (window.ResizeObserver) { var ro = new ResizeObserver(function () { lastKey = ""; layout(); }); ro.observe(root); ro.observe(top); if (ph) ro.observe(ph.root.querySelector(".ph-bar")); }   /* toolbar/phone-bar rows change the space */ else window.addEventListener("resize", layout);
    layout();
  }
  function startPhone() { api("/android/phone/start", {}).then(function (r) { if (r.error) say("e", r.error); }); }

  /* responsive arrangement: width class + phone orientation decide the grid; the phone is scaled to its cell so it never covers text */
  var lastKey = "";
  function layout() {
    if (!root || !root.classList.contains("on")) return;
    if (document.documentElement.classList.contains("mgmod")) {   /* full-stage module: exactly the visible height, also under the Desk's CSS zoom */
      var z = parseFloat(getComputedStyle(document.documentElement).zoom) || 1;
      var hh = Math.floor((innerHeight - Math.max(0, root.getBoundingClientRect().top)) / z) - 2;
      if (Math.abs((parseFloat(root.style.height) || 0) - hh) > 1) root.style.height = hh + "px";
    }
    var W = root.clientWidth, H = root.clientHeight, land = !!(ph && ph.isLand());
    var mode = W >= 1100 ? "wide" : W >= 720 ? "mid" : "narrow";
    ["wide", "mid", "narrow"].forEach(function (m) { root.classList.toggle("and-" + m, m === mode); });
    root.classList.toggle("and-land", land);
    if (mode !== "narrow") root.classList.remove("chat-open");
    var nw = ph ? (land ? 660 : 380) : 300;
    if (fit.firstChild) fit.firstChild.style.width = nw + "px";   /* set the natural width first, then the bar's wrapped height is real */
    var bar = ph ? ph.root.querySelector(".ph-bar") : null, barH = bar ? bar.offsetHeight + 10 : 0;
    var nh = ph ? (land ? 370 : 660) + barH : 640;
    var topH = (root.querySelector(".and-top") || {}).offsetHeight || 50, availH = H - topH - 40;
    var aw = mode === "wide" ? (land ? W - 60 : Math.min(470, W * 0.34)) : mode === "mid" ? (land ? W - 50 : W * 0.44) : W - 30;
    var ah = mode === "narrow" ? availH * (land ? 0.55 : 0.75) : land ? availH * (mode === "wide" ? 0.5 : 0.48) : availH;
    var s = Math.max(0.3, Math.min(1.1, aw / nw, Math.max(200, ah) / nh));
    var key = [mode, land, Math.round(s * 100)].join(":"); if (key === lastKey) return; lastKey = key;
    fit.style.width = Math.round(nw * s) + "px"; fit.style.height = Math.round(nh * s) + "px";
    if (fit.firstChild) { fit.firstChild.style.transform = "scale(" + s.toFixed(3) + ")"; fit.firstChild.style.width = nw + "px"; }
  }

  function renderInfo() {
    var s = st.status; if (!s || !info) return;
    info.textContent = "";
    if (!s.installed) {
      info.appendChild(el("h3", "", s.installing ? L("Die Werkbank wird eingerichtet …", "Setting up the workbench …") : L("Die Werkbank ist noch nicht eingerichtet", "The workbench is not set up yet")));
      info.appendChild(el("p", "", L("Ein Klick auf „Alles einrichten“ lädt JDK, Android-SDK mit Emulator und Systemabbild und Gradle nach ~/Android (", "One click on 'Setup everything' downloads the JDK, the Android SDK with emulator and system image, and Gradle into ~/Android (") +
        gb(s.need_bytes) + L(", frei: ", ", free: ") + gb(s.free_bytes) + L("). Mit dem Klick akzeptierst du die Android-SDK-Lizenz (", "). The click accepts the Android SDK license (") + s.licenses + ")."));
    } else {
      var p = s.phone || {};
      info.appendChild(el("h3", "", L("Handy: ", "Phone: ") + (p.booted ? L("läuft", "running") : p.running ? L("startet …", "booting …") : L("aus", "off"))));
      info.appendChild(el("p", "", L("Apps und Daten bleiben auf dem Handy wie bei einem echten Gerät. Drehen, Schütteln und Neigen gehen über die Knöpfe unter dem Handy.", "Apps and data stay on the phone like on a real device. Rotate, shake and tilt with the buttons below the phone.")));
    }
  }

  /* ---------- Setup everything ---------- */
  var ICON = { wait: "○", check: "◌", ok: "✓", fixing: "⟳", fixed: "✓", warn: "!", fail: "✗" };
  function runSetup() {
    setupBtn.disabled = true;
    api("/android/setup/run", {}).then(function (r) { if (r.error) say("e", r.error); pollSetup(); }).catch(function () { setupBtn.disabled = false; say("e", L("Android-Brücke nicht erreichbar.", "Android bridge not reachable.")); });
  }
  var setupTimer = 0;
  function pollSetup() {
    clearTimeout(setupTimer);
    api("/android/setup").then(function (s) {
      st.setup = s; renderSetup();
      if (s.running) setupTimer = setTimeout(pollSetup, 900); else { setupBtn.disabled = false; if (s.finished) { refresh(); renderTemplates(true); } }
    }).catch(function () { setupBtn.disabled = false; });
  }
  function renderSetup() {
    if (!setupBox) return;
    var s = st.setup; setupBox.textContent = "";
    var h = el("div", "and-cardhead"); h.appendChild(el("h3", "", L("Einrichtung", "Setup")));
    h.appendChild(button("and-mini", L("Prüfen & einrichten", "Check & set up"), "", runSetup)); setupBox.appendChild(h);
    if (!s || !s.steps.length) {
      setupBox.appendChild(el("p", "and-dim", L("Noch nicht geprüft. Ein Klick prüft SDK, Emulator, Handy (AVD), platform-tools, build-tools, Gradle/JDK und die App-Vorlagen und repariert alles Fehlende ohne Rückfrage.",
        "Not checked yet. One click checks SDK, emulator, phone (AVD), platform-tools, build-tools, Gradle/JDK and the app templates, and repairs anything missing without asking.")));
      setupPill.textContent = L("nicht geprüft", "not checked"); setupPill.className = "and-pill"; return;
    }
    var done = s.steps.filter(function (x) { return x.status !== "wait" && x.status !== "check" && x.status !== "fixing"; }).length;
    var bad = s.steps.filter(function (x) { return x.status === "fail"; }).length, warn = s.steps.filter(function (x) { return x.status === "warn"; }).length;
    setupPill.textContent = s.running ? L("prüft ", "checking ") + done + "/" + s.steps.length : bad ? bad + L(" Problem(e)", " problem(s)") : L("alles bereit", "all ready") + (warn ? " · " + warn + L(" Hinweis(e)", " note(s)") : "");
    setupPill.className = "and-pill " + (s.running ? "run" : bad ? "bad" : "ok");
    var ul = el("ul", "and-steps"); setupBox.appendChild(ul);
    s.steps.forEach(function (x) {
      var li = el("li", "st-" + x.status); li.appendChild(el("i", "", ICON[x.status] || "·"));
      var t = el("span", "", x.label); li.appendChild(t);
      if (x.detail && x.status !== "ok") li.appendChild(el("small", "", x.detail)); else if (x.detail) li.title = x.detail;
      ul.appendChild(li);
    });
  }

  /* ---------- templates + projects + Build & run ---------- */
  var pkgs = {}; try { pkgs = JSON.parse(store("mgd.android.pkgs") || "{}"); } catch (e) { pkgs = {}; }
  function renderTemplates(force) {
    if (!tplBox) return;
    if (!st.tpls || force) { api("/android/templates").then(function (r) { st.tpls = r.templates || []; drawTemplates(); }).catch(function () {}); }
    drawTemplates();
  }
  function drawTemplates() {
    tplBox.textContent = "";
    tplBox.appendChild(el("h3", "", L("Neue App", "New app")));
    var g = el("div", "and-tplgrid"); tplBox.appendChild(g);
    (st.tpls || []).forEach(function (t) {
      var b = button("and-tpl k-" + t.kind, "", t.ready ? "" : L("Vorlage wird angelegt; zum Bauen fehlt noch: ", "Template is created; building still needs: ") + t.toolchain, function () { newProject(t); });
      b.appendChild(el("b", "", t.name)); b.appendChild(el("small", "", t.buildable ? L("baut hier direkt", "builds right here") : t.ready ? L("Werkzeug da", "toolchain ready") : L("braucht ", "needs ") + t.toolchain));
      g.appendChild(b);
    });
    var row = el("div", "and-row"); tplBox.appendChild(row);
    projSel = el("select"); projSel.title = L("Aktuelles Projekt (Machine God bekommt es als Kontext)", "Current project (Machine God gets it as context)");
    projSel.onchange = function () { st.proj = projSel.value; store("mgd.android.proj." + st.sess, st.proj); };
    row.appendChild(projSel);
    row.appendChild(button("and-go", L("▶ Bauen & starten", "▶ Build & run"), L("Gradle-Build, aufs Handy installieren, starten", "Gradle build, install on the phone, launch"), buildRun));
    projOut = el("div", "and-dim and-projout"); tplBox.appendChild(projOut);
    syncProjects();
  }
  function syncProjects() {
    if (!projSel) return;
    api("/android/files").then(function (list) {
      var dirs = (list || []).filter(function (f) { return f.dir; }).map(function (f) { return f.name; });
      var want = st.proj || store("mgd.android.proj." + st.sess) || dirs[dirs.length - 1] || "";
      projSel.textContent = "";
      if (!dirs.length) { var o = el("option", "", L("(noch kein Projekt)", "(no project yet)")); o.value = ""; projSel.appendChild(o); }
      dirs.forEach(function (d) { var o = el("option", "", d); o.value = d; projSel.appendChild(o); });
      projSel.value = dirs.indexOf(want) >= 0 ? want : dirs[0] || ""; st.proj = projSel.value;
    }).catch(function () {});
  }
  function newProject(t) {
    var n = prompt(L("Name der App:", "App name:"), L("Meine App", "My app")); if (!n) return;
    api("/android/project/new", { template: t.id, name: n }).then(function (r) {
      if (r.error) { say("e", r.error); return; }
      if (r.package) { pkgs[r.project] = r.package; store("mgd.android.pkgs", JSON.stringify(pkgs)); }
      st.proj = r.project; store("mgd.android.proj." + st.sess, r.project); syncProjects();
      say("f", L("Projekt „", "Project '") + r.project + L("“ angelegt (", "' created (") + t.name + L("). Sag mir, was die App können soll, oder drück „Bauen & starten“.", "). Tell me what the app should do, or press 'Build & run'."));
      openChat(true); if (input) { input.value = L("Erweitere das Projekt " + r.project + " so, dass ", "Extend the project " + r.project + " so that "); input.focus(); }
    });
  }
  function buildRun() {
    var proj = st.proj; if (!proj) { say("e", L("Erst eine Vorlage wählen.", "Pick a template first.")); return; }
    projOut.textContent = L("Baue ", "Building ") + proj + " …";
    api("/android/build", { sub: proj }).then(function (r) {
      if (r.error) { projOut.textContent = r.error; return; }
      (function poll() {
        api("/android/job?id=" + encodeURIComponent(r.job)).then(function (j) {
          if (j.status === "running") { projOut.textContent = L("Baue … ", "Building … ") + ((j.log || []).slice(-1)[0] || ""); setTimeout(poll, 1500); return; }
          if (j.status !== "ok" || !j.apks.length) { projOut.textContent = L("Build fehlgeschlagen: ", "Build failed: ") + (j.log || []).slice(-3).join(" | "); say("e", L("Build von ", "Build of ") + proj + L(" fehlgeschlagen. „Fehler beheben“ lässt Machine God es reparieren.", " failed. 'Fix errors' lets Machine God repair it.")); return; }
          var apk = j.apks.filter(function (a) { return a.indexOf(proj + "/") === 0; })[0] || j.apks[0];
          projOut.textContent = L("Installiere ", "Installing ") + apk + " …";
          api("/android/apk/install", { path: apk }).then(function (ir) {
            if (!ir.ok) { projOut.textContent = ir.error || L("Installation fehlgeschlagen (läuft das Handy?)", "Install failed (is the phone running?)"); return; }
            var pkg = pkgs[proj];
            if (!pkg) { projOut.textContent = L("Installiert. Starte die App auf dem Handy.", "Installed. Open the app on the phone."); return; }
            api("/android/app/run", { package: pkg }).then(function (rr) { projOut.textContent = rr.ok ? L("Läuft auf dem Handy ✓", "Running on the phone ✓") : L("Installiert, Start fehlgeschlagen.", "Installed, launch failed."); setTimeout(screen, 1200); });
          });
        });
      })();
    });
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
      if (!m.running) { meter.appendChild(el("div", "and-mnote", c ? L("Gewählt: ", "Selected: ") + c + L(". Starte das Handy, dann erscheint die geschätzte Last.", ". Start the phone to see the estimated load.") : "")); return; }
      [[L("Auslastung", "Load"), m.util_pct, "%"], ["RAM", m.ram_pct, "%"]].forEach(function (r) {
        var row = el("div", "and-mrow"), bar = el("div", "and-mbar"), fill = el("i"); fill.style.width = Math.min(100, r[1]) + "%";
        if (r[1] > 85) fill.className = "hot"; bar.appendChild(fill);
        row.appendChild(el("span", "", r[0])); row.appendChild(bar); row.appendChild(el("b", "", r[1] + " " + r[2])); meter.appendChild(row);
      });
      meter.appendChild(el("div", "and-mrow2", L("Leistung ≈ ", "Power ≈ ") + (m.power_mw / 1000).toFixed(2) + " W · " + L("Akku hält ≈ ", "battery lasts ≈ ") + m.runtime_h + " h" + (m.throttled ? L(" · drosselt (Hitze)", " · throttling (heat)") : "")));
    }).catch(function () {});
  }
  function refresh() {
    syncClass();
    return api("/android/status").then(function (s) { st.status = s; syncSessions(); renderInfo(); }).catch(function () {
      if (info) { info.textContent = ""; info.appendChild(el("p", "", L("Die Android-Brücke ist nicht erreichbar. Starte Machine God mit seiner Android-Brücke (bin/mgd up).", "The Android bridge is not reachable. Start Machine God with its Android bridge (bin/mgd up)."))); }
    });
  }
  function events() {
    api("/android/events?after=" + st.ev).then(function (r) {
      (r.events || []).forEach(function (e) { st.ev = e.i; if (e.kind !== "progress") say(e.kind === "error" ? "e" : "f", e.text); });   /* progress lines live on the setup step */
      if (r.events && r.events.length) refresh();
    }).catch(function () {});
  }
  function screen() {
    var p = st.status && st.status.phone;
    var off = $("#and-off");
    if (p && p.booted) { img.src = BASE + "/android/screen.png?t=" + Date.now(); if (ph) ph.setOn(true); else if (off) off.style.display = "none"; }
    else { var tx = p && p.running ? L("Das Handy startet …", "The phone is booting …") : L("Das virtuelle Handy ist aus. „▶ Handy an“ oder Ein/Aus drücken.", "The virtual phone is off. Press '▶ Phone on' or the power key."); img.removeAttribute("src"); if (ph) ph.setOn(false, tx); else if (off) { off.style.display = ""; off.textContent = tx; } }
  }
  var t1 = 0, t2 = 0, t3 = 0, t4 = 0;
  function open() {
    build(); if (!root) return;
    document.querySelectorAll(".tab").forEach(function (x) { x.classList.remove("on"); });
    document.querySelectorAll(".pane").forEach(function (x) { x.classList.toggle("on", x === root); });
    st.shown = true; refresh(); pollSetup(); layout();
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

  window.mgdAndroid = { open: open, layout: layout };

  function init() {
    var cb = $("#cb"); if (!cb || $("#ab")) return;
    var b = el("button", "", "Android Workstation"); b.id = "ab"; b.type = "button"; b.title = "Virtual Android phone, app development and phone connection";
    b.onclick = open; cb.parentNode.insertBefore(b, cb);
    pops = el("div"); pops.id = "and-pops"; document.body.appendChild(pops); poll();
  }
  document.readyState !== "loading" ? init() : document.addEventListener("DOMContentLoaded", init);
})();
