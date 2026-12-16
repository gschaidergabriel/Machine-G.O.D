// Machine God side panel: chat (same /api/chat/* as before, conversation "main"), history, stop, cookie import. Talks only to 127.0.0.1 (GUI 8861, bridge 8865).
const GUI = "http://127.0.0.1:8861", BRIDGE = "http://127.0.0.1:8865";
const $ = (id) => document.getElementById(id);
const box = $("m"), inp = $("i"), btn = $("s"), st = $("st");
let job = null, after = 0, timer = null, shown = false;

async function api(base, path, body) {
  const init = body === undefined ? {headers: {"X-MGD": "1"}} : {method: "POST", headers: {"X-MGD": "1", "Content-Type": "application/json"}, body: JSON.stringify(body)};
  try {
    const r = await fetch(base + path, init);
    const j = await r.json().catch(() => ({error: "unklare Antwort (http " + r.status + ")"}));
    return r.ok ? j : Object.assign({error: "http " + r.status}, j);
  } catch (e) {
    return {error: "Machine God ist nicht erreichbar (" + base + "). Läuft die VM?"};
  }
}
const add = (cls, text) => { const d = document.createElement("div"); d.className = cls; d.textContent = text; box.appendChild(d); box.scrollTop = box.scrollHeight; return d; };
const busy = (on) => { btn.textContent = on ? "Stopp" : "Senden"; btn.className = on ? "stop" : ""; };

function showState(s) {
  if (!s || s.error) { st.textContent = ""; st.className = ""; return; }
  st.className = s.stopped ? "stop" : s.active ? "on" : "";
  st.textContent = s.stopped ? "gestoppt" : s.active ? "arbeitet …" : "";
}
chrome.runtime.onMessage.addListener((m) => { if (m && m.t === "state") showState(m.s); });
setInterval(async () => showState(await api(BRIDGE, "/agent/state")), 2000);

async function loop() {
  clearTimeout(timer);
  if (!job) return;
  const r = await api(GUI, "/api/chat/poll?job=" + encodeURIComponent(job) + "&after=" + after);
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
  if (job) {   // Stopp: end the chat job AND make the bridge refuse every write action until he is resumed
    await api(GUI, "/api/chat/cancel", {job});
    await api(BRIDGE, "/agent/stop", {});
    add("t", "gestoppt");
    return;
  }
  const text = inp.value.trim();
  if (!text) return;
  inp.value = "";
  add("u", text);
  await api(BRIDGE, "/agent/resume", {});   // a new message from the owner lifts an earlier stop
  const r = await api(GUI, "/api/chat/send", {text, conv: "main"});
  if (r.error) { add("e", r.error); return; }
  job = r.job; after = 0; shown = false; busy(true);
  loop();
}

async function init() {
  const h = await api(GUI, "/api/chat/history?conv=main");
  if (h.error) { add("e", h.error); return; }
  for (const j of h.jobs || []) { add("u", j.text); if (j.answer) add("a", j.answer); }
  const last = (h.jobs || []).slice(-1)[0];
  if (last && (last.state === "running" || last.state === "queued")) { job = last.id; after = 0; shown = false; busy(true); loop(); }
}

btn.onclick = send;
inp.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } });

// ---- cookie import: list (browser, profile, domains with counts; never values) -> the owner ticks -> one click imports ----
let nonce = null, profiles = [];
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
async function openImport() {
  $("ip").hidden = false; $("ir").textContent = ""; $("ido").disabled = true; $("il").textContent = "Suche Browser-Profile …";
  const r = await api(BRIDGE, "/agent/setup/browsers");
  if (r.error) { $("il").textContent = r.error; return; }
  nonce = r.nonce; profiles = r.browsers || [];
  $("il").innerHTML = "";
  for (const p of profiles) {
    const d = document.createElement("div"); d.className = "pf";
    const doms = (p.domains || []).slice(0, 300);
    d.innerHTML = `<label><input type="checkbox" class="pc" data-id="${esc(p.id)}" ${p.suggested ? "checked" : ""} ${p.error || !p.cookies ? "disabled" : ""}><span><b>${esc(p.browser)}</b> · ${esc(p.profile)} · ${p.cookies} Cookies${p.suggested ? " (zuletzt benutzt)" : ""}${p.error ? " · nicht lesbar: " + esc(p.error) : ""}</span></label>` +
      (doms.length ? `<details><summary>${(p.domains || []).length} Webseiten</summary>${doms.map((x) => `<div class="dm"><input type="checkbox" class="dc" data-p="${esc(p.id)}" data-d="${esc(x.d)}" checked><span>${esc(x.d)}</span><span>${x.n}</span></div>`).join("")}${(p.domains || []).length > doms.length ? `<div class="n">… und ${(p.domains || []).length - doms.length} weitere (werden mitimportiert)</div>` : ""}</details>` : "");
    $("il").appendChild(d);
  }
  if (!profiles.length) $("il").textContent = "Keine anderen Browser-Profile gefunden.";
  $("ido").disabled = !profiles.length;
}
async function doImport() {
  const sel = [...document.querySelectorAll(".pc:checked")].map((c) => ({id: c.dataset.id, exclude: [...document.querySelectorAll('.dc[data-p="' + c.dataset.id + '"]:not(:checked)')].map((x) => x.dataset.d)}));
  if (!sel.length) { $("ir").textContent = "Nichts ausgewählt."; return; }
  $("ido").disabled = true; $("ir").textContent = "Importiere …";
  const r = await api(BRIDGE, "/agent/setup/import", {nonce, selection: sel});
  nonce = null;
  $("ir").textContent = r.error ? "Fehler: " + r.error : `Fertig: ${r.imported} Cookies übernommen (${r.sent} gesendet, ${r.skipped} nicht lesbar, ${r.profiles} Profil(e)${r.conflicts ? ", " + r.conflicts + " Konflikt-Seiten ausgelassen" : ""}).`;
}
$("imp").onclick = openImport;
$("ix").onclick = () => { $("ip").hidden = true; };
$("ido").onclick = doImport;
init();
