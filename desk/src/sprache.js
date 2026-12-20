/* Live speech mode for the Desk: a "Stimme" tab in the right drawer (no extra page, no popup).
 * Top: the visualization (orb + ring of bars + waveform, driven by the real playback of the reply, coloured by state).
 * Below: state line, microphone and language switch, transcript, action confirm buttons, text input.
 * The header button next to the status pill opens the tab and turns the speech mode on (server microphone); pressing it again turns it off.
 * Talks to the host live-voice server (:8886: /state /text /events /servermic /voice /confirm; localhost-only CORS). Voice, persona and state live there.
 * Pure helpers (stateOf, bars, url) are node-testable; mount() builds the DOM. */
(function (root) {
  'use strict';
  var PORT = 8886;
  var COLORS = { off: '#ff4d5e', idle: '#9a8cff', listening: '#5cf0a0', thinking: '#ffc94d', speaking: '#ff7ac0' };
  var LANGS = ['de', 'en', 'auto'];
  function url(loc) { return 'http://' + ((loc && loc.hostname) || '127.0.0.1') + ':' + PORT; }
  // state of the panel from facts
  function stateOf(f) {
    if (!f.online) return 'off';
    if (f.playing) return 'speaking';
    if (f.busy) return 'thinking';
    return f.mic ? 'listening' : 'idle';
  }
  // n bar heights 0..1 for time t (s): real spectrum while speaking, calm breathing otherwise
  function bars(n, t, state, freq) {
    var out = [], i, v;
    for (i = 0; i < n; i++) {
      if (state === 'speaking' && freq && freq.length) v = (freq[Math.floor(i * freq.length * 0.6 / n)] || 0) / 255;
      else if (state === 'thinking') v = 0.18 + 0.16 * Math.sin(t * 5 + i * 0.7);
      else if (state === 'listening') v = 0.12 + 0.1 * Math.sin(t * 2.2 + i * 0.35) + 0.05 * Math.sin(t * 7 + i);
      else if (state === 'off') v = 0.04;
      else v = 0.07 + 0.04 * Math.sin(t * 1.1 + i * 0.5);
      out.push(Math.max(0, Math.min(1, v)));
    }
    return out;
  }

  function mount(o) {
    var win = o.win || root, doc = win.document, pane = o.pane, base = url(win.location);
    var S = { online: false, mic: false, busy: false, playing: false, lang: 'de' }, ctx = null, an = null, freq = null, wave = null, src = null, poll = null, raf = 0, active = false;
    function el(tag, cls, txt) { var e = doc.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }
    pane.textContent = '';
    var wrap = el('div', 'vp'), cv = el('canvas', 'vz'), st = el('div', 'vst'), row = el('div', 'vrow'), mic = el('button', 'vbtn fx'), lg = el('button', 'vbtn fx'), log = el('div', 'vlog'), act = el('div', 'vact'), form = el('form', 'vin'), inp = el('input'), go = el('button', 'vbtn fx', '➤');
    cv.height = 200; cv.width = 400; cv.setAttribute('aria-hidden', 'true');
    inp.type = 'text'; inp.autocomplete = 'off'; inp.placeholder = o.msg('ph'); go.type = 'submit';
    mic.type = lg.type = 'button'; row.appendChild(mic); row.appendChild(lg);
    form.appendChild(inp); form.appendChild(go);
    [cv, st, row, act, log, form].forEach(function (e) { wrap.appendChild(e); });
    pane.appendChild(wrap);

    var OWN = { 'Content-Type': 'application/json', 'X-Actor': 'owner_gui' };
    function J(path, opt) { return win.fetch(base + path, opt).then(function (r) { return r.json(); }); }
    function say(cls, who, text) {
      var d = el('div', 'vl ' + cls); d.appendChild(el('b', null, who + ' ')); d.appendChild(doc.createTextNode(text));
      log.appendChild(d); while (log.children.length > 60) log.removeChild(log.firstChild); log.scrollTop = log.scrollHeight;
    }
    function render() {
      var s = stateOf(S); st.textContent = o.msg('s_' + s); st.setAttribute('data-s', s);
      mic.textContent = S.mic ? o.msg('mic_on') : o.msg('mic_off'); mic.classList.toggle('on', S.mic);
      lg.textContent = o.msg('lang') + ': ' + S.lang.toUpperCase();
      if (o.onState) o.onState(active, s);
    }
    function ac() {
      if (!ctx) { var A = win.AudioContext || win.webkitAudioContext; ctx = new A(); an = ctx.createAnalyser(); an.fftSize = 256; an.connect(ctx.destination); freq = new Uint8Array(an.frequencyBinCount); wave = new Uint8Array(an.fftSize); }
      if (ctx.state === 'suspended') ctx.resume();
      return ctx;
    }
    function play(b64) {
      if (!b64) return;
      var bin = win.atob(b64), u = new Uint8Array(bin.length), i; for (i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
      var c = ac();
      c.decodeAudioData(u.buffer, function (buf) {
        if (src) { try { src.onended = null; src.stop(); } catch (e) { /* already ended */ } }
        src = c.createBufferSource(); src.buffer = buf; src.connect(an); S.playing = true; render();
        src.onended = function () { S.playing = false; render(); };
        src.start();
      }, function () { S.playing = false; render(); });
    }
    function handle(d) {
      if (d.heard) say('you', o.msg('you'), d.heard);
      if (d.reply) say('mg', 'MG', d.reply);
      if (d.action) askAction(d.action);
      if (d.audio_b64) play(d.audio_b64);
    }
    function askAction(a) {
      act.textContent = ''; var t = el('span', null, a.text), y = el('button', 'vbtn fx on', o.msg('run')), n = el('button', 'vbtn fx', o.msg('cancel'));
      y.type = n.type = 'button';
      function done(ok) {
        act.textContent = '';
        J('/confirm', { method: 'POST', headers: OWN, body: JSON.stringify({ id: a.id, approve: ok }) }).then(function (r) {
          if (r && r.reply) say('mg', 'MG', r.reply); if (r && r.audio_b64) play(r.audio_b64);
        }, function () { /* offline: the state line says so */ });
      }
      y.onclick = function () { done(true); }; n.onclick = function () { done(false); };
      act.appendChild(t); act.appendChild(y); act.appendChild(n);
    }
    function sendText(text) {
      text = (text || '').trim(); if (!text) return;
      ac(); S.busy = true; render();
      J('/text', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: text }) }).then(function (d) {
        S.busy = false; if (d.error) { say('sys', '!', d.error); render(); return; }
        handle(d); render();
      }, function () { S.busy = false; S.online = false; say('sys', '!', o.msg('down')); render(); });
    }
    function events() {
      J('/events').then(function (d) {
        S.online = true; var m0 = S.mic; S.mic = !!d.servermic;
        (d.events || []).forEach(handle);
        if (m0 !== S.mic || (d.events || []).length) render();
      }, function () { if (S.online) { S.online = false; render(); } });
    }
    function setMic(on) {
      if (on) ac();
      return J('/servermic', { method: 'POST', headers: OWN, body: JSON.stringify({ on: on }) }).then(function (d) {
        S.online = true; S.mic = on && !d.error; if (d.error) say('sys', '!', d.error); render();
      }, function () { S.online = false; S.mic = false; say('sys', '!', o.msg('down')); render(); });
    }
    function loadLang() { J('/voice').then(function (d) { if (d && d.lang) { S.lang = d.lang; render(); } }, function () { /* offline */ }); }
    function draw(ts) {
      raf = win.requestAnimationFrame(draw);
      if (!pane.classList.contains('on')) return;
      var t = ts / 1000, s = stateOf(S), col = COLORS[s], g = cv.getContext('2d'), W = cv.width, H = cv.height, cx = W / 2, cy = H / 2 - 8, n = 72, i;
      if (an && s === 'speaking') { an.getByteFrequencyData(freq); an.getByteTimeDomainData(wave); }
      var b = bars(n, t, s, freq), lvl = 0; for (i = 0; i < n; i++) lvl += b[i]; lvl /= n;
      g.clearRect(0, 0, W, H);
      var r0 = 34 + lvl * 26, gr = g.createRadialGradient(cx, cy, 4, cx, cy, r0 * 1.9);
      gr.addColorStop(0, col + 'ee'); gr.addColorStop(0.45, col + '55'); gr.addColorStop(1, col + '00');
      g.fillStyle = gr; g.beginPath(); g.arc(cx, cy, r0 * 1.9, 0, 6.2832); g.fill();
      g.strokeStyle = col; g.lineCap = 'round'; g.lineWidth = 3;
      for (i = 0; i < n; i++) {
        var a = i / n * 6.2832 + t * 0.15, r1 = r0 + 10, r2 = r1 + 4 + b[i] * 52;
        g.globalAlpha = 0.45 + b[i] * 0.55; g.beginPath(); g.moveTo(cx + Math.cos(a) * r1, cy + Math.sin(a) * r1); g.lineTo(cx + Math.cos(a) * r2, cy + Math.sin(a) * r2); g.stroke();
      }
      g.globalAlpha = 0.9; g.lineWidth = 2; g.beginPath();
      for (i = 0; i < 100; i++) {
        var x = 20 + i * (W - 40) / 99, y = H - 16 + (s === 'speaking' && wave ? ((wave[Math.floor(i * wave.length / 100)] || 128) - 128) / 128 * 14 : Math.sin(t * 2 + i * 0.2) * (s === 'off' ? 0 : 1.5));
        if (i) g.lineTo(x, y); else g.moveTo(x, y);
      }
      g.stroke(); g.globalAlpha = 1;
    }
    function start() {
      if (active) return; active = true; ac(); events(); loadLang(); poll = win.setInterval(events, 700); if (!raf) raf = win.requestAnimationFrame(draw);
      setMic(true); render();
    }
    function stop() {
      if (!active) return; active = false; win.clearInterval(poll); poll = null;
      if (src) { try { src.onended = null; src.stop(); } catch (e) { /* ok */ } src = null; S.playing = false; }
      setMic(false); render();
    }
    mic.onclick = function () { if (!active) { start(); return; } setMic(!S.mic); };
    lg.onclick = function () {
      var next = LANGS[(LANGS.indexOf(S.lang) + 1) % LANGS.length];
      J('/voice', { method: 'POST', headers: OWN, body: JSON.stringify({ lang: next }) }).then(function (d) { if (d && d.lang) { S.lang = d.lang; render(); } }, function () { /* offline */ });
    };
    form.onsubmit = function (e) { e.preventDefault(); var v = inp.value; inp.value = ''; sendText(v); };
    render();
    return { start: start, stop: stop, isActive: function () { return active; }, state: function () { return stateOf(S); } };
  }

  var api = { url: url, stateOf: stateOf, bars: bars, mount: mount, PORT: PORT, COLORS: COLORS, LANGS: LANGS };
  if (typeof module !== 'undefined') module.exports = api;
  root.MGSprache = api;
})(typeof window !== 'undefined' ? window : this);
