"""The pointer works inside the page (DevTools events), never through the desktop mouse."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_chrome


class W:
    def __init__(self):
        self.calls = []
    def call(self, m, p=None, *a, **k):
        self.calls.append((m, p))
        return {"result": {"result": {"value": None}}}


def test_click_glides_then_presses_and_uses_only_devtools():
    w = W(); mgd_chrome.LAST_POS.clear()
    mgd_chrome.mouse(w, 100, 50)
    kinds = [p["type"] for m, p in w.calls if m == "Input.dispatchMouseEvent"]
    assert kinds[:4] == ["mouseMoved"] * 4 and kinds[-2:] == ["mousePressed", "mouseReleased"]
    assert all(m in ("Input.dispatchMouseEvent", "Runtime.evaluate") for m, _ in w.calls)
    assert any(m == "Runtime.evaluate" and "__mgd_overlay" in str(p) for m, p in w.calls)


def test_hover_moves_without_pressing():
    w = W()
    mgd_chrome.mouse(w, 10, 10, "hover")
    assert "mousePressed" not in [p.get("type") for m, p in w.calls if p]
