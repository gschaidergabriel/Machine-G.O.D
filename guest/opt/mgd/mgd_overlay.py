"""Machine God overlay: red mouse-arrow pointer (tip = the click point, radiant glow) with edge glow, ripple on click, idle fade. Stdlib only."""

import os

GLOW_COLOR = "#ef5359"
PULSE_MS = 2400
PATH_MS = 450
IDLE_MS = 8000
_DARKER = "#a72b32"


def _coerce(v):
    try:
        return float(v)
    except Exception:
        return 0.0


def overlay_js(x, y, click=False):
    x = _coerce(x)
    y = _coerce(y)
    click_flag = "true" if click else "false"
    return f"""
(function() {{
  var host = document.getElementById('__mgd_overlay');
  if (!host) {{
    host = document.createElement('div');
    host.id = '__mgd_overlay';
    host.setAttribute('aria-hidden', 'true');
    host.style.cssText = 'position:fixed;left:0;top:0;width:100vw;height:100vh;z-index:2147483647;pointer-events:none;transition:opacity {IDLE_MS}ms ease;opacity:1;';
    var shadow = host.attachShadow({{mode: 'closed'}});
    host._shadow = shadow;
    var style = document.createElement('style');
    style.textContent = `
      :host {{
        --glow: {GLOW_COLOR};
        --darker: {_DARKER};
      }}
      @keyframes mgd-pulse {{
        0%, 100% {{ box-shadow: inset 0 0 0 0 var(--glow); }}
        50% {{ box-shadow: inset 0 0 80px 40px var(--glow); }}
      }}
      @media (prefers-reduced-motion: reduce) {{
        @keyframes mgd-pulse {{ 0%, 100% {{ box-shadow: inset 0 0 0 0 var(--glow); }} 50% {{ box-shadow: inset 0 0 0 0 var(--glow); }} }}
      }}
      .glow {{
        position: fixed; left: 0; top: 0; width: 100vw; height: 100vh;
        pointer-events:none;
        animation: mgd-pulse {PULSE_MS}ms ease-in-out infinite;
      }}
      .pointer {{
        position: fixed;
        left: {x}px;
        top: {y}px;
        margin: -2px 0 0 -2px;
        transition: left {PATH_MS}ms ease, top {PATH_MS}ms ease;
        pointer-events:none;
        width: 28px;
        height: 28px;
        filter: drop-shadow(0 0 4px var(--glow)) drop-shadow(0 0 12px var(--glow));
      }}
      .ripple {{
        position: absolute;
        left: 2px;
        top: 2px;
        transform: translate(-50%, -50%) scale(0);
        width: 40px;
        height: 40px;
        border: 3px solid var(--glow);
        border-radius: 50%;
        opacity: 0;
        animation: mgd-ripple 400ms ease-out forwards;
      }}
      @keyframes mgd-ripple {{
        to {{ transform: translate(-50%, -50%) scale(3); opacity: 0; }}
      }}
    `;
    shadow.appendChild(style);
    var glow = document.createElement('div');
    glow.className = 'glow';
    shadow.appendChild(glow);
    var pointer = document.createElement('div');
    pointer.className = 'pointer';
    pointer.innerHTML = `
      <svg width="28" height="28" viewBox="0 0 28 28" fill="none">
        <path d="M2 2 L2 22 L7.5 16.8 L11.4 25.2 L15 23.6 L11.2 15.4 L18.6 15.4 Z" fill="{GLOW_COLOR}" stroke="white" stroke-width="1.5" stroke-linejoin="round"/>
      </svg>
    `;
    shadow.appendChild(pointer);
    document.documentElement.appendChild(host);
  }} else {{
    var shadow = host._shadow;
    var pointer = shadow.querySelector('.pointer');
    if (pointer) {{
      pointer.style.left = {x} + 'px';
      pointer.style.top = {y} + 'px';
    }}
    if (host._idleTimer) clearTimeout(host._idleTimer);
    if (host._removeTimer) clearTimeout(host._removeTimer);
    host.style.opacity = '1';
  }}
  if ({click_flag}) {{
    var shadow = host._shadow;
    var pointer = shadow.querySelector('.pointer');
    if (pointer && pointer.appendChild) {{
      var ripple = document.createElement('div');
      ripple.className = 'ripple';
      pointer.appendChild(ripple);
      setTimeout(function() {{ ripple.remove(); }}, 400);
    }}
  }}
  if (host._idleTimer) clearTimeout(host._idleTimer);
  if (host._removeTimer) clearTimeout(host._removeTimer);
  host._idleTimer = setTimeout(function() {{
    host.style.opacity = '0';
    host._removeTimer = setTimeout(function() {{ host.remove(); }}, {IDLE_MS});
  }}, {IDLE_MS});
}})();
""".strip()


def hide_js():
    return """
(function() {
  var host = document.getElementById('__mgd_overlay');
  if (host) {
    if (host._idleTimer) clearTimeout(host._idleTimer);
    host.remove();
  }
})();
""".strip()


def show(w, x, y, click=False):
    if os.environ.get("MGD_OVERLAY_OFF") == "1":
        return
    try:
        w.call("Runtime.evaluate", {"expression": overlay_js(x, y, click), "returnByValue": True})
    except Exception:
        pass


def hide(w):
    if os.environ.get("MGD_OVERLAY_OFF") == "1":
        return
    try:
        w.call("Runtime.evaluate", {"expression": hide_js(), "returnByValue": True})
    except Exception:
        pass