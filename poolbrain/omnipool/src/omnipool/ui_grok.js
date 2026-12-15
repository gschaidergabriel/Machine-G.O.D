/* API-OMNI-BRAIN Grok2API tab: install / start / stop the local grok2api gateway, add accounts (device login or pasted SSO tokens), see account and model counts.
   Standalone IIFE, appends to window.EXTRA (must load after ui_radar.js), uses only h()/api()/render() from ui.js. No innerHTML, no secret ever shown or stored:
   pasted tokens are cleared from the textarea the moment they are sent, the device code is shown only while the login is pending. */
(function () {
  const G = { st: null, ts: 0, busy: "", err: "", msg: "", dev: null, poll: null, path: "", auto: false, paste: false, art: "web" };
  const rr = () => { if (typeof render === "function") render(); };
  const root = () => document.querySelector(".gk-root");

  function stopPoll() { if (G.poll) { clearTimeout(G.poll); G.poll = null; } }

  async function call(label, path, body) {
    if (G.busy) return null;
    G.busy = label; G.err = ""; G.msg = ""; rr();
    const r = await api(path, body === undefined ? undefined : body);
    G.busy = "";
    if (r && r.error) G.err = String(r.error);
    await load(true);
    return r;
  }

  async function load(force) {
    if (G.loading || (!force && Date.now() - G.ts < 5000)) return;       // ts is set on failure too: a dead backend must not cause a render loop
    G.loading = true;
    const r = await api("grok/status");
    G.loading = false; G.ts = Date.now();
    if (r && !r.error) { G.st = r; G.auto = !!r.autostart; }
    rr();
  }

  function poll(session, every) {
    stopPoll();
    const t0 = Date.now();
    const tick = async () => {
      if (!root() || !G.dev || G.dev.sessionId !== session) return stopPoll();      // the tab was left or a newer login replaced this one
      if (Date.now() - t0 > 10 * 60 * 1000) { G.dev = null; G.err = "Device login expired."; return rr(); }
      const r = await api("grok/geraet/poll", { sessionId: session });
      if (r && r.status === "pending") { G.poll = setTimeout(tick, every * 1000); return; }
      G.dev = null;
      if (r && (r.status === "succeeded" || r.status === "syncFailed")) G.msg = "Account added" + (r.modelle ? " · " + r.modelle + " models available" : "") + (r.status === "syncFailed" ? " (quota sync failed, retry later)" : "") + ".";
      else G.err = r && r.status === "expired" ? "Device login expired or was denied." : "Device login failed.";
      await load(true);
    };
    G.poll = setTimeout(tick, every * 1000);
  }

  async function geraet() {
    const r = await call("device", "grok/geraet/start", {});
    if (r && r.sessionId) { G.dev = r; G.err = ""; rr(); poll(r.sessionId, Math.max(3, r.intervalSeconds || 5)); }
  }

  async function sende() {
    const ta = document.querySelector("#gkTokens");
    const text = ta ? ta.value : "";
    if (!text.trim()) { G.err = "Paste at least one token or account file content."; return rr(); }
    if (ta) ta.value = "";                                   // cleared before the request: the tokens must not stay in the DOM
    const r = await call("import", "grok/import", { text, art: G.art });
    if (r && !r.error) { G.msg = "Imported: " + (r.created || 0) + " new, " + (r.updated || 0) + " updated, " + (r.skipped || 0) + " skipped, " + (r.failed || 0) + " failed."; G.paste = false; rr(); }
  }

  const btn = (txt, fn, cls, on) => h("button", { class: "b" + (cls ? " " + cls : ""), disabled: !!G.busy || on === false, on: { click: fn } }, G.busy && cls === "s" ? G.busy + "…" : txt);
  const chip = (txt, kind) => h("span", { class: "pill", style: "margin-right:6px" + (kind === "bad" ? ";color:var(--er)" : kind === "ok" ? ";color:var(--ok)" : "") }, txt);

  function grok() {
    load(false);
    const s = G.st;
    const card = h("div", { class: "card gk-root" }, h("h3", {}, "Grok2API gateway"),
      h("div", { class: "di" }, "Uses your own Grok accounts through a local gateway on 127.0.0.1. Check Grok's terms of use for your account type before adding it."));
    if (!s) { card.append(h("div", {}, "Loading…")); return card; }
    if (G.err) card.append(h("div", { class: "s-invalid", role: "alert" }, G.err));
    if (G.msg) card.append(h("div", { class: "s-ok", role: "status" }, G.msg));
    card.append(h("div", { style: "margin:8px 0" }, chip(s.installiert ? "installed" + (s.sha ? " " + s.sha : "") : "not installed", s.installiert ? "ok" : "bad"),
      chip(s.laeuft ? (s.gesund ? "running" : "unhealthy") : "stopped", s.gesund ? "ok" : s.laeuft ? "bad" : ""),
      chip(s.provider ? "provider registered" : "provider not registered", s.provider ? "ok" : ""), chip("port " + s.port)));
    if (!s.installiert) {
      card.append(h("div", { class: "di" }, "Build grok2api from its source (Go) and give the path of the binary. OMNI copies it; it never downloads or builds anything."),
        h("input", { type: "text", placeholder: "/path/to/grok2api", value: G.path, style: "min-width:340px", on: { input: e => { G.path = e.target.value; } } }),
        btn("Install", async () => { await call("install", "grok/install", { pfad: G.path.trim() }); }, "s", !!G.path.trim()));
      return card;
    }
    if (!s.laeuft || !s.gesund) {
      card.append(h("label", { style: "display:block;margin:8px 0" }, h("input", { type: "checkbox", checked: G.auto, on: { change: e => { G.auto = e.target.checked; } } }), " Start automatically with OMNI"),
        btn("Start", async () => { await call("starting", "grok/start", { autostart: G.auto }); }, "s"));
      if (s.laeuft && !s.gesund) card.append(btn("Stop", async () => { await call("stopping", "grok/stop", {}); }));
      return card;
    }
    const k = s.konten || { gesamt: 0, frei: 0, anbieter: {} };
    card.append(h("div", { style: "margin:8px 0" }, h("b", {}, k.frei + " of " + k.gesamt + " accounts available"), " · " + (s.modelle || 0) + " models",
      h("div", { class: "di" }, Object.entries(k.anbieter || {}).map(([n, v]) => n.replace("grok_", "") + ": " + v.frei + "/" + v.gesamt).join(" · ") || "no accounts yet")));
    if (k.achtung) card.append(h("div", { class: "s-invalid" }, k.achtung + " account(s) need attention (re-login or quota)."));
    if (G.dev) {
      card.append(h("div", { class: "card", style: "margin:8px 0" }, h("div", {}, "Open this link in your browser, sign in to Grok and confirm the code:"),
        h("a", { href: G.dev.verificationUriComplete, target: "_blank", rel: "noopener noreferrer" }, G.dev.verificationUri),
        h("div", { style: "font:600 20px monospace;margin:6px 0" }, G.dev.userCode), h("div", { class: "di" }, "Waiting for approval…"),
        btn("Cancel", () => { stopPoll(); G.dev = null; rr(); })));
    }
    const row = h("div", { style: "display:flex;gap:8px;flex-wrap:wrap;margin-top:8px" }, btn("Add account (device login)", geraet, "s", !G.dev),
      btn(G.paste ? "Hide token box" : "Paste SSO tokens", () => { G.paste = !G.paste; rr(); }),
      btn("Refresh models", async () => { await call("refresh", "grok/provision", {}); }), btn("Stop", async () => { await call("stopping", "grok/stop", {}); }));
    card.append(row);
    if (G.paste) {
      card.append(h("div", { style: "margin-top:8px" },
        h("select", { on: { change: e => { G.art = e.target.value; } } }, [["web", "Grok Web (SSO)"], ["console", "Grok Console (SSO)"], ["build", "Grok Build (refresh tokens / JSON)"]].map(([v, t]) => h("option", { value: v, selected: G.art === v }, t))),
        h("textarea", { id: "gkTokens", rows: 5, autocomplete: "off", spellcheck: false, placeholder: "One token per line. Cleared as soon as you send it; never stored by OMNI.", style: "width:100%;margin:6px 0" }),
        btn("Import", sende, "s")));
    }
    return card;
  }

  window.EXTRA = (window.EXTRA || []).concat([{ name: "Grok2API", fn: grok }]);
})();
