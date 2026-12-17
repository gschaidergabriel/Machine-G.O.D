/* MGD Android Workbench: the virtual phone as a light-weight "3D" model (CSS only, no WebGL): a black generic smartphone with real-feeling keys,
   portrait/landscape, tilt (drag = the model turns AND the emulator's accelerometer follows) and shake. No eval, no innerHTML, textContent only.
   The page logic (bridge calls, chat, sessions) stays in android.js; this file only builds the device and reports user input through callbacks. */
(function (root) {
  "use strict";
  var G = 9.81, D2R = Math.PI / 180;
  var L = (function () { var en = false; try { en = root.localStorage.getItem("mgdesk.lang") === "en"; } catch (e) { /* storage blocked */ } return function (de, e) { return en ? e : de; }; })();   /* labels follow the Desk language */
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
  function r2(n) { return Math.round(n * 100) / 100 + 0; }   /* + 0 turns -0 into 0 */

  /* Model turned by rotateX(rx) rotateY(ry) (CSS degrees) -> what the phone's accelerometer reads (Android axes: x right, y up, z out of the screen).
     CSS matrix R = Rx(rx)*Ry(ry); the reading is R^T applied to "up" = (0,-1,0) in CSS coordinates, then y flipped. Upright = (0, 9.81, 0). */
  function tiltToAccel(rx, ry) {
    var a = rx * D2R, b = ry * D2R;
    return { x: r2(-G * Math.sin(a) * Math.sin(b)), y: r2(G * Math.cos(a)), z: r2(G * Math.sin(a) * Math.cos(b)) };
  }
  /* point on the displayed screen (offsetX/Y of the <img>, in its own untransformed box) -> pixel on the phone */
  function mapPoint(ox, oy, w, h, nw, nh) {
    return [clamp(Math.round(ox / Math.max(1, w) * nw), 0, nw - 1), clamp(Math.round(oy / Math.max(1, h) * nh), 0, nh - 1)];
  }

  function el(tag, cls, txt) { var e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }
  function btn(cls, txt, title, fn) { var b = el("button", cls, txt); b.type = "button"; if (title) { b.title = title; b.setAttribute("aria-label", title); } b.onclick = fn; return b; }

  function make(o) {
    var land = false, rx = 0, ry = 0, drag = null, hold = false, lastSend = 0;
    var stage = el("div", "ph-stage"), shadow = el("div", "ph-shadow"), dev = el("div", "ph-dev");
    stage.appendChild(shadow); stage.appendChild(dev);
    for (var i = 1; i <= 7; i++) { var sl = el("div", "ph-slab"); sl.style.transform = "translateZ(-" + (i * 1.3).toFixed(1) + "px)"; sl.style.filter = "brightness(" + (1 - i * 0.07).toFixed(2) + ")"; dev.appendChild(sl); }
    var body = el("div", "ph-body"), bez = el("div", "ph-bezel"), scr = el("div", "ph-screen");
    var img = el("img", "ph-img"); img.alt = "virtual phone"; img.draggable = false;
    var off = el("div", "ph-off"); off.id = "and-off";
    var gloss = el("div", "ph-gloss"), cam = el("div", "ph-cam"), spk = el("div", "ph-spk");
    scr.appendChild(img); scr.appendChild(off); scr.appendChild(gloss); bez.appendChild(scr); bez.appendChild(cam); bez.appendChild(spk); body.appendChild(bez); dev.appendChild(body);

    /* side keys: power, volume up/down; long press on power = power menu */
    function key(name, cls, title, code) {
      var k = el("button", "ph-key " + cls); k.type = "button"; k.title = title; k.setAttribute("aria-label", title); var t0 = 0;
      k.onpointerdown = function (e) { e.stopPropagation(); t0 = Date.now(); k.classList.add("down"); };
      k.onpointerup = function (e) { e.stopPropagation(); k.classList.remove("down"); var long = Date.now() - t0 > 650; if (name === "power") o.onPower(long); else o.onKey(code, false); };
      k.onpointerleave = function () { k.classList.remove("down"); };
      k.onkeydown = function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); if (name === "power") o.onPower(false); else o.onKey(code, false); } };
      dev.appendChild(k); return k;
    }
    key("power", "pwr", "Ein/Aus (lange drücken: Menü)", "KEYCODE_POWER"); key("vup", "vup", "Lauter", "KEYCODE_VOLUME_UP"); key("vdn", "vdn", "Leiser", "KEYCODE_VOLUME_DOWN");

    /* the screen: tap and swipe (offsetX/Y stay correct under CSS 3D transforms) */
    var down = null;
    img.addEventListener("pointerdown", function (e) { e.stopPropagation(); down = { x: e.offsetX, y: e.offsetY, t: Date.now() }; if (img.setPointerCapture) img.setPointerCapture(e.pointerId); e.preventDefault(); });
    img.addEventListener("pointerup", function (e) {
      if (!down) return; var d = down; down = null;
      var nw = img.naturalWidth || 720, nh = img.naturalHeight || 1600, w = img.offsetWidth, h = img.offsetHeight;
      var a = mapPoint(d.x, d.y, w, h, nw, nh), b = mapPoint(e.offsetX, e.offsetY, w, h, nw, nh), ms = Date.now() - d.t;
      if (Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]) > 24) o.onSwipe(a[0], a[1], b[0], b[1], clamp(ms, 80, 800));
      else if (ms > 550) o.onSwipe(a[0], a[1], a[0], a[1], ms);   /* long press = swipe on the spot */
      else o.onTap(a[0], a[1]);
    });
    img.addEventListener("load", function () { setLand(img.naturalWidth > img.naturalHeight); });

    /* tilt: hover = soft parallax, drag on the frame/background = the model turns and the emulator's accelerometer follows */
    function apply() {
      dev.style.transform = "rotateX(" + rx.toFixed(1) + "deg) rotateY(" + ry.toFixed(1) + "deg)";
      stage.style.setProperty("--gx", (ry * 1.6).toFixed(1)); stage.style.setProperty("--gy", (rx * 1.6).toFixed(1));
      shadow.style.transform = "translateX(" + (ry * 1.4).toFixed(1) + "px) scale(" + (1 - Math.abs(rx) / 160).toFixed(3) + ")";
    }
    function sendAccel(force) {
      var now = Date.now(); if (!force && now - lastSend < 140) return; lastSend = now; o.onAccel(tiltToAccel(rx, ry));
    }
    stage.addEventListener("pointermove", function (e) {
      var r = stage.getBoundingClientRect();
      if (drag) { ry = clamp(drag.ry + (e.clientX - drag.x) * 0.35, -42, 42); rx = clamp(drag.rx - (e.clientY - drag.y) * 0.35, -38, 38); apply(); sendAccel(false); return; }
      if (hold || e.pointerType === "touch") return;
      ry = ((e.clientX - r.left) / r.width - 0.5) * 18; rx = -((e.clientY - r.top) / r.height - 0.5) * 12; apply();
    });
    stage.addEventListener("pointerdown", function (e) { if (e.target.closest(".ph-key, .ph-img")) return; drag = { x: e.clientX, y: e.clientY, rx: rx, ry: ry }; dev.classList.add("dragging"); if (stage.setPointerCapture) stage.setPointerCapture(e.pointerId); });
    function end() { if (!drag) return; drag = null; dev.classList.remove("dragging"); if (!hold) { rx = 0; ry = 0; apply(); } sendAccel(true); }
    stage.addEventListener("pointerup", end); stage.addEventListener("pointercancel", end);
    stage.addEventListener("pointerleave", function () { if (!drag && !hold) { rx = 0; ry = 0; apply(); } });

    function setLand(v) {
      v = !!v; if (v === land) return; land = v;
      dev.classList.toggle("land", land); stage.classList.toggle("land", land);
      dev.classList.remove("turn"); void dev.offsetWidth; dev.classList.add("turn");   /* quarter-turn animation */
    }
    function shake() { dev.classList.remove("shaking"); void dev.offsetWidth; dev.classList.add("shaking"); o.onShake(); }

    var bar = el("div", "ph-bar");
    var holdBtn = btn("ph-b", L("Neigung halten", "Hold tilt"), L("Hält die Neigung nach dem Loslassen (nochmal drücken: zurück zur Ruhe)", "Keeps the tilt after you let go (press again to return to rest)"), function () {
      hold = !hold; holdBtn.classList.toggle("on", hold); holdBtn.setAttribute("aria-pressed", hold ? "true" : "false");
      if (!hold) { rx = 0; ry = 0; apply(); sendAccel(true); }
    });
    holdBtn.setAttribute("aria-pressed", "false");
    [["◁", L("Zurück", "Back"), "KEYCODE_BACK"], ["○", "Home", "KEYCODE_HOME"], ["▢", L("Übersicht", "Overview"), "KEYCODE_APP_SWITCH"]].forEach(function (b) { bar.appendChild(btn("ph-b ph-nav", b[0], b[1], function () { o.onKey(b[2], false); })); });
    bar.appendChild(btn("ph-b", L("↻ Drehen", "↻ Rotate"), L("Hochformat / Querformat", "Portrait / landscape"), function () { o.onRotate(land ? 0 : 1); setLand(!land); }));
    bar.appendChild(btn("ph-b", L("Schütteln", "Shake"), L("Das Handy schütteln (Beschleunigungssensor)", "Shake the phone (accelerometer)"), shake));
    bar.appendChild(holdBtn);
    var wrap = el("div", "ph-wrap"); wrap.appendChild(stage); wrap.appendChild(bar);

    return {
      root: wrap, img: img, off: off, stage: stage, dev: dev, setLand: setLand, shake: shake,
      isLand: function () { return land; },
      setOn: function (on, text) { dev.classList.toggle("on", !!on); off.style.display = on ? "none" : ""; if (!on) off.textContent = text || "Das virtuelle Handy ist aus. Ein/Aus drücken oder „Start phone“."; }
    };
  }

  var api = { make: make, tiltToAccel: tiltToAccel, mapPoint: mapPoint };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) root.mgdPhone3D = api;
})(typeof window !== "undefined" ? window : null);
