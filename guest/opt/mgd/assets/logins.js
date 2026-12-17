/* MGD "Logins": the owner moves the login cookies of ticked sites from his own Chrome into Machine God's Chrome, then Machine God sets itself up.
   The copy happens on the host and needs a YES on a desktop dialog only the human can click; this panel never sees a cookie value. Vanilla JS, no eval. */
(function () {
  "use strict";
  var $ = function (s, r) { return (r || document).querySelector(s); };
  function el(tag, cls, txt) { var e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }
  function jf(url, opt) {
    return fetch(url, opt).then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, j: j }; }); });
  }
  var ui = {}, presets = {}, all = [], busy = false;

  function say(t, bad) { ui.msg.textContent = t; ui.msg.className = "mgl-msg" + (bad ? " mgl-bad" : ""); }
  function chosen() { return [].map.call(ui.list.querySelectorAll("input:checked"), function (c) { return c.value; }); }
  function refreshBtn() { var n = chosen().length; ui.go.textContent = "Move " + n + " site" + (n === 1 ? "" : "s"); ui.go.disabled = busy || !n; }

  function draw() {
    var q = ui.filter.value.trim().toLowerCase(), keep = chosen();
    ui.list.textContent = "";
    all.filter(function (s) { return !q || s.domain.indexOf(q) >= 0 || keep.indexOf(s.domain) >= 0; }).forEach(function (s) {
      var l = el("label", "mgl-row"), c = el("input"); c.type = "checkbox"; c.value = s.domain; c.checked = keep.indexOf(s.domain) >= 0;
      c.addEventListener("change", refreshBtn);
      l.appendChild(c); l.appendChild(el("span", "mgl-dom", s.domain)); l.appendChild(el("span", "mgl-cnt", String(s.count)));
      ui.list.appendChild(l);
    });
    refreshBtn();
  }
  function loadSites() {
    if (!ui.sel.value) return;
    say("Reading the site list (names and counts only)...");
    jf("/api/logins/sites?profile=" + encodeURIComponent(ui.sel.value)).then(function (r) {
      if (!r.ok) { say(r.j.error || "Could not read that profile", true); return; }
      all = r.j.sites || []; ui.list.textContent = ""; draw();
      say(all.length ? all.length + " sites found. Tick the ones you want in Machine God." : "No cookies in that profile.");
    });
  }
  function preset(name) {
    var want = presets[name] || [];
    [].forEach.call(ui.list.querySelectorAll("input"), function (c) { if (want.indexOf(c.value) >= 0) c.checked = true; });
    refreshBtn();
  }
  function line(ok, text) { var d = el("div", "mgl-check " + (ok === true ? "mgl-ok" : ok === false ? "mgl-bad" : "mgl-unk"), (ok === true ? "OK  " : ok === false ? "NO  " : "??  ") + text); ui.report.appendChild(d); }
  function report(r) {
    ui.report.textContent = "";
    var c = r.codex || {}, ext = r.extension && String(r.extension).indexOf("not loaded") !== 0;
    line(!!r.chrome, "Machine God's Chrome is running");
    line(!!ext, "Machine God browser extension" + (r.extension && !ext ? " (" + r.extension + ")" : ""));
    line(r.chatgpt === "logged_in" ? true : r.chatgpt === "logged_out" ? false : null,
         r.chatgpt === "logged_in" ? "ChatGPT looks logged in" : r.chatgpt === "logged_out" ? "ChatGPT shows logged out: log in once in the Browser tab" : "ChatGPT state unknown (text check only)");
    line(!!c.codex_cli, "Codex CLI found"); line(!!c.chatgpt_task, "chatgpt-task found");
    line(c["pcbridge-gate"] === "active", "pcbridge-gate " + (c["pcbridge-gate"] || "?")); line(c["pcbridge-remote"] === "active", "pcbridge-remote " + (c["pcbridge-remote"] || "?"));
    if (r.codex_bridge_switch) line(!!(r.codex_bridge_switch.chatgpt || {}).on, "Codex bridge switch in Machine God is ON");
    if (r.error) line(false, r.error);
  }
  function go() {
    var d = chosen();
    if (busy || !d.length) return;
    busy = true; refreshBtn(); ui.report.textContent = "";
    say("Waiting for YOU to click Yes in the dialog on your desktop (2 minutes)...");
    jf("/api/logins/transfer", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ profile: ui.sel.value, domains: d }) }).then(function (r) {
      if (!r.ok) { busy = false; refreshBtn(); say(r.j.error || "Transfer failed", true); return; }
      say("Moved " + r.j.cookies + " cookies for " + r.j.domains + " site(s). Machine God is setting itself up...");
      return jf("/api/logins/setup", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }).then(function (s) {
        busy = false; refreshBtn();
        if (!s.ok) { say(s.j.error || "Setup check failed", true); return; }
        say("Done. Self-setup report:"); report(s.j);
      });
    }).catch(function (e) { busy = false; refreshBtn(); say("Request failed: " + e.message, true); });
  }
  function build() {
    var ov = el("div", "mgl-overlay mgl-hidden"), box = el("div", "mgl-box");
    var head = el("div", "mgl-head"); head.appendChild(el("b", "", "MOVE MY LOGINS INTO MACHINE GOD"));
    var x = el("button", "mgl-btn", "Close"); x.type = "button"; x.addEventListener("click", close); head.appendChild(x);
    box.appendChild(head);
    box.appendChild(el("p", "mgl-note", "Copies the login cookies of the sites you tick from YOUR Chrome into Machine God's browser, so those accounts are signed in there. Passwords and history are not copied. A confirmation dialog opens on your desktop and only you can click it."));
    var row = el("div", "mgl-bar"); ui.sel = el("select", "mgl-sel"); ui.sel.addEventListener("change", loadSites);
    ui.filter = el("input", "mgl-filter"); ui.filter.placeholder = "filter sites"; ui.filter.addEventListener("input", draw);
    row.appendChild(ui.sel); row.appendChild(ui.filter); box.appendChild(row);
    ui.pre = el("div", "mgl-bar"); box.appendChild(ui.pre);
    ui.list = el("div", "mgl-list"); box.appendChild(ui.list);
    ui.go = el("button", "mgl-btn mgl-primary", "Move 0 sites"); ui.go.type = "button"; ui.go.addEventListener("click", go); box.appendChild(ui.go);
    ui.msg = el("div", "mgl-msg"); box.appendChild(ui.msg);
    ui.report = el("div", "mgl-report"); box.appendChild(ui.report);
    ov.appendChild(box); ov.addEventListener("click", function (e) { if (e.target === ov) close(); });
    document.body.appendChild(ov); ui.ov = ov;
  }
  function open() {
    if (!ui.ov) build();
    ui.ov.classList.remove("mgl-hidden"); say("Loading your Chrome profiles...");
    jf("/api/logins/profiles").then(function (r) {
      var ps = (r.j.profiles || []).filter(function (p) { return p.has_cookies; }); presets = r.j.presets || {};
      ui.sel.textContent = ""; ui.pre.textContent = "";
      if (!r.ok || !ps.length) { say((r.j && r.j.error) || "No Chrome profile with cookies found on the host (is mgd-bridge running?)", true); return; }
      ps.forEach(function (p) { var o = el("option", "", p.name + " (" + p.dir + ")"); o.value = p.dir; ui.sel.appendChild(o); });
      Object.keys(presets).forEach(function (n) { var b = el("button", "mgl-btn", "Tick " + n); b.type = "button"; b.addEventListener("click", function () { preset(n); }); ui.pre.appendChild(b); });
      loadSites();
    });
  }
  function close() { if (ui.ov) ui.ov.classList.add("mgl-hidden"); }
  function init() {
    var anchor = $("#tmedia"); if (!anchor || $("#mgl-btn")) return;
    var b = el("button", "", "Logins"); b.id = "mgl-btn"; b.type = "button"; b.title = "Move your browser logins into Machine God"; b.addEventListener("click", open);
    var studio = [].find.call(anchor.parentNode.querySelectorAll("button"), function (x) { return x.textContent.trim() === "Studio"; });
    (studio || anchor).insertAdjacentElement("afterend", b);
  }
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") close(); });
  window.mgdLogins = { open: open, close: close };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { setTimeout(init, 400); }); else setTimeout(init, 400);
})();
