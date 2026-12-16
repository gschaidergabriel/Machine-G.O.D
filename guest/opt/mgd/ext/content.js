// Machine God extension, page part. Two things, both in closed shadow roots under <html> (not under <body>), aria-hidden and without any text in the light DOM,
// so Machine God's own page reads (read_page / get_page_text) never see them:
//  1. a small "MG" button at the bottom right that opens the side panel
//  2. while Machine God works in this tab (message from background.js): a glowing blue border around the page and a thin bar "Machine God arbeitet ... [Stopp]".
// Both ignore the mouse (pointer-events:none) except the buttons themselves, so clicks of Machine God's pointer are never swallowed.
(() => {
  if (window.top !== window || document.getElementById("mgd-dock-host")) return;
  const mk = (id, css) => { const h = document.createElement("div"); h.id = id; h.setAttribute("aria-hidden", "true"); h.style.cssText = "all:initial;" + css; return [h, h.attachShadow({mode: "closed"})]; };
  const FONT = 'font:13px "DejaVu Sans",system-ui,sans-serif';

  const [dock, dr] = mk("mgd-dock-host", "position:fixed;right:14px;bottom:14px;z-index:2147483646;");
  dr.innerHTML = `<style>:host{all:initial}button{width:40px;height:40px;border:1px solid #1d4ed8;border-radius:50%;background:#0b1f55;color:#93c5fd;cursor:pointer;font:700 12px system-ui;opacity:.55}button:hover{opacity:1;border-color:#60a5fa}</style><button type="button" title="Machine God">MG</button>`;
  dr.querySelector("button").onclick = () => { try { chrome.runtime.sendMessage({t: "open-panel"}); } catch (e) {} };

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

  chrome.runtime.onMessage.addListener((m) => {
    if (!m || m.t !== "work") return;
    stopped = !!m.stopped;
    ov.style.display = m.on ? "block" : "none";
    g.className = stopped ? "s" : "";
    t.textContent = stopped ? "Machine God ist gestoppt" : "Machine God arbeitet …";
    x.textContent = stopped ? "Weiter" : "Stopp";
  });
  for (const e of [dock, ov]) document.documentElement.appendChild(e);
})();
