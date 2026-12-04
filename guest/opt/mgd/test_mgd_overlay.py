"""Acceptance tests (controller-written) for Machine God's own visual layer in its Chrome: an arrow pointer that glides and ripples on click, and a pulsing glow along the
window edges while the agent works. Same behaviour class as the documented Claude-in-Chrome overlay, in the red of the Machine God UI (#ef5359). Own code, nothing copied from any extension.
Run: python3 -m pytest -q -p no:cacheprovider guest/opt/mgd/test_mgd_overlay.py"""
import os, re, shutil, subprocess, sys, tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_overlay as o


class W:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def call(self, m, p=None, *a, **k):
        self.calls.append((m, p or {}))
        if self.fail:
            raise OSError("tab gone")
        return {"result": {"value": None}}


def hexrgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def test_the_colour_is_the_red_of_the_machine_god_ui_not_orange():
    assert o.GLOW_COLOR.lower() == "#ef5359"              # the GUI's --red / --ac accent
    r, g, b = hexrgb(o.GLOW_COLOR)
    assert r > 200 and r > g + 80 and r > b + 80
    js = o.overlay_js(10, 20)
    assert o.GLOW_COLOR.lower() in js.lower()
    for other in ("#e8590c", "#d97757", "#ff7a00", "orange", "#2f6bff"):
        assert other not in js.lower()


def test_overlay_is_one_closed_shadow_host_that_never_touches_the_page_or_the_mouse():
    js = o.overlay_js(10, 20)
    flat = js.replace(" ", "").replace('"', "'")
    assert "__mgd_overlay" in js and "attachShadow({mode:'closed'})" in flat
    assert "getElementById('__mgd_overlay')" in flat      # reuse, never a second host
    assert js.count("pointer-events:none") >= 2 and "2147483647" in js
    assert "aria-hidden" in js                            # not part of the page's accessible tree
    assert "focus(" not in js and "addEventListener" not in js     # takes no focus, listens to nothing


def test_edge_glow_pulses_and_respects_reduced_motion():
    js = o.overlay_js(10, 20)
    assert "@keyframes" in js and "inset" in js and "prefers-reduced-motion" in js
    assert 1000 <= o.PULSE_MS <= 4000 and str(o.PULSE_MS) in js


def test_pointer_is_an_arrow_that_glides_and_ripples_on_click():
    js = o.overlay_js(10, 20)
    assert "<svg" in js and "<path" in js                 # an arrow, not a dot
    assert 250 <= o.PATH_MS <= 700 and str(o.PATH_MS) in js and "ease" in js
    plain, click = o.overlay_js(5, 6), o.overlay_js(5, 6, click=True)
    assert "ripple" in click and click != plain
    assert "5" in plain and "6" in plain


def test_overlay_fades_out_after_idle_and_hide_removes_everything():
    assert 3000 <= o.IDLE_MS <= 15000 and str(o.IDLE_MS) in o.overlay_js(1, 1)
    h = o.hide_js()
    assert "__mgd_overlay" in h and ("remove()" in h or "removeChild" in h)


def test_show_and_hide_send_one_evaluate_each_and_never_raise():
    w = W()
    o.show(w, 3, 4, click=True)
    o.hide(w)
    ev = [p for m, p in w.calls if m == "Runtime.evaluate"]
    assert len(ev) == 2 and "__mgd_overlay" in ev[0]["expression"]
    o.show(W(fail=True), 1, 1)             # the visual layer must never break an action
    o.hide(W(fail=True))


def test_coordinates_are_numbers_only_no_injection():
    js = o.overlay_js("1);alert(1);(", "2")      # hostile input is refused or coerced, never pasted into the script
    assert "alert" not in js


def test_off_switch_returns_nothing(monkeypatch):
    monkeypatch.setenv("MGD_OVERLAY_OFF", "1")
    w = W()
    o.show(w, 1, 1)
    assert w.calls == []


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_script_is_valid_javascript_and_builds_the_dom_in_a_stub_page():
    stub = r"""
const made=[];const shadow={innerHTML:'',appendChild(){},querySelector(){return {style:{},classList:{add(){},remove(){}},animate(){return {}} }}};
const host={id:'',style:{},setAttribute(){},attachShadow(m){host.mode=m.mode;return shadow},remove(){host.removed=true}};
global.window={matchMedia:()=>({matches:false}),setTimeout:setTimeout,clearTimeout:clearTimeout,__mgd_ov:undefined};
global.document={getElementById:()=>null,createElement:()=>host,documentElement:{appendChild(e){made.push(e)}}};
global.setTimeout=setTimeout;
const f=new Function(process.argv[2]);f();f();
console.log(JSON.stringify({n:made.length,mode:host.mode}));
"""
    js = o.overlay_js(10, 20, click=True)
    d = tempfile.mkdtemp()
    p = os.path.join(d, "stub.js")
    open(p, "w").write(stub)
    r = subprocess.run(["node", p, js], capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr
    assert '"mode":"closed"' in r.stdout
