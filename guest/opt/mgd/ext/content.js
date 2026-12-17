// Machine God extension, chat dock. A closed shadow root at the bottom right of every page: a small "MG" button (right edge, vertically centered, draggable, so it never sits on a page's send button) that opens a chat with Machine God.
// The dock is NOT part of document.body's text or tree (closed shadow root, aria-hidden host), so his own page reads (read_page / get_page_text) never see it.
// All network goes through background.js. Enter sends, Shift+Enter is a new line, Esc closes.
(() => {
  if (window.top !== window || document.getElementById("mgd-dock-host")) return;
  const host = document.createElement("div");
  host.id = "mgd-dock-host";
  host.setAttribute("aria-hidden", "true");
  host.style.cssText = "all:initial;position:fixed;right:14px;top:50%;z-index:2147483647;";
  const root = host.attachShadow({mode: "closed"});
  root.innerHTML = `<style>
    :host{all:initial}*{box-sizing:border-box;font:13px "DejaVu Sans Mono","Liberation Mono",Consolas,monospace}
    #b{width:40px;height:40px;border:1px solid #a72b32;border-radius:3px;background:#101012;color:#ef5359;cursor:pointer;letter-spacing:1px;font-weight:700}
    #b:hover{border-color:#ef5359;background:#271416}
    #w{display:none;width:360px;height:460px;flex-direction:column;background:#0b0b0d;border:1px solid #a72b32;color:#ececf0}
    #w.on{display:flex}#b.on{display:none}
    #h{display:flex;align-items:center;gap:8px;height:34px;padding:0 10px;border-bottom:1px solid #28282e;flex:none}
    #h b{color:#ef5359;letter-spacing:1.5px;font-size:12px}#h i{font-style:normal;color:#7f7f8c;font-size:11px;margin-left:auto}
    #h button{background:none;border:0;color:#a5a5b0;cursor:pointer}#h button:hover{color:#ef5359}
    #m{flex:1;overflow:auto;padding:10px;display:flex;flex-direction:column;gap:8px;min-height:0}
    .u,.a,.t,.e{white-space:pre-wrap;word-break:break-word;line-height:1.45}
    .u{align-self:flex-end;max-width:85%;border:1px solid #a72b32;background:#271416;padding:6px 8px;border-radius:3px}
    .a{align-self:flex-start;max-width:92%;border:1px solid #28282e;background:#101012;padding:6px 8px;border-radius:3px}
    .t{color:#7f7f8c;font-size:11px}.t::before{content:"> ";color:#ef5359}.e{color:#ef5359}
    #f{display:flex;gap:6px;padding:8px;border-top:1px solid #28282e;flex:none}
    #i{flex:1;resize:none;height:44px;background:#101012;color:#ececf0;border:1px solid #28282e;border-radius:3px;padding:6px 8px}#i:focus{outline:none;border-color:#ef5359}
    #s{width:62px;background:#271416;color:#ececf0;border:1px solid #a72b32;border-radius:3px;cursor:pointer}#s:hover{border-color:#ef5359}#s.stop{background:none;color:#ef5359}
  </style><button id="b" type="button" title="Chat with Machine God">MG</button>
  <div id="w"><div id="h"><b>MACHINE GOD</b><i id="st"></i><button id="x" type="button" title="close">&#10005;</button></div><div id="m"></div>
  <div id="f"><textarea id="i" placeholder="Write to Machine God ..." spellcheck="false"></textarea><button id="s" type="button">Send</button></div></div>`;
  const $ = (id) => root.getElementById(id);
  const box = $("m"), inp = $("i"), btn = $("s"), st = $("st");
  let job = null, after = 0, timer = null, shown = false, loaded = false;
  let turnTimer = null;

  const ask = (msg) => new Promise((ok) => { try { chrome.runtime.sendMessage(msg, (r) => ok(r || {error: "extension restarted, reload the page"})); } catch (e) { ok({error: "extension restarted, reload the page"}); } });
  const add = (cls, text) => { const d = document.createElement("div"); d.className = cls; d.textContent = text; box.appendChild(d); box.scrollTop = box.scrollHeight; return d; };
  const busy = (on) => { btn.textContent = on ? "Stop" : "Send"; btn.className = on ? "stop" : ""; st.textContent = on ? "working ..." : ""; if (on) startTurnPoll(); else stopTurnPoll(); };

  function fmt(s) {
    if (s == null) return "";
    s = Math.max(0, Math.round(s));
    if (s < 60) return s + "s";
    return Math.floor(s / 60) + "m " + (s % 60) + "s";
  }

  function startTurnPoll() {
    stopTurnPoll();
    async function poll() {
      try {
        const r = await ask({t: "turn"});
        if (!r.active) { st.textContent = "working ..."; return; }
        const rem = r.remaining_s;
        const n = r.basis?.n ?? 0;
        const f = r.basis?.typical_factor ?? 0;
        const revs = r.revisions ?? 0;
        const reason = r.last_reason ?? "";
        let txt = "~" + fmt(rem) + " left  ·  estimate";
        if (n) txt += " from " + n + " turns";
        if (f) txt += " · typical error x" + f.toFixed(1);
        if (revs > 1) txt += "  ·  revised " + revs + "x, last: " + reason;
        st.textContent = txt;
        st.title = "Countdown = Machine God's own learned guess of how long this reply takes. It updates live as it works (tool calls, overrun) and gets more accurate over time. It is an estimate, not a deadline.";
        if (r.overrun) {
          st.textContent += "  ·  taking longer than its estimate - new guess ~" + fmt(rem);
          st.style.color = "#e8a838";
        } else {
          st.style.color = "";
        }
      } catch (e) {
        // ignore
      }
      turnTimer = setTimeout(poll, 2000);
    }
    poll();
  }

  function stopTurnPoll() {
    if (turnTimer) { clearTimeout(turnTimer); turnTimer = null; }
    st.style.color = "";
    if (st.textContent.startsWith("~") || st.textContent.includes("estimate")) {
      st.textContent = "working ...";
      st.title = "";
    }
  }

  const [ov, or_] = mk("mgd-work-host", "position:fixed;inset:0;z-index:2147483645;pointer-events:none;display:none;");
  or_.innerHTML = `<style>:host{all:initial}*{box-sizing:border-box;${FONT}}
    #g{position:fixed;inset:0;pointer-events:none;border:3px solid #3b82f6;box-shadow:inset 0 0 22px 6px rgba(59,130,246,.65),inset 0 0 70px 10px rgba(59,130,246,.25);animation:p 1.8s ease-in-out infinite}
    #g.s{border-color:#f59e0b;box-shadow:inset 0 0 22px 6px rgba(245,158,11,.55);animation:none}
    @keyframes p{0%,100%{opacity:.55}50%{opacity:1}}
    #b{position:fixed;top:0;left:50%;transform:translateX(-50%);pointer-events:auto;display:flex;align-items:center;gap:12px;padding:4px 6px 4px 14px;background:#0b1f55;color:#dbeafe;border:1px solid #3b82f6;border-top:0;border-radius:0 0 8px 8px;box-shadow:0 2px 12px rgba(0,0,0,.4)}
    #b button{background:#1d4ed8;color:#fff;border:0;border-radius:4px;padding:3px 12px;cursor:pointer}#b button:hover{background:#2563eb}
  </style><div id="g"></div><div id="b"><span id="t">Machine God arbeitet …</span><button id="x" type="button">Stopp</button></div>`;
  const g = or_.getElementById("g"), t = or_.getElementById("t"), x = or_.getElementById("x");
  let stopped = false;
  x.onclick = () => { try { chrome.runtime.sendMessage({t: stopped ? "resume" : "stop"}); } catch (e) {} };

  async function send() {
    if (job) { await ask({t: "cancel", job}); return; }
    const text = inp.value.trim();
    if (!text) return;
    inp.value = "";
    add("u", text);
    const r = await ask({t: "send", text});
    if (r.error) { add("e", r.error); return; }
    job = r.job; after = 0; shown = false; busy(true);
    if (r.queued) st.textContent = "queued ...";
    loop();
  }

  async function open() {
    $("b").classList.add("on"); $("w").classList.add("on"); inp.focus();
    if (loaded) return;
    loaded = true;
    const h = await ask({t: "history"});
    if (h.error) { add("e", h.error); loaded = false; return; }
    for (const j of h.jobs || []) { add("u", j.text); if (j.answer) add("a", j.answer); }
    const last = (h.jobs || []).slice(-1)[0];
    if (last && (last.state === "running" || last.state === "queued")) { job = last.id; after = 0; shown = false; busy(true); loop(); }
  }
  const close = () => { $("b").classList.remove("on"); $("w").classList.remove("on"); };

  $("b").onclick = () => { if (!moved) open(); };
  // drag the button anywhere (it must never cover a page's send button); the spot is remembered per site
  let moved = false;
  const KEY = "mgd-dock-pos";
  const place = (x, y) => { host.style.left = Math.max(0, Math.min(innerWidth - 40, x)) + "px"; host.style.top = Math.max(0, Math.min(innerHeight - 40, y)) + "px"; host.style.right = "auto"; };
  try { const p = JSON.parse(localStorage.getItem(KEY) || "null"); if (p) place(p.x, p.y); } catch (e) {}
  $("b").addEventListener("pointerdown", (e) => {
    const r = host.getBoundingClientRect(), dx = e.clientX - r.left, dy = e.clientY - r.top, x0 = e.clientX, y0 = e.clientY;
    moved = false;
    const mv = (ev) => { if (Math.abs(ev.clientX - x0) + Math.abs(ev.clientY - y0) > 4) moved = true; if (moved) place(ev.clientX - dx, ev.clientY - dy); };
    const up = () => { removeEventListener("pointermove", mv, true); removeEventListener("pointerup", up, true); if (moved) { try { const r2 = host.getBoundingClientRect(); localStorage.setItem(KEY, JSON.stringify({x: r2.left, y: r2.top})); } catch (e) {} setTimeout(() => { moved = false; }, 0); } };
    addEventListener("pointermove", mv, true); addEventListener("pointerup", up, true);
  });
  $("x").onclick = close;
  btn.onclick = send;
  // keys typed in the dock stay in the dock: the page's own shortcuts must not fire
  for (const ev of ["keydown", "keyup", "keypress"]) root.addEventListener(ev, (e) => { e.stopPropagation(); });   // bubble phase: the textarea's own handler runs first
  inp.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } else if (e.key === "Escape") close(); });
  chrome.runtime.onMessage.addListener((m) => { if (m && m.t === "toggle") ($("w").classList.contains("on") ? close() : open()); });
  (document.body || document.documentElement).appendChild(host);
})();
