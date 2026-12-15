/* Intro-Vertonung: reine WebAudio-Synthese (keine Dateien). Die Cue-Liste kommt aus dem Zeitplan der
   Simulation (intro2.js), damit Ton und Bild exakt zusammenfallen. cues() ist rein und testbar. */
(function (root) {
  'use strict';
  var doc = root.document;

  // Cue = [Zeit s, Art, Staerke]. Arten: tick, creak, boom, crunch, slam, punch, whoosh, land, swell, chord
  function cues(T, sched) {
    var out = [], i, k;
    for (i = 0; i < 14; i++) out.push([T.print + i * 0.062 + (i % 3) * 0.011, 'tick', 0.35 + 0.03 * i]);
    out.push([T.print, 'swell', 0.8]);
    out.push([T.struggle, 'creak', 0.8]); out.push([T.struggle + 0.55, 'creak', 1]);
    out.push([T.free, 'boom', 1]);
    (sched.slams || []).forEach(function (s) { out.push([s, 'slam', 0.7]); });
    (sched.eatT || []).forEach(function (e, n) { out.push([e - 0.18, 'whoosh', 0.5]); out.push([e, 'crunch', 0.85 + 0.03 * n]); });
    out.push([T.punch - 0.35, 'swell', 1]);
    out.push([T.hit, 'punch', 1]);
    out.push([T.pull - 0.1, 'whoosh', 1]);
    (sched.cardTl || []).forEach(function (l, n) { if (isFinite(l) && l < 1e8) out.push([l, 'land', n === 3 ? 1 : 0.7]); });
    out.push([T.retreat, 'chord', 1]);
    k = out.filter(function (c) { return isFinite(c[0]) && c[0] >= 0 && c[0] <= T.done; });
    k.sort(function (a, b) { return a[0] - b[0]; });
    return k;
  }

  function muted() { try { return !!root.localStorage.getItem('mgdesk.mute'); } catch (e) { return false; } }

  function start(T, sched) {
    var AC = root.AudioContext || root.webkitAudioContext;
    if (!AC || muted()) return null;
    var born = root.performance ? root.performance.now() : 0, ctx = new AC(), master = ctx.createGain(), comp = ctx.createDynamicsCompressor(), t0;
    master.gain.value = 0.0; master.connect(comp); comp.connect(ctx.destination);
    var nb = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate), d = nb.getChannelData(0), n;
    for (n = 0; n < d.length; n++) d[n] = Math.random() * 2 - 1;

    function noise(at, dur, f0, f1, q, g, type) {
      var s = ctx.createBufferSource(), f = ctx.createBiquadFilter(), v = ctx.createGain();
      s.buffer = nb; s.loop = true; f.type = type || 'bandpass'; f.Q.value = q;
      f.frequency.setValueAtTime(f0, at); f.frequency.exponentialRampToValueAtTime(Math.max(20, f1), at + dur);
      v.gain.setValueAtTime(0.0001, at); v.gain.exponentialRampToValueAtTime(g, at + Math.min(0.03, dur / 3)); v.gain.exponentialRampToValueAtTime(0.0001, at + dur);
      s.connect(f); f.connect(v); v.connect(master); s.start(at); s.stop(at + dur + 0.05);
    }
    function tone(at, dur, f0, f1, g, type, sweepEnd) {
      var o = ctx.createOscillator(), v = ctx.createGain();
      o.type = type || 'sine'; o.frequency.setValueAtTime(f0, at); o.frequency.exponentialRampToValueAtTime(Math.max(20, f1), at + (sweepEnd || dur));
      v.gain.setValueAtTime(0.0001, at); v.gain.exponentialRampToValueAtTime(g, at + 0.012); v.gain.exponentialRampToValueAtTime(0.0001, at + dur);
      o.connect(v); v.connect(master); o.start(at); o.stop(at + dur + 0.05);
    }
    var voices = {
      tick: function (at, s) { tone(at, 0.05, 1800 + Math.random() * 1400, 700, 0.07 * s, 'square'); noise(at, 0.04, 5000, 3000, 6, 0.04 * s); },
      swell: function (at, s) { tone(at, 2.2, 38, 70, 0.25 * s, 'sawtooth', 2.2); noise(at, 2.2, 200, 1800, 1.2, 0.07 * s); },
      creak: function (at, s) { tone(at, 0.9, 110, 55, 0.12 * s, 'sawtooth'); noise(at, 0.9, 900, 300, 9, 0.09 * s); },
      boom: function (at, s) { tone(at, 1.6, 90, 28, 0.9 * s, 'sine'); tone(at, 0.5, 220, 40, 0.3 * s, 'triangle'); noise(at, 0.9, 1800, 120, 0.8, 0.45 * s, 'lowpass'); },
      slam: function (at, s) { tone(at, 0.35, 130, 35, 0.7 * s, 'sine'); noise(at, 0.15, 3000, 500, 0.7, 0.25 * s); },
      crunch: function (at, s) { var i; for (i = 0; i < 5; i++) noise(at + i * 0.028, 0.09, 2600 - i * 300, 400, 2.5, 0.28 * s); tone(at, 0.5, 70, 32, 0.8 * s, 'sine'); tone(at + 0.02, 0.22, 640, 90, 0.18 * s, 'square'); },
      whoosh: function (at, s) { noise(at, 0.55, 300, 5200, 1.6, 0.25 * s); },
      punch: function (at, s) { tone(at, 1.4, 120, 24, 1.0 * s, 'sine'); noise(at, 1.1, 5000, 90, 0.7, 0.7 * s, 'lowpass'); tone(at, 0.9, 55, 27, 0.5 * s, 'sawtooth'); },
      land: function (at, s) { tone(at, 0.28, 520, 160, 0.25 * s, 'triangle'); tone(at, 0.4, 90, 40, 0.45 * s, 'sine'); noise(at, 0.12, 4000, 1200, 2, 0.1 * s); },
      chord: function (at, s) { [220, 277.2, 329.6, 440, 554.4].forEach(function (f, i) { tone(at + i * 0.045, 2.0, f, f * 1.003, 0.2 * s, 'sine'); tone(at + i * 0.045, 1.6, f * 2, f * 2.004, 0.08 * s, 'triangle'); }); noise(at, 1.2, 1500, 9000, 0.7, 0.06 * s, 'highpass'); }
    };
    function arm() {
      var el = Math.max(0, ((root.performance ? root.performance.now() : 0) - born) / 1000);   // spaeter Start (Autoplay-Sperre): verpasste Cues entfallen, Rest bleibt synchron
      t0 = ctx.currentTime + 0.06 - el;
      master.gain.setValueAtTime(0.0001, ctx.currentTime); master.gain.linearRampToValueAtTime(0.62, ctx.currentTime + 0.25);
      cues(T, sched).forEach(function (c) { var f = voices[c[1]]; if (f && c[0] >= el) f(t0 + c[0], c[2]); });
    }
    var armed = false;
    function go() { if (armed) return; armed = true; arm(); }
    function unlock() { if (ctx.state === 'suspended') ctx.resume().then(function () { if (ctx.state === 'running') go(); }).catch(function () {}); else go(); }
    var gest = ['pointerdown', 'keydown'];
    function onG() { unlock(); }
    gest.forEach(function (e) { root.addEventListener(e, onG, { once: true, capture: true }); });
    if (ctx.state === 'running') go(); else unlock();
    return {
      ctx: ctx, armed: function () { return armed; },
      stop: function (fade) {
        try { var now = ctx.currentTime; master.gain.cancelScheduledValues(now); master.gain.setValueAtTime(master.gain.value, now); master.gain.linearRampToValueAtTime(0.0001, now + (fade || 0.25)); setTimeout(function () { try { ctx.close(); } catch (e) {} }, (fade || 0.25) * 1000 + 100); } catch (e) {}
        gest.forEach(function (e) { root.removeEventListener(e, onG, true); });
      }
    };
  }
  root.MGIntroSound = { cues: cues, start: start, muted: muted };
  if (typeof module !== 'undefined') module.exports = root.MGIntroSound;
})(typeof window !== 'undefined' ? window : globalThis);
