"""Human-like pointer/keyboard of Machine God's Chrome (all over DevTools Input.*, deterministic through the seeded RNG and a recorded sleep), the Stop gate of the bridge,
the shared Chrome flags and the systemd unit. Run: python3 -m pytest -q test_mgd_human.py"""
import json, math, os, re, sys, threading, urllib.request, urllib.error
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_chrome as C


class W:
    def __init__(self):
        self.calls = []

    def call(self, m, p=None, *a, **k):
        self.calls.append((m, p or {}))
        return {"result": {"value": None}}

    def of(self, m, typ=None):
        return [p for mm, p in self.calls if mm == m and (typ is None or p.get("type") == typ)]


@pytest.fixture
def det(monkeypatch):
    C.seed(7)
    C.LAST_POS.clear()
    C.ABORT.clear()
    slept = []
    monkeypatch.setitem(C.SLEEP, "f", slept.append)
    yield slept
    C.ABORT.clear()


def test_bezier_is_curved_ends_exactly_and_is_seeded():
    C.seed(1)
    a = C.bezier_path(10, 10, 600, 400)
    C.seed(1)
    assert a == C.bezier_path(10, 10, 600, 400)                       # deterministic with a seed
    assert a[-1] == (600, 400)
    # not a straight line: some point is clearly away from the chord
    dx, dy = 590, 390
    dist = [abs((x - 10) * dy - (y - 10) * dx) / math.hypot(dx, dy) for x, y in a]
    assert max(dist) > 3
    # ease in/out: the first steps are shorter than the middle ones
    st = [math.hypot(a[i + 1][0] - a[i][0], a[i + 1][1] - a[i][1]) for i in range(len(a) - 1)]
    assert sum(st[:3]) / 3 < max(st[len(st) // 3: 2 * len(st) // 3])


def test_step_count_grows_with_distance_and_stays_bounded():
    C.seed(3)
    near, far = len(C.bezier_path(0, 0, 40, 0)), len(C.bezier_path(0, 0, 1500, 900))
    assert 5 <= near < far <= 70
    assert C.bezier_path(5, 5, 5.5, 5.5) == [(5.5, 5.5)]


def test_glide_steps_take_8_to_16_ms_and_the_route_ends_on_target(det):
    w = W()
    C.glide(w, 400, 300)
    moves = w.of("Input.dispatchMouseEvent", "mouseMoved")
    assert len(moves) >= 5 and (moves[-1]["x"], moves[-1]["y"]) == (400, 300)
    assert all(0.008 <= s <= 0.016 for s in det)
    assert C.LAST_POS["p"] == (400, 300)


def test_overshoot_happens_on_long_moves_and_comes_back(det):
    hits = 0
    for seed in range(40):
        C.seed(seed)
        pts = C.move_plan(0, 0, 800, 0)
        xs = [p[0] for p in pts]
        if max(xs) > 803:
            hits += 1
            assert pts[-1] == (800, 0)
    assert 3 <= hits <= 20                                             # roughly one in five
    C.seed(1)
    assert all(max(p[0] for p in C.move_plan(0, 0, 100, 0)) <= 106 for _ in range(20))   # short moves: no overshoot


def test_click_point_is_gaussian_inside_the_box_not_always_the_middle():
    C.seed(5)
    pts = [C.pick_point(200, 100, 100, 40) for _ in range(200)]
    assert all(150 <= x <= 250 and 80 <= y <= 120 for x, y in pts)
    assert len(set(pts)) > 150 and abs(sum(x for x, _ in pts) / 200 - 200) < 8
    assert C.pick_point(10, 10, 2, 2) == (10, 10)                        # tiny target: the middle


def test_ref_click_uses_the_box_of_the_element(det):
    w = W()
    w.call = lambda m, p=None, *a, **k: (w.calls.append((m, p or {})), {"result": {"value": [200, 100, 100, 40]}})[1]
    C.computer(w, {"action": "left_click", "ref": "ref_3"})
    pr = w.of("Input.dispatchMouseEvent", "mousePressed")[0]
    assert 150 <= pr["x"] <= 250 and 80 <= pr["y"] <= 120


def test_click_holds_the_button_50_to_130_ms(det):
    w = W()
    C.mouse(w, 100, 100)
    ev = [(m, p["type"]) for m, p in w.calls if m == "Input.dispatchMouseEvent"]
    i = ev.index(("Input.dispatchMouseEvent", "mousePressed"))
    assert ev[i + 1] == ("Input.dispatchMouseEvent", "mouseReleased")
    assert any(0.05 <= s <= 0.13 for s in det[-3:])


def test_double_click_is_two_presses_with_a_gap(det):
    w = W()
    C.computer(w, {"action": "double_click", "coordinate": [50, 60]})
    pr = [p["clickCount"] for p in w.of("Input.dispatchMouseEvent", "mousePressed")]
    rl = [p["clickCount"] for p in w.of("Input.dispatchMouseEvent", "mouseReleased")]
    assert pr == [1, 2] and rl == [1, 2]
    assert any(0.06 <= s <= 0.14 for s in det)


def test_typing_is_one_key_press_per_character_with_human_pauses(det):
    w = W()
    C.type_text(w, "Reolink RLC-811A, ok.")
    down, up = w.of("Input.dispatchKeyEvent", "keyDown"), w.of("Input.dispatchKeyEvent", "keyUp")
    assert "".join(p["text"] for p in down) == "Reolink RLC-811A, ok." and len(up) == len(down)
    assert not w.of("Input.insertText")
    assert down[8]["modifiers"] == 8 and down[0]["modifiers"] == 8 and down[1]["modifiers"] == 0   # 'R' is shifted, 'e' is not
    gaps = [s for s in det if s >= 0.03]
    assert min(det) > 0 and max(det) < 1.5 and len(set(gaps)) > 10     # varied, never instant
    assert sum(det) > 21 * 0.035                                       # clearly slower than one insertText


def test_pauses_are_longer_after_space_and_punctuation():
    C.seed(11)
    plain = sum(C.type_interval("a", 50) for _ in range(300)) / 300
    space = sum(C.type_interval(" ", 50) for _ in range(300)) / 300
    punct = sum(C.type_interval(".", 50) for _ in range(300)) / 300
    assert 0.035 <= plain < space < punct <= 0.9


def test_non_ascii_newline_and_emoji_go_in_per_character(det):
    w = W()
    C.type_text(w, "Grüße\n\U0001F600")
    ins = [p["text"] for p in w.of("Input.insertText")]
    assert ins == ["ü", "ß", "\n", "\U0001F600"]                        # newline stays a line break (never an Enter that sends)
    assert not any(p["key"] == "Enter" for p in w.of("Input.dispatchKeyEvent"))


def test_fast_option_and_very_long_texts(det):
    w = W()
    C.computer(w, {"action": "type", "text": "x" * 500, "fast": True})
    assert [p["text"] for p in w.of("Input.insertText")] == ["x" * 500] and not det
    w2, n = W(), 600
    C.type_text(w2, "a" * n)                                            # 300 < n <= 1200: per key, but faster
    assert len(w2.of("Input.dispatchKeyEvent", "keyDown")) == n and sum(det) / n < 0.07
    w3 = W()
    C.type_text(w3, "b" * 2000)                                          # > 1200: chunks
    assert 40 < len(w3.of("Input.insertText")) <= 60 and not w3.of("Input.dispatchKeyEvent")


def test_scroll_is_several_small_ticks(det):
    w = W()
    C.computer(w, {"action": "scroll", "coordinate": [300, 300], "scroll_direction": "down", "scroll_amount": 5})
    wh = w.of("Input.dispatchMouseEvent", "mouseWheel")
    assert len(wh) >= 5 and abs(sum(p["deltaY"] for p in wh) - 500) < 1e-6 and all(0 < p["deltaY"] <= 120 for p in wh)
    assert all(p["deltaX"] == 0 for p in wh)


def test_stop_ends_a_running_move_or_typing_at_once(det):
    w = W()
    C.ABORT.set()
    with pytest.raises(C.Stopped):
        C.type_text(w, "hello")
    with pytest.raises(C.Stopped):
        C.glide(w, 100, 100)
    assert len(w.of("Input.dispatchKeyEvent")) <= 1                     # at most the first key went out


def test_only_devtools_calls_are_used_never_the_desktop(det):
    w = W()
    C.computer(w, {"action": "left_click", "coordinate": [20, 20]})
    C.computer(w, {"action": "type", "text": "ab"})
    C.computer(w, {"action": "key", "text": "Enter"})
    assert {m for m, _ in w.calls} <= {"Input.dispatchMouseEvent", "Input.dispatchKeyEvent", "Input.insertText", "Runtime.evaluate"}
    src = open(os.path.join(HERE, "mgd_chrome.py")).read()
    assert not re.search(r"ydotool|uinput|xdotool|pyautogui|wtype", src)


def test_chrome_flags_are_shared_and_show_no_automation():
    argv = C.chrome_argv()
    assert argv[0] == "google-chrome" and "--user-data-dir=" + C.PROFILE in argv and "--remote-debugging-port=%d" % C.PORT in argv
    assert "--class=MGD-Chrome" in argv and "--remote-debugging-address=127.0.0.1" in argv
    assert not [f for f in argv if "enable-automation" in f or "headless" in f or "disable-blink-features" in f]
    assert "about:blank" not in argv                                    # a restored session, not an extra blank tab


def test_unit_uses_the_shared_flags_and_restarts_only_after_a_crash():
    u = open(os.path.join(HERE, "..", "..", "..", "host", "chrome", "mgd-chrome.service")).read()
    assert "mgd_chrome.py run" in u and "--remote-debugging" not in u and "--user-data-dir" not in u   # flags live in mgd_chrome.CHROME_FLAGS only
    assert "Restart=on-failure" in u and "WantedBy=graphical-session.target" in u and "PartOf=graphical-session.target" in u
    assert re.search(r"ExecStartPost=-.*load-ext", u)


def test_prepare_profile_sets_restore_and_clears_the_crash_flag(tmp_path):
    d = tmp_path / "Default"
    d.mkdir()
    (d / "Preferences").write_text(json.dumps({"profile": {"exit_type": "Crashed", "name": "x"}, "session": {"restore_on_startup": 5}}))
    assert C.prepare_profile(str(tmp_path))
    j = json.loads((d / "Preferences").read_text())
    assert j["session"]["restore_on_startup"] == 1 and j["profile"]["exit_type"] == "Normal" and j["profile"]["exited_cleanly"] is True and j["profile"]["name"] == "x"
    assert C.prepare_profile(str(tmp_path / "none")) is False


def test_ensure_prefers_the_unit_and_falls_back_to_a_process(monkeypatch):
    seen = []
    monkeypatch.setattr(C, "alive", lambda timeout=1.5: bool(seen) and seen[-1] in ("unit", "popen"))
    monkeypatch.setattr(C, "start_service", lambda timeout=25: seen.append("unit") or True)
    monkeypatch.setattr(C, "load_extension", lambda: {})
    C.ensure()
    assert seen == ["unit"]
    seen.clear()
    monkeypatch.setattr(C, "start_service", lambda timeout=25: seen.append("nounit") or False)
    monkeypatch.setattr(C, "prepare_profile", lambda profile=None: True)
    monkeypatch.setattr(C.subprocess, "Popen", lambda *a, **k: seen.append("popen"))
    C.ensure()
    assert seen == ["nounit", "popen"]


def test_ext_id_is_32_letters_a_to_p_and_stable():
    i = C.ext_id()
    assert re.fullmatch(r"[a-p]{32}", i) and i == C.ext_id()


# ---- bridge: agent state, stop gate, origin checks ----
@pytest.fixture
def mb(tmp_path, monkeypatch):
    monkeypatch.setenv("MGD_HOME", str(tmp_path))
    import importlib, mgd_browser
    importlib.reload(mgd_browser)
    mgd_browser.calls = []
    monkeypatch.setattr(mgd_browser, "ext_call", lambda t, a, timeout=60: mgd_browser.calls.append((t, a)) or {"result": {"content": [{"text": "tabId 4711 ok"}]}})
    monkeypatch.setattr(mgd_browser, "gui_running", lambda: [])
    monkeypatch.setattr(mgd_browser.mgd_chrome, "http", lambda p, *a, **k: [{"id": "T1", "type": "page", "url": "https://example.org/"}, {"id": "T2", "type": "page", "url": "https://other.org/"}])
    yield mgd_browser
    mgd_browser.mgd_chrome.ABORT.clear()


def test_state_lists_the_tabs_he_touched_and_goes_idle(mb):
    now = [1000.0]
    mb.AGENT["now"] = lambda: now[0]
    mb.mgd_chrome.ids["4711"] = "T1"
    mb.save_consent({"example.org": "write"})
    assert mb.agent_state()["active"] is False
    mb.handle_call({"tool": "navigate", "args": {"url": "https://example.org", "tabId": 4711}})
    s = mb.agent_state()
    assert s["active"] is True and s["tabs"] == [{"id": "T1", "url": "https://example.org/"}]
    now[0] += mb.IDLE + 1
    assert mb.agent_state()["active"] is False and mb.agent_state()["tabs"]     # still grouped, no longer glowing
    now[0] += mb.TAB_TTL
    assert mb.agent_state()["tabs"] == []


def test_stop_refuses_writes_until_resume_but_reads_stay(mb):
    mb.save_consent({"example.org": "write"})
    mb.handle_call({"tool": "navigate", "args": {"url": "https://example.org", "tabId": 4711}})
    n = len(mb.calls)
    assert mb.agent_stop()["stopped"] is True and mb.mgd_chrome.ABORT.is_set()
    for tool, args in (("computer", {"action": "left_click", "coordinate": [1, 1]}), ("computer", {"action": "type", "text": "x"}), ("computer", {"action": "scroll"}),
                       ("navigate", {"url": "https://example.org"}), ("form_input", {"ref": "ref_1", "value": "x"}), ("tabs_create_mcp", {"url": "https://example.org"})):
        code, r = mb.handle_call({"tool": tool, "args": dict(args, tabId=4711)})
        assert code == 423 and "Stop" in r["error"], (tool, code)
    assert len(mb.calls) == n
    assert mb.handle_call({"tool": "get_page_text", "args": {"tabId": 4711}})[0] == 200
    assert mb.agent_state()["stopped"] is True and mb.agent_state()["active"] is False
    mb.agent_resume()
    assert not mb.mgd_chrome.ABORT.is_set()
    assert mb.handle_call({"tool": "computer", "args": {"tabId": 4711, "action": "left_click", "coordinate": [1, 1]}})[0] == 200


def test_stop_cancels_the_running_chat_jobs(mb, monkeypatch):
    sent = []
    monkeypatch.setattr(mb, "gui_running", lambda: ["job1", "job2"])
    monkeypatch.setattr(mb, "gui_json", lambda path, body=None, timeout=1.5: sent.append((path, body)) or {})
    assert mb.agent_stop()["cancelled"] == 2
    assert sent == [("/api/chat/cancel", {"job": "job1"}), ("/api/chat/cancel", {"job": "job2"})]


def test_http_agent_endpoints_need_the_header_and_a_known_origin(mb, monkeypatch):
    from http.server import ThreadingHTTPServer
    monkeypatch.setattr(mb, "setup_proxy", lambda path, body=None: (200, {"path": path, "body": body}))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), mb.H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % srv.server_address[1]
    me = "chrome-extension://" + mb.mgd_chrome.ext_id()

    def go(path, method="GET", h=None, body=None):
        req = urllib.request.Request(base + path, None if body is None else json.dumps(body).encode(), h or {}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, {}
    assert go("/agent/state")[0] == 403                                                      # no header
    assert go("/agent/state", h={"X-MGD": "1", "Origin": "http://evil.example"})[0] == 403   # a web page
    assert go("/agent/state", h={"X-MGD": "1", "Origin": "chrome-extension://" + "a" * 32})[0] == 403   # another extension
    code, j = go("/agent/state", h={"X-MGD": "1", "Origin": me})
    assert code == 200 and set(j) >= {"active", "stopped", "tabs"}
    assert go("/agent/stop", "POST", {"X-MGD": "1", "Origin": me}, {})[1]["stopped"] is True
    assert mb.AGENT["stop"] is True
    assert go("/agent/resume", "POST", {"X-MGD": "1", "Origin": me}, {})[1]["stopped"] is False
    code, j = go("/agent/setup/import", "POST", {"X-MGD": "1", "Origin": me}, {"nonce": "n1", "selection": [{"id": "x"}]})
    assert code == 200 and j["path"] == "/setup/chrome/import" and j["body"]["nonce"] == "n1"
    assert go("/agent/setup/browsers", h={"X-MGD": "1", "Origin": me})[1]["path"] == "/setup/chrome/browsers"
    srv.shutdown()
