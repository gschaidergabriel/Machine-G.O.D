/* Machine God fx: metal press ripple + soft click, hero parallax, card spotlight. Honors prefers-reduced-motion; sound can be switched off (localStorage mg.sound=0). */
(function () {
  "use strict";
  var calm = matchMedia("(prefers-reduced-motion: reduce)");
  var BTN = ".mtl,.term-btn,#bar button,#qs .chip,#side button,.stream-head button,#mp .m,.btn-metal,.mb,#vb,#go,.knob";
  var ac = null;
  function soundOn() { try { return localStorage.getItem("mg.sound") !== "0"; } catch (e) { return true; } }
  function tick(freq, gain) {
    if (!soundOn()) return;
    try {
      ac = ac || new (window.AudioContext || window.webkitAudioContext)();
      if (ac.state === "suspended") ac.resume();
      var t = ac.currentTime, o = ac.createOscillator(), g = ac.createGain();
      o.type = "triangle";
      o.frequency.setValueAtTime(freq, t);
      o.frequency.exponentialRampToValueAtTime(freq * 0.55, t + 0.05);
      g.gain.setValueAtTime(0.0001, t);
      g.gain.exponentialRampToValueAtTime(gain, t + 0.004);
      g.gain.exponentialRampToValueAtTime(0.0001, t + 0.07);
      o.connect(g); g.connect(ac.destination); o.start(t); o.stop(t + 0.08);
    } catch (e) { /* no audio device: stay silent */ }
  }
  document.addEventListener("pointerdown", function (e) {
    var b = e.target.closest && e.target.closest(BTN);
    if (!b || b.disabled) return;
    var r = b.getBoundingClientRect();
    b.style.setProperty("--mx", (e.clientX - r.left) + "px");
    b.style.setProperty("--my", (e.clientY - r.top) + "px");
    if (!calm.matches) { b.classList.remove("fire"); void b.offsetWidth; b.classList.add("fire"); setTimeout(function () { b.classList.remove("fire"); }, 560); }
    tick(1500, 0.022);
  }, true);
  document.addEventListener("pointermove", function (e) {
    var b = e.target.closest && e.target.closest(BTN);
    if (!b || b.disabled || calm.matches) return;
    var r = b.getBoundingClientRect();
    b.style.setProperty("--hx", (e.clientX - r.left) + "px");
    b.style.setProperty("--hy", (e.clientY - r.top) + "px");
  }, true);
  document.addEventListener("pointerup", function (e) {
    var b = e.target.closest && e.target.closest(BTN);
    if (b && !b.disabled) tick(980, 0.014);
  }, true);
  var bg = document.getElementById("hdbg"), hd = document.getElementById("hd");
  if (bg && hd) hd.addEventListener("pointermove", function (e) {
    if (calm.matches) return;
    var r = hd.getBoundingClientRect();
    var x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;
    bg.style.setProperty("--px", (x * -14).toFixed(1) + "px");
    bg.style.setProperty("--py", (y * -6).toFixed(1) + "px");
  });
  document.addEventListener("pointermove", function (e) {
    var c = e.target.closest && e.target.closest(".term-sec,.stream-line.bub");
    if (!c || calm.matches) return;
    var r = c.getBoundingClientRect();
    c.style.setProperty("--sx", (e.clientX - r.left) + "px");
    c.style.setProperty("--sy", (e.clientY - r.top) + "px");
  });
  window.MGFX = { tick: tick, soundOn: soundOn, setSound: function (v) { try { localStorage.setItem("mg.sound", v ? "1" : "0"); } catch (e) { /* private mode */ } } };
})();
