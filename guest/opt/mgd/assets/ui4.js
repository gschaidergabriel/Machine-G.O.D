/* UI v4 glue: toolbar wiring, connections popover (hidden by default), ChatGPT/Grok quick-open, focus mode, status bar, toast. No network, no storage of secrets. */
(function () {
  "use strict";
  var $ = function (i) { return document.getElementById(i); };
  function refit() { setTimeout(function () { try { S.mg && S.mg.send && S.mg.send(); } catch (e) {} }, 80); }
  window.mgdToast = function (t) { var e = $("toast"); if (!e) return; e.textContent = t; e.classList.add("on"); clearTimeout(e._t); e._t = setTimeout(function () { e.classList.remove("on"); }, 2600); };
  function focusMode(on) { document.body.classList.toggle("fs", on === undefined ? !document.body.classList.contains("fs") : on); refit(); }
  function openSite(url, label) {
    try { show("chrome"); } catch (e) { try { show("browser"); } catch (e2) {} }
    setTimeout(function () { if (window.MGD_BROWSER_GO) { window.MGD_BROWSER_GO(url); mgdToast("Opening " + label + " in the Browser tab"); } else mgdToast("Browser tab not ready"); }, 250);
  }
  function quick() {
    var q = $("ql"); if (!q || q.dataset.done) return; q.dataset.done = "1";
    [["ChatGPT", "https://chatgpt.com/", "log in once in the Browser tab"], ["Grok", "https://grok.com/", "log in once in the Browser tab"]].forEach(function (s) {
      var b = document.createElement("button"); b.type = "button"; b.className = "btn";
      b.innerHTML = "<b>" + s[0] + "</b><small>" + s[2] + "</small>"; b.onclick = function () { openSite(s[1], s[0]); };
      q.appendChild(b);
    });
  }
  function status() {
    var st = $("sst"), bar = $("sbar"), ws = typeof S !== "undefined" && S.mg && S.mg.ws; if (!st || !bar) return;
    var ok = ws && ws.readyState === 1; bar.classList.toggle("bad", !ok); st.textContent = ok ? "Connected" : "Disconnected: press Reconnect";
  }
  function init() {
    if (innerWidth > 900) document.body.classList.add("ns");               // connections popover hidden until asked for
    quick(); status(); setInterval(status, 1500);
    if ($("tfs")) $("tfs").onclick = function () { focusMode(); };
    if ($("tcmd")) $("tcmd").onclick = function () { document.dispatchEvent(new KeyboardEvent("keydown", { key: "k", ctrlKey: true, bubbles: true })); };
    if ($("tnew")) $("tnew").onclick = function () { var w = S.mg && S.mg.ws; if (w && w.readyState === 1) { w.send(CU + "/new"); setTimeout(function () { w.send(CR); }, 60); mgdToast("New session"); } else mgdToast("Console not connected"); };
    if ($("tmedia")) $("tmedia").onclick = function () { if (window.MGDMedia && MGDMedia.toggle) MGDMedia.toggle(); else mgdToast("Media viewer is not installed yet"); };
    document.addEventListener("keydown", function (e) {
      if (e.key === "F11") { e.preventDefault(); focusMode(); } else if (e.key === "Escape" && document.body.classList.contains("fs")) focusMode(false);
      else if (e.key === "Escape" && !document.body.classList.contains("ns") && innerWidth > 900) { document.body.classList.add("ns"); refit(); }
    });
    document.addEventListener("mousedown", function (e) {            // click outside closes the popover
      if (document.body.classList.contains("ns") || innerWidth <= 900) return;
      var s = $("side"), b = $("sb"); if (s && !s.contains(e.target) && b && !b.contains(e.target)) document.body.classList.add("ns");
    });
    window.MGCMDS = (window.MGCMDS || []).concat([
      { n: "Toggle focus mode", k: "F11", f: function () { focusMode(); } },
      { n: "Open ChatGPT in the Browser tab", k: "", f: function () { openSite("https://chatgpt.com/", "ChatGPT"); } },
      { n: "Open Grok in the Browser tab", k: "", f: function () { openSite("https://grok.com/", "Grok"); } }
    ]);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { setTimeout(init, 0); }); else setTimeout(init, 0);
})();
