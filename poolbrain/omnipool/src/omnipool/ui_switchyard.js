/* API-OMNI-BRAIN Switchyard tab: stage routing for agent sessions (model omnipool-switchyard). Shows the two tiers, the settings and the last decisions.
   Standalone IIFE, appends to window.EXTRA, uses only h()/api()/render() from ui.js. No innerHTML. */
(function () {
  const S = { st: null, ts: 0, loading: false, err: "", msg: "", form: null, busy: false };
  const rr = () => { if (typeof render === "function") render(); };

  async function load(force) {
    if (S.loading || (!force && Date.now() - S.ts < 5000)) return;      // ts is set on failure too: a dead backend must not cause a render loop
    S.loading = true;
    const r = await api("switchyard/status");
    S.loading = false; S.ts = Date.now();
    if (r && !r.error) { S.st = r; if (!S.form) S.form = { ...r.config }; }
    rr();
  }

  async function save() {
    if (S.busy) return;
    S.busy = true; S.err = ""; S.msg = ""; rr();
    const r = await api("switchyard/config", S.form);
    S.busy = false;
    if (r && r.error) S.err = String(r.error);
    else if (r) { S.form = { ...r }; S.msg = "Saved."; }
    await load(true);
  }

  const num = (key, label, step, tip) => h("label", { style: "display:block;margin:6px 0", title: tip },
    h("span", { style: "display:inline-block;min-width:190px" }, label),
    h("input", { type: "number", step: String(step), value: String(S.form[key]), style: "width:90px", on: { input: e => { S.form[key] = e.target.value === "" ? S.form[key] : Number(e.target.value); } } }));

  function list(title, items, tip) {
    return h("div", { style: "flex:1;min-width:260px" }, h("b", {}, title), h("div", { class: "di" }, tip),
      h("ol", { style: "margin:6px 0 0 18px;padding:0" }, (items.length ? items : ["no model with a key and evidence yet"]).map(x => h("li", {}, x))));
  }

  function switchyard() {
    load(false);
    const s = S.st;
    const card = h("div", { class: "card" }, h("h3", {}, "Switchyard routing"),
      h("div", { class: "di" }, "Use model omnipool-switchyard in any agent. Each request goes to a fast model while the work is routine and to the strongest model while it recovers from errors or explores. " +
        "Idea and signal vocabulary from NVIDIA NeMo Switchyard (Apache-2.0); the code here is a separate stdlib implementation."));
    if (!s || !S.form) { card.append(h("div", {}, "Loading…")); return card; }
    if (S.err) card.append(h("div", { class: "s-invalid", role: "alert" }, S.err));
    if (S.msg) card.append(h("div", { class: "s-ok", role: "status" }, S.msg));
    const c = s.counts || {};
    card.append(h("div", { style: "margin:8px 0" }, h("span", { class: "pill", style: "margin-right:6px" }, (s.config.an ? "routing on" : "routing off (tier by picker only)")),
      h("span", { class: "pill", style: "margin-right:6px" }, "efficient " + (c.efficient || 0)), h("span", { class: "pill", style: "margin-right:6px" }, "capable " + (c.capable || 0)),
      h("span", { class: "pill" }, s.sessions + " sessions")));
    card.append(h("div", { style: "display:flex;gap:16px;flex-wrap:wrap;margin:10px 0" },
      list("Efficient tier", s.tiers.efficient, "fastest models whose score is within the spread of the best"),
      list("Capable tier", s.tiers.capable, "best evidence first")));
    const f = S.form;
    card.append(h("div", { style: "margin-top:10px" }, h("b", {}, "Settings"),
      h("label", { style: "display:block;margin:6px 0" }, h("input", { type: "checkbox", checked: !!f.an, on: { change: e => { f.an = e.target.checked; } } }), " Route by signals (off: always the picker's default tier)"),
      h("label", { style: "display:block;margin:6px 0" }, h("input", { type: "checkbox", checked: !!f.compaction_override, on: { change: e => { f.compaction_override = e.target.checked; } } }), " Capable tier right after the agent's context was compacted"),
      h("label", { style: "display:block;margin:6px 0" }, h("input", { type: "checkbox", checked: !!f.judge, on: { change: e => { f.judge = e.target.checked; } } }), " Ask a fast model once per session when the signals are unsure (EASY/HARD)"),
      h("label", { style: "display:block;margin:6px 0" }, h("span", { style: "display:inline-block;min-width:190px" }, "Default tier when unsure"),
        h("select", { on: { change: e => { f.picker = e.target.value; } } }, [["efficient_first", "efficient first (cost)"], ["capable_first", "capable first (quality)"]].map(([v, t]) => h("option", { value: v, selected: f.picker === v }, t)))),
      num("threshold", "Confidence threshold", 0.05, "0.1 to 0.95. One maxed signal gives about 0.46; two agreeing signals pass 0.5."),
      num("capable_hold", "Capable hold (requests)", 1, "Keep the capable tier for N more requests after it was chosen. -1 pins it for the session."),
      num("efficient_hold", "Efficient hold (requests)", 1, "Same for the efficient tier after a switch to it. 0 disables."),
      num("window", "History window (tool results)", 1, "How many recent tool results the signals look at."),
      num("spread", "Efficient spread", 0.05, "Efficient tier = models scoring at least this share of the best score."),
      h("button", { class: "b s", disabled: S.busy, on: { click: save } }, S.busy ? "Saving…" : "Save")));
    const rows = (s.recent || []).slice(0, 15);
    card.append(h("div", { style: "margin-top:14px" }, h("b", {}, "Last decisions"),
      rows.length ? h("table", { style: "width:100%;font-size:12px;margin-top:6px" }, h("tr", {}, ["time", "app", "session", "tier", "why", "conf", "model"].map(t => h("th", { style: "text-align:left" }, t))),
        rows.map(r => h("tr", {}, [new Date(r.ts * 1000).toLocaleTimeString(), r.app, r.sid, r.tier, r.reason, String(r.confidence), r.route || "-"].map(t => h("td", {}, t)))))
        : h("div", { class: "di" }, "No requests yet.")));
    card.append(h("div", { class: "di", style: "margin-top:12px" }, "Claude Code: ANTHROPIC_BASE_URL=<this address>, ANTHROPIC_MODEL=omnipool-switchyard. OpenAI clients: model omnipool-switchyard. " +
      "Pin a tier with omnipool-switchyard-efficient or omnipool-switchyard-capable. Send a stable header X-Switchyard-Session when the agent has a session id; otherwise the first user message identifies the session."));
    return card;
  }

  window.EXTRA = (window.EXTRA || []).concat([{ name: "Switchyard", fn: switchyard }]);
})();
