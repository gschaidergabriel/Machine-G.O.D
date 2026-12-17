// Machine God extension, service worker.
// 1. the toolbar icon opens the side panel (panel.html = chat, history, stop, cookie import)
// 2. about once a second it asks the bridge (127.0.0.1:8865 /agent/state) what Machine God is doing: tabs he works in go into a blue tab group "Machine God",
//    and while he works the content script shows a glowing border + a thin bar with a stop button on those tabs
// Network goes only to 127.0.0.1 (GUI 8861 for the chat, bridge 8865 for state/stop/setup). Cookie values never pass through here (counts and domains only).
const GUI = "http://127.0.0.1:8861", BRIDGE = "http://127.0.0.1:8865";
const GROUP_TITLE = "Machine God";

async function call(base, path, body) {
  const init = body === undefined ? {headers: {"X-MGD": "1"}} : {method: "POST", headers: {"X-MGD": "1", "Content-Type": "application/json"}, body: JSON.stringify(body)};
  try {
    const r = await fetch(base + path, init);
    const j = await r.json().catch(() => ({error: "bad reply (http " + r.status + ")"}));
    return r.ok ? j : Object.assign({error: "http " + r.status}, j);
  } catch (e) {
    return {error: "not reachable: " + base};
  }
}

chrome.runtime.onInstalled.addListener(() => chrome.sidePanel.setPanelBehavior({openPanelOnActionClick: true}).catch(() => {}));
chrome.runtime.onStartup.addListener(() => chrome.sidePanel.setPanelBehavior({openPanelOnActionClick: true}).catch(() => {}));
chrome.sidePanel.setPanelBehavior({openPanelOnActionClick: true}).catch(() => {});

chrome.runtime.onMessage.addListener((m, sender, reply) => {
  if (!sender.tab && sender.id !== chrome.runtime.id) return false;
  let p;
  if (m.t === "send") p = api("/api/chat/send", {text: String(m.text || ""), conv: "main"});
  else if (m.t === "poll") p = api("/api/chat/poll?job=" + encodeURIComponent(m.job) + "&after=" + (m.after | 0));
  else if (m.t === "cancel") p = api("/api/chat/cancel", {job: String(m.job || "")});
  else if (m.t === "history") p = api("/api/chat/history?conv=main");
  else if (m.t === "status") p = api("/api/chat/status");
  else if (m.t === "turn") p = api("/api/time/turn");
  else return false;
  p.then(reply);
  return true;   // keep the channel open for the async reply
});

let last = {active: false, stopped: false, tabs: []};
let shown = new Set();   // chrome tab ids that currently show the overlay

async function chromeTabIds(targets) {
  // bridge gives CDP target ids (+ url); chrome.debugger.getTargets maps them to chrome tab ids (it attaches nothing, no info bar)
  let map = new Map();
  try { for (const t of await chrome.debugger.getTargets()) if (t.type === "page" && t.tabId) map.set(t.id, t.tabId); } catch (e) {}
  const ids = [];
  for (const t of targets) {
    if (map.has(t.id)) { ids.push(map.get(t.id)); continue; }
    try { const hit = (await chrome.tabs.query({url: t.url.split("#")[0]}))[0]; if (hit) ids.push(hit.id); } catch (e) {}
  }
  return [...new Set(ids)];
}

async function group(tabIds) {
  const byWin = new Map();
  for (const id of tabIds) {
    try { const t = await chrome.tabs.get(id); byWin.set(t.windowId, [...(byWin.get(t.windowId) || []), t]); } catch (e) {}
  }
  for (const [win, tabs] of byWin) {
    const todo = tabs.filter((t) => t.groupId === -1 || t.groupId === chrome.tabGroups.TAB_GROUP_ID_NONE).map((t) => t.id);
    if (!todo.length) continue;
    const existing = (await chrome.tabGroups.query({windowId: win, title: GROUP_TITLE}))[0];
    const gid = await chrome.tabs.group(existing ? {tabIds: todo, groupId: existing.id} : {tabIds: todo, createProperties: {windowId: win}});
    await chrome.tabGroups.update(gid, {title: GROUP_TITLE, color: "blue"});
  }
}

async function tick() {
  const s = await call(BRIDGE, "/agent/state");
  if (s.error) { last = {active: false, stopped: false, tabs: [], error: s.error}; } else last = s;
  const ids = s.error ? [] : await chromeTabIds(s.tabs || []);
  if (ids.length) group(ids).catch(() => {});
  const want = new Set(s.active || s.stopped ? ids : []);
  for (const id of new Set([...shown, ...want])) {
    chrome.tabs.sendMessage(id, {t: "work", on: want.has(id), stopped: !!s.stopped}).catch(() => {});
  }
  shown = want;
  chrome.runtime.sendMessage({t: "state", s: last}).catch(() => {});
}

// keep polling: every chrome.* call resets the worker's idle timer, so a 1 s loop that touches an extension API keeps the worker alive
setInterval(() => { tick().catch(() => {}); chrome.runtime.getPlatformInfo(() => {}); }, 1000);
tick().catch(() => {});
