"""Hover-preview logic and asset wiring for the EntityTube UI (node + stdlib only)."""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
ASSETS = HERE / "assets"
sys.path.insert(0, str(HERE))
import mgd_tube_ui as UI

CONTROLLER_JS = r"""
const P = require(process.argv[1]);
let now = 0, tm = [], id = 0;
const setT = (f, ms) => { tm.push({ id: ++id, f, at: now + ms }); return id; };
const clrT = i => { tm = tm.filter(t => t.id !== i); };
const adv = ms => { now += ms; tm.sort((a, b) => a.at - b.at); while (tm.length && tm[0].at <= now) tm.shift().f(); };
const log = []; let on = true;
const c = P.createController({ setTimeout: setT, clearTimeout: clrT, enabled: () => on,
  start: card => { log.push('start:' + card.n); return { stop: () => log.push('stop:' + card.n) }; } });
const A = { n: 'A', contains: x => x === A.kid, kid: {} }, B = { n: 'B', contains: () => false };
const eq = (a, b, m) => { if (JSON.stringify(a) !== JSON.stringify(b)) { console.error(m, JSON.stringify(a), JSON.stringify(b)); process.exit(1); } };
const scenario = process.argv[2];
if (scenario === 'delay') {
  c.enter(A); adv(349); eq(log, [], 'no start before 350ms'); adv(1); eq(log, ['start:A'], 'start at 350ms');
  c.enter(A); adv(1000); eq(log, ['start:A'], 'same card is a no-op');
} else if (scenario === 'single') {
  c.enter(A); adv(350); c.enter(B); eq(log, ['start:A', 'stop:A'], 'A stopped when B entered');
  adv(350); eq(log, ['start:A', 'stop:A', 'start:B'], 'B starts after its own delay');
} else if (scenario === 'leave') {
  c.enter(A); adv(350); c.leave(A, A.kid); eq(c.active, A, 'moving into a child keeps preview');
  c.leave(A, null); eq(log, ['start:A', 'stop:A'], 'leave stops instantly'); eq(c.active, null, 'nothing active');
  c.enter(B); adv(200); c.leave(B, null); adv(1000); eq(log, ['start:A', 'stop:A'], 'leave before delay cancels');
} else if (scenario === 'cap') {
  c.enter(A); adv(350); adv(12000); eq(log, ['start:A', 'stop:A'], 'hard cap stops the preview');
} else if (scenario === 'disabled') {
  on = false; c.enter(A); adv(1000); eq(log, [], 'disabled never starts');
  on = true; c.enter(A); on = false; adv(1000); eq(log, [], 'disabled during delay never starts');
}
console.log('ok');
"""


def run_node(scenario):
    r = subprocess.run(["node", "-e", CONTROLLER_JS, str(ASSETS / "tube_preview.js"), scenario],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "ok" in r.stdout, r.stderr


def test_delay_350ms_then_start_once():
    run_node("delay")


def test_only_one_active_preview():
    run_node("single")


def test_leave_stops_instantly_and_cancels_pending():
    run_node("leave")


def test_hard_cap_stops_preview():
    run_node("cap")


def test_disabled_never_starts():
    run_node("disabled")


def test_gate_requires_every_condition():
    env = "{pref:true,reduced:false,finePointer:true,saveData:false,hidden:false}"
    js = ("const P=require(process.argv[1]);const e=%s;"
          "const bad=[['pref',false],['reduced',true],['finePointer',false],['saveData',true],['hidden',true]];"
          "if(!P.allowed(e))process.exit(2);"
          "for(const [k,v] of bad){if(P.allowed(Object.assign({},e,{[k]:v})))process.exit(3);}console.log('ok')" % env)
    r = subprocess.run(["node", "-e", js, str(ASSETS / "tube_preview.js")], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stdout + r.stderr


def test_hover_is_never_a_view_event():
    src = (ASSETS / "tube_preview.js").read_text(encoding="utf-8")
    for forbidden in ("/event", "api(", "fetch(", "/tube/history", "XMLHttpRequest"):
        assert forbidden not in src, forbidden
    assert "/tube/stream" in src


def test_every_asset_passes_node_check():
    for p in sorted(ASSETS.glob("*.js")):
        r = subprocess.run(["node", "--check", str(p)], capture_output=True, text=True)
        assert r.returncode == 0, p.name + ": " + r.stderr


def test_new_assets_registered_in_dependency_order():
    names = UI.ASSET_FILES
    assert names.index("tube_i18n_ux.js") > names.index("tube_i18n.js")
    assert names.index("tube_preview.js") < names.index("tube_ux.js") < names.index("tube_cards.js")
    assert "tube_ux.css" in names and "tube-preview" in UI.CSS


def test_css_has_reduced_motion_and_no_external_urls_or_blue():
    css = UI.CSS
    assert "prefers-reduced-motion: reduce" in css and ".tube-preview" in css
    assert "http://" not in css and "https://" not in css and "@import" not in css
    assert "blue" not in css.lower()


def test_watch_remembers_playback_settings():
    src = (ASSETS / "tube_watch.js").read_text(encoding="utf-8")
    for needle in ("volumechange", "ratechange", "'tube:pos'", "dblclick", "autonext", "textTracks"):
        assert needle in src, needle
