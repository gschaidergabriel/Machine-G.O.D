// Machine God side panel chat. Enter sends, Shift+Enter is a new line. All network goes through background.js.
const $ = (id) => document.getElementById(id);
const box = $("m"), inp = $("i"), btn = $("s"), st = $("st");
let job = null, after = 0, timer = null, shown = false;

const ask = (msg) => new Promise((ok) => { try { chrome.runtime.sendMessage(msg, (r) => ok(r || {error: "extension restarted, reopen the panel"})); } catch (e) { ok({error: "extension restarted, reopen the panel"}); } });
const add = (cls, text) => { const d = document.createElement("div"); d.className = cls; d.textContent = text; box.appendChild(d); box.scrollTop = box.scrollHeight; return d; };
const busy = (on) => { btn.textContent = on ? "Stop" : "Send"; btn.className = on ? "stop" : ""; st.textContent = on ? "working ..." : ""; };

async function loop() {
  clearTimeout(timer);
  if (!job) return;
  const r = await ask({t: "poll", job, after});
  if (r.error) { add("e", r.error); job = null; busy(false); return; }
  for (const e of r.events) {
    if (e.kind === "text") { add("a", e.text); shown = true; }
    else if (e.kind === "tool") add("t", e.text);
    else if (e.kind === "result" && (e.error || !shown)) add(e.error ? "e" : "a", e.text);
  }
  after = r.next;
  if (r.done) { job = null; busy(false); } else timer = setTimeout(loop, r.events.length ? 300 : 800);
}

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

(async () => {
  inp.focus();
  const h = await ask({t: "history"});
  if (h.error) { add("e", h.error); return; }
  for (const j of h.jobs || []) { add("u", j.text); if (j.answer) add("a", j.answer); }
  const last = (h.jobs || []).slice(-1)[0];
  if (last && (last.state === "running" || last.state === "queued")) { job = last.id; after = 0; shown = false; busy(true); loop(); }
})();

btn.onclick = send;
inp.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } });
