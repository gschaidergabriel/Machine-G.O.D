#!/usr/bin/env python3
"""Guest hook pair for GWT: prompt -> /api/gwt/cycle (save candidates; also with none, for the router's signals), stop -> /api/gwt/learn (answer + candidates).
Fail open: any error = empty output, exit 0. Stdlib only, <=120 lines."""
import json, os, re, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

STATE_DIR = Path.home() / ".mgd" / "gwt"
_HOST_RL2 = Path.home() / ".claude" / "star" / "modules" / "rl2" / "rl2.py"   # a guest synced from a full host home carries the real RL2
RL2_DEFAULT = ["python3", str(_HOST_RL2 if _HOST_RL2.exists() else Path(__file__).with_name("mgd_rl2.py")), "q"]   # else the guest's own small retrieval
SID_RE = re.compile(r"[^A-Za-z0-9_-]")


def _sanitize_sid(sid: str) -> str:
    return SID_RE.sub("_", sid or "default")


def _state_file(state_dir: str, sid: str) -> Path:
    return Path(state_dir) / f"{_sanitize_sid(sid)}.json"


def parse_rl2(text: str) -> list:
    """Extract PASS lines from RL2 output as retrieval candidates."""
    cands = []
    for line in text.splitlines():
        m = re.match(r"PASS\s+#(\d+)\b[^|]*\|\s*(.*)", line)  # any kind (paket/thema/inv/law/...); payload = text after the first " | "
        if m:
            payload = re.sub(r"\s*\|\s*\[[^\]]*\]\s*$", "", m.group(2)).strip()  # drop the trailing tag list
            if payload:
                cands.append({"id": "rl2:" + m.group(1), "source": "rl2", "producer": "retrieval", "payload": payload})
    return cands


def last_answer(transcript_path: str) -> str:
    """Return text content of the last assistant message in JSONL transcript."""
    try:
        with open(transcript_path) as f:
            last = ""
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                    if msg.get("type") == "assistant":
                        content = msg.get("message", {}).get("content", [])
                        if isinstance(content, list):
                            for block in content:
                                if block.get("type") == "text":
                                    last = block.get("text", "")
                except json.JSONDecodeError:
                    continue
            return last
    except Exception:
        return ""


def save_pending(state_dir: str, sid: str, prompt: str, cands: list) -> None:
    Path(state_dir).mkdir(parents=True, exist_ok=True)
    data = {"prompt": prompt, "cands": cands}
    _state_file(state_dir, sid).write_text(json.dumps(data))


def load_pending(state_dir: str, sid: str, pop: bool = True):
    path = _state_file(state_dir, sid)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text())
        if pop:
            path.unlink(missing_ok=True)
        return data
    except Exception:
        if pop:
            path.unlink(missing_ok=True)
        return None


def run_rl2(prompt: str, cmd: list = None, timeout: int = 6) -> str:
    if cmd is None:
        cmd = RL2_DEFAULT + [prompt]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return res.stdout
    except Exception:
        return ""


def _post(url: str, body: dict, timeout: int = 3) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "X-MGD": "1"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def _prompt_cycle(base_url: str, body: dict, state_dir: str) -> dict:
    """ONE evaluation per prompt. Armed (gwt-vorstufe/ON): /api/gwt/auswertung = LAGE (Okulus) + DENKEN (pre-stage) + SIGNALE; it is a model call, so it gets what is left of the hook's own timeout
    (the harness kills the hook at that limit: read from settings.json, 10 s by default) minus room for the plain cycle; after a timeout the next prompts skip it (circuit breaker).
    Anything wrong falls back to the plain /api/gwt/cycle (router signals + retrieval); never blocks the turn. First arming in the guest: mgd_vorstufen_arm.auto_arm."""
    home = Path.home()
    try:
        import mgd_vorstufen_arm as AR
        if AR.in_guest():
            AR.auto_arm(home, base_url, _post)
        if (home / ".machine-god" / "gwt-vorstufe" / "ON").exists():
            br, t0 = AR.Breaker(state_dir), time.time()
            if not br.blocked():
                budget = AR.hook_budget_s(home)
                try:
                    resp = _post(f"{base_url}/api/gwt/auswertung", body, timeout=max(2.5, budget - 4.5))
                    br.fast()
                    return resp
                except Exception as e:
                    if "timed out" in str(e) or isinstance(e, TimeoutError):
                        br.slow()
                    return _post(f"{base_url}/api/gwt/cycle", body, timeout=max(1, min(3, budget - 1 - (time.time() - t0))))
    except ImportError:
        pass
    return _post(f"{base_url}/api/gwt/cycle", body)


def run(mode: str, event: dict, base_url: str, state_dir: str, rl2fn) -> str:
    """Main hook entry. mode in {prompt, stop}. Returns stdout string (JSON for active injection, empty otherwise)."""
    try:
        sid = _sanitize_sid(event.get("session_id", "default"))
        if mode == "prompt":
            prompt = (event.get("prompt") or "").strip()
            if not prompt:
                return ""
            out = rl2fn(prompt)
            cands = parse_rl2(out)   # may be empty (a guest without the RL2 search): the cycle still runs, so the router's signals compete and alarms reach the model
            save_pending(state_dir, sid, prompt, cands)
            body = {"prompt": prompt, "cands": cands, "collect": True}
            resp = _prompt_cycle(base_url, body, state_dir)
            if resp.get("mode") == "active" and resp.get("injected") and resp.get("line"):
                return json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": resp["line"]}})
            return ""
        elif mode == "stop":
            pend = load_pending(state_dir, sid, pop=True)
            if not pend:
                return ""
            transcript_path = event.get("transcript_path", "")
            answer = last_answer(transcript_path)
            if not answer:
                return ""
            body = {"prompt": pend["prompt"], "answer": answer, "cands": pend["cands"]}
            _post(f"{base_url}/api/gwt/learn", body)
            return ""
        return ""
    except Exception:
        return ""


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] not in ("prompt", "stop"):
        return 0
    mode = sys.argv[1]
    try:
        event = json.load(sys.stdin)
    except Exception:
        event = {}
    base_url = os.environ.get("MGD_GUI_URL", "http://127.0.0.1:8851")
    state_dir = os.environ.get("MGD_GWT_STATE", str(STATE_DIR))
    out = run(mode, event, base_url, state_dir, run_rl2)
    if out:
        sys.stdout.write(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())