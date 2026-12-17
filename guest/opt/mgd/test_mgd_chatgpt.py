#!/usr/bin/env python3
"""Acceptance checks for mgd_chatgpt.py: the guest side of the ChatGPT route (second opinion through the omnipool, model `chatgpt/chat`, CHAT mode only). Written BEFORE the module.
Stand-ins for the omnipool (models list, llm call), no network, no host. The module itself must not open a socket or start a process: it only calls the injected `llm`.
pytest or standalone (prints {check: [PASS|FAIL, detail]} JSON). Spec: docs/umzug/chatgpt-bruecke.md."""
import json, os, re, shutil, sys, tempfile, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_gwt as G
import mgd_gwt_router as R
import mgd_chatgpt as C

KEEP = []
T = [500000.0]
SECRET = "sk-" + "Zz9Yy8Xx7Ww6Vv5Uu4Tt3Ss2"


def rig(models=("chatplus/chat",), answer="a second opinion", **kw):
    calls = []
    state = {"models": list(models), "boom": False, "answer": answer}

    def llm(model, system, prompt):
        calls.append((model, system, prompt))
        if state["boom"]:
            raise OSError("down")
        return state["answer"]
    r = C.Route(lambda: list(state["models"]), llm, clock=lambda: T[0], **kw)
    return r, calls, state


def test_wants_only_plain_reasoning_never_effects_or_private():
    assert C.wants("reason") and C.wants("long") and C.wants("de") and C.wants("code")
    assert not C.wants("tool") and not C.wants("reason", tools=["Bash"]) and not C.wants("reason", tools=["Write", "Read"])
    assert not C.wants("reason", origin="retina") and not C.wants("reason", origin="mail") and not C.wants("json", tools=None, origin="camera")


def test_only_the_chat_model_is_used_never_work_or_codex():
    r, calls, st = rig(models=("chatplus/work", "chatgpt/codex", "chatgpt/chat", "chatplus/chat", "groq/x"))
    out = r.ask("Zweitmeinung zu X?")
    assert out["ok"] and out["text"] == "a second opinion" and out["advisory"] is True and calls[0][0] == "chatplus/chat"
    r2, calls2, _ = rig(models=("chatplus/work", "chatplus/codex", "chatgpt/codex", "chatgpt/chat", "groq/x"))
    out = r2.ask("hi")
    assert not out["ok"] and out["why"] == "not_offered" and not calls2
    r3, calls3, _ = rig(models=())
    assert r3.ask("hi")["why"] == "not_offered" and r3.available() is False


def test_private_material_never_reaches_the_omnipool_and_secrets_are_redacted():
    r, calls, _ = rig()
    out = r.ask("[retina:screen] Fenster: Bank")
    assert not out["ok"] and out["why"] == "blocked_private" and not calls
    out = r.ask("hi", origin="camera")
    assert not out["ok"] and out["why"] == "blocked_private" and not calls
    out = r.ask("Erklaere bitte, warum %s nicht in einen Prompt gehoert, password=hunter2hunter2" % SECRET)
    assert out["ok"] and SECRET not in calls[-1][2] and "hunter2hunter2" not in calls[-1][2] and "Erklaere bitte" in calls[-1][2]
    assert r.status()["counts"]["blocked"] == 2


def test_guest_budget_is_its_own_second_lock():
    r, calls, _ = rig(per_hour=2, per_day=3, min_interval_s=0)
    T[0] = 600000.0
    assert r.ask("a")["ok"] and r.ask("b")["ok"]
    out = r.ask("c")
    assert not out["ok"] and out["why"] == "budget_hour" and len(calls) == 2
    T[0] += 3601
    assert r.ask("d")["ok"]
    out = r.ask("e")
    assert not out["ok"] and out["why"] == "budget_day"


def test_fail_open_and_back_off_after_failure():
    r, calls, st = rig(per_hour=50, per_day=500, min_interval_s=0, rest_s=300)
    T[0] = 700000.0
    st["boom"] = True
    out = r.ask("a")
    assert not out["ok"] and out["why"] == "failed" and out["text"] is None
    n = len(calls)
    out = r.ask("b")
    assert not out["ok"] and out["why"] == "resting" and len(calls) == n, "a failed route rests; no hammering"
    T[0] += 301
    st["boom"] = False
    assert r.ask("c")["ok"]
    st["answer"] = "   "
    T[0] += 1
    out = r.ask("d")
    assert not out["ok"] and out["why"] == "failed", "an empty answer is a failure"


def test_signal_to_the_router_only_on_change_with_an_existing_kind():
    d = tempfile.mkdtemp(prefix="cgg-")
    KEEP.append(d)
    s = G.Store(os.path.join(d, "u.db"))
    s.set_mode("active")
    router = R.Router(s, clock=lambda: T[0])
    r, calls, st = rig()
    T[0] = 800000.0
    seen = []
    orig = router.post
    router.post = lambda **k: seen.append(k) or orig(**k)
    r.tick(router)
    assert len(seen) == 1 and seen[0]["kind"] == "connector.changed" and seen[0]["system"] == "connectors" and seen[0]["key"] == "chatgpt-route" and seen[0]["value"] == "on"
    assert "connector.changed" in R.KINDS
    T[0] += 60
    r.tick(router)
    assert len(seen) == 1, "unchanged state is not posted again"
    st["models"] = []
    T[0] += 60
    r.tick(router)
    assert len(seen) == 2 and seen[1]["value"] == "off"
    assert not any(x for x in seen if "second opinion" in str(x.get("text", "")) or "Zweitmeinung" in str(x.get("text", ""))), "a signal carries state, never an answer"


def test_status_and_role_view_carry_no_text():
    r, calls, st = rig()
    r.ask("geheime Frage 4711")
    s = r.status()
    blob = json.dumps(s)
    assert "4711" not in blob and "second opinion" not in blob
    assert s["offered"] is True and s["model"] == "chatplus/chat" and s["mode"] == "chat-only" and s["counts"]["ok"] == 1 and "budget_left" in s
    role = C.ROLE
    assert role[0] == "chatgpt" and role[2] == "reason" and len(role) == 4


def test_module_opens_no_socket_and_starts_no_process():
    src = open(os.path.join(HERE, "mgd_chatgpt.py")).read()
    assert not re.search(r"^\s*(import|from)\s+(socket|subprocess|urllib|http|requests|os\s*,\s*subprocess)", src, re.M), "only the injected llm may talk"
    assert not re.search(r"sk-[A-Za-z0-9_-]{16,}|Bearer [A-Za-z0-9]{20,}", src)
    assert "os.system" not in src and "Popen" not in src


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-600:]]
    for d in KEEP:
        shutil.rmtree(d, ignore_errors=True)
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
