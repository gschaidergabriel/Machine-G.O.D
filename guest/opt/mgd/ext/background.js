// Machine God extension, service worker: the only place that talks to the Machine God GUI (content scripts are subject to the page's CORS, this worker is not).
// Messages from content.js: {t:"send",text} {t:"poll",job,after} {t:"cancel",job} {t:"history"} {t:"status"}.
const BASE = "http://127.0.0.1:8861";

async function api(path, body) {
  const init = body === undefined ? {} : {method: "POST", headers: {"X-MGD": "1", "Content-Type": "application/json"}, body: JSON.stringify(body)};
  try {
    const r = await fetch(BASE + path, init);
    const j = await r.json().catch(() => ({error: "bad reply (http " + r.status + ")"}));
    return r.ok ? j : Object.assign({error: "http " + r.status}, j);
  } catch (e) {
    return {error: "Machine God is not reachable on " + BASE + " (is the VM up?)"};
  }
}

chrome.runtime.onMessage.addListener((m, sender, reply) => {
  if (!sender.tab && sender.id !== chrome.runtime.id) return false;
  let p;
  if (m.t === "send") p = api("/api/chat/send", {text: String(m.text || ""), conv: "main"});
  else if (m.t === "poll") p = api("/api/chat/poll?job=" + encodeURIComponent(m.job) + "&after=" + (m.after | 0));
  else if (m.t === "cancel") p = api("/api/chat/cancel", {job: String(m.job || "")});
  else if (m.t === "history") p = api("/api/chat/history?conv=main");
  else if (m.t === "status") p = api("/api/chat/status");
  // t:"turn"
  else if (m.t === "turn") p = api("/api/time/turn");
t:"turn"
  else return false;
  p.then(reply);
  return true;   // keep the channel open for the async reply
});

// the toolbar button opens/closes the dock on the current tab
chrome.action.onClicked.addListener((tab) => { if (tab.id) chrome.tabs.sendMessage(tab.id, {t: "toggle"}).catch(() => {}); });
