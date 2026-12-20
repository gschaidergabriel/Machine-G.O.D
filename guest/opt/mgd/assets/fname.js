/* fname.js: the self-chosen second name in the header, next to THE MACHINE G.O.D.. Shown wordlessly (no label, no announcement) once /api/name has one;
   a click shows the plain-language meaning for 20 s, then it reverts. Plain ES2019, no eval, text only via textContent. */
(function () {
  "use strict";
  var SHOW_MS = 20000, POLL_MS = 60000, timer = null, pop = null;
  var css = "#hd .trow{display:flex;align-items:baseline;gap:12px;position:relative}#hd .trow .sub{margin:0!important}" +
    "#fname{background:none;border:0;padding:0;margin:0;font:inherit;font-size:13px;letter-spacing:2.4px;color:#c9ccd2;opacity:.82;cursor:pointer;text-transform:none;box-shadow:none}" +
    "#fname:hover{opacity:1;color:#fff}#fname[hidden]{display:none}" +
    "#fnx{position:absolute;left:0;top:100%;margin-top:6px;z-index:60;max-width:340px;padding:8px 11px;background:#121214;border:1px solid #26262b;color:#ececf0;font-size:12px;letter-spacing:.2px;line-height:1.45;white-space:normal}";
  var st = document.createElement("style");
  st.textContent = css;
  document.head.appendChild(st);

  function hide() {
    if (timer) { clearTimeout(timer); timer = null; }
    if (pop) { pop.remove(); pop = null; }
  }

  function show(meaning) {
    hide();
    pop = document.createElement("div");
    pop.id = "fnx";
    pop.setAttribute("role", "status");
    pop.textContent = meaning;
    document.querySelector("#hd .trow").appendChild(pop);
    timer = setTimeout(hide, SHOW_MS);                         // reverts by itself after 20 s
  }

  function load() {
    fetch("/api/name", { cache: "no-store" }).then(function (r) { return r.json(); }).then(function (d) {
      var b = document.getElementById("fname");
      if (!b) return;
      if (d && d.name) {
        if (b.textContent !== d.name) b.textContent = d.name;
        b.dataset.meaning = d.meaning || "";
        b.hidden = false;
      } else {
        b.hidden = true;
      }
    }).catch(function () {});
  }

  document.addEventListener("DOMContentLoaded", function () {
    var b = document.getElementById("fname");
    if (!b) return;
    b.addEventListener("click", function () { if (b.dataset.meaning) show(b.dataset.meaning); });
    load();
    setInterval(load, POLL_MS);
  });
})();
