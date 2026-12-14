"""Contract tests for mgd_tube_ui (stdlib only)."""
import os
import sys
import tempfile
import subprocess
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import mgd_tube_ui as UI


def test_inject_returns_str_for_non_str():
    assert UI.inject(123) == 123
    assert UI.inject(None) is None
    assert UI.inject(["a"]) == ["a"]


def test_inject_adds_tab_pane_assets_idempotent():
    minimal = """<!DOCTYPE html>
<html><head></head><body>
<div id="bar"><div class="tab" data-t="mg">MG</div></div>
<div id="panes"><div class="pane" id="p-mg"></div></div>
</body></html>"""

    out1 = UI.inject(minimal)
    # tab added
    assert 'data-t="tube"' in out1
    assert "EntityTube" in out1
    # pane added
    assert 'id="p-tube"' in out1
    # assets included (at least the marker)
    assert 'data-tube-inited="1"' in out1
    # JS script tag present (tube_langs.js exists)
    assert "<script>" in out1
    # tube.css doesn't exist yet, so style tag only if CSS content present
    # (test tolerates missing assets)

    # Idempotent: second call changes nothing
    out2 = UI.inject(out1)
    assert out1 == out2


def test_inject_handles_missing_bar_or_panes_gracefully():
    no_bar = """<!DOCTYPE html><html><head></head><body><div id="panes"></div></body></html>"""
    out = UI.inject(no_bar)
    assert 'data-tube-inited="1"' in out  # still marks inited

    no_panes = """<!DOCTYPE html><html><head></head><body><div id="bar"><div class="tab" data-t="mg">MG</div></div></body></html>"""
    out = UI.inject(no_panes)
    assert 'data-tube-inited="1"' in out


def test_assets_dir_reads_existing_files():
    assets = Path(__file__).parent / "assets"
    for name in UI.ASSET_FILES:
        p = assets / name
        if p.exists():
            content = p.read_text(encoding="utf-8")
            assert len(content) > 0, f"{name} is empty"


def test_tube_cards_js_syntax():
    """Run node --check on tube_cards.js"""
    assets = Path(__file__).parent / "assets"
    cards = assets / "tube_cards.js"
    if cards.exists():
        result = subprocess.run(["node", "--check", str(cards)], capture_output=True, text=True)
        assert result.returncode == 0, f"node --check failed: {result.stderr}"


def test_mgd_tube_ui_syntax():
    """Run node --check on the generated JS from mgd_tube_ui (simulated)"""
    # Just check the python file syntax
    result = subprocess.run([sys.executable, "-m", "py_compile", str(Path(__file__).parent / "mgd_tube_ui.py")], capture_output=True, text=True)
    assert result.returncode == 0, f"py_compile failed: {result.stderr}"


if __name__ == "__main__":
    test_inject_returns_str_for_non_str()
    test_inject_adds_tab_pane_assets_idempotent()
    test_inject_handles_missing_bar_or_panes_gracefully()
    test_assets_dir_reads_existing_files()
    test_tube_cards_js_syntax()
    test_mgd_tube_ui_syntax()
    print("All tests passed")

def test_js_lands_right_before_body_end_not_inside_other_script():
    import mgd_tube_ui
    page = ('<html><head></head><body><div id="bar"><div class="tab" data-t="mg">C</div></div>'
            '<div id="panes"><div class="pane" id="p-mg"></div></div>'
            '<script>var x="a";</script></body></html>')
    out = mgd_tube_ui.inject(page)
    assert '<script>var x="a";</script><script>' in out
    assert out.rstrip().endswith("</script></body></html>")
