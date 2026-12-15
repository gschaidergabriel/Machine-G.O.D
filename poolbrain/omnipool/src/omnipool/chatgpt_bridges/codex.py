import os
import json
import re
import shutil
import subprocess
import tempfile
import time
import threading
from pathlib import Path
from typing import Optional, List, Dict, Any, Union
from hashlib import sha256

from ._error import BridgeError


def _state_dir() -> Path:
    base = os.environ.get("OMNIPOOL_CHATGPT_DIR")
    if base:
        return Path(base)
    return Path.home() / ".local" / "share" / "omnipool" / "chatgpt"


def _ensure_state_dir() -> Path:
    state = _state_dir()
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    return state


def enabled() -> bool:
    return (_state_dir() / "ON").exists()


def enable(on: bool) -> dict:
    state = _ensure_state_dir()
    on_file = state / "ON"
    if on:
        on_file.touch(mode=0o600)
    else:
        on_file.unlink(missing_ok=True)
    return status()


def codex_bin() -> Optional[str]:
    bin_path = os.environ.get("CODEX_BIN")
    if bin_path:
        return bin_path
    return shutil.which("codex")


_PRIVACY_PATTERNS = [
    (re.compile(r"sk-[A-Za-z0-9_-]{20,}"), "OpenAI API key"),
    (re.compile(r"gh[pou]_[A-Za-z0-9]{20,}"), "GitHub token"),
    (re.compile(r"nvapi-[A-Za-z0-9_-]{20,}"), "NVIDIA API key"),
    (re.compile(r"AIza[0-9A-Za-z_-]{30,}"), "Google API key"),
    (re.compile(r"xox[bap]-[A-Za-z0-9-]{20,}"), "Slack token"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "Private key"),
    (re.compile(r"(password|passwd|secret|api[_-]?key|token)\s*[:=]\s*\S{6,}", re.IGNORECASE), "Credential"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "Email address"),
]


def privacy_problem(text: str) -> Optional[str]:
    for pattern, name in _PRIVACY_PATTERNS:
        if pattern.search(text):
            return f"privacy refusal: {name} detected"
    return None


def _ledger_path() -> Path:
    return _ensure_state_dir() / "ledger.jsonl"


def _cap() -> int:
    try:
        return int(os.environ.get("OMNIPOOL_CHATGPT_CAP", "100"))
    except ValueError:
        return 100


def calls_today() -> int:
    ledger = _ledger_path()
    if not ledger.exists():
        return 0
    today = time.strftime("%Y-%m-%d")
    count = 0
    with ledger.open("r") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
                if entry.get("ts", "").startswith(today):
                    count += 1
            except json.JSONDecodeError:
                continue
    return count


def _append_ledger(entry: dict) -> None:
    ledger = _ledger_path()
    with ledger.open("a") as f:
        f.write(json.dumps(entry) + "\n")


def status() -> dict:
    last_error = None
    ledger = _ledger_path()
    if ledger.exists():
        with ledger.open("r") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                    if not entry.get("ok", True):
                        last_error = entry.get("error") or entry.get("code")
                except json.JSONDecodeError:
                    continue
    return {
        "enabled": enabled(),
        "codex_found": codex_bin() is not None,
        "calls_today": calls_today(),
        "cap": _cap(),
        "last_error": last_error,
    }


def _flatten_messages(messages: List[Dict[str, Any]], sysprompt: Optional[str] = None) -> str:
    parts = []
    if sysprompt:
        parts.append(f"System: {sysprompt}")
    for msg in messages:
        role = msg.get("role", "user")
        content = msg.get("content", "")
        if isinstance(content, list):
            text_parts = []
            for block in content:
                if isinstance(block, dict) and block.get("type") == "text":
                    text_parts.append(block.get("text", ""))
            content = "\n".join(text_parts)
        parts.append(f"{role.capitalize()}: {content}")
    return "\n".join(parts)


def _build_argv(bin_path: str, model: Optional[str], effort: Optional[str], search: bool) -> List[str]:
    argv = [bin_path]
    if search:
        argv.append("--search")
    argv.extend(["exec", "--skip-git-repo-check", "--ephemeral", "--json", "--sandbox", "read-only"])
    if model:
        argv.extend(["-m", model])
    if effort in ("low", "medium", "high"):
        argv.extend(["-c", f'model_reasoning_effort="{effort}"'])
    argv.append("-")
    return argv


def _sanitize_env() -> dict:
    env = os.environ.copy()
    keys_to_remove = []
    for k in env:
        upper = k.upper()
        if any(x in upper for x in ("KEY", "TOKEN", "SECRET", "PASSWORD")) or upper.endswith("_PAT"):
            keys_to_remove.append(k)
    for k in keys_to_remove:
        env.pop(k, None)
    return env


def _run_codex(argv: List[str], prompt: str, timeout: int) -> "tuple":
    with tempfile.TemporaryDirectory() as tmpdir:
        env = _sanitize_env()
        try:
            result = subprocess.run(
                argv,
                input=prompt.encode("utf-8"),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout,
                cwd=tmpdir,
                env=env,
            )
        except FileNotFoundError:
            return {}, "codex binary not found"
        except subprocess.TimeoutExpired:
            return {}, "codex timeout"
    stdout = result.stdout.decode("utf-8", errors="replace")
    stderr = result.stderr.decode("utf-8", errors="replace")

    if result.returncode != 0:
        return {}, stderr[:300] or f"codex exited with {result.returncode}"

    answer_text = None
    usage = {"input_tokens": 0, "output_tokens": 0}
    for line in stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        etype = event.get("type")
        if etype == "item.completed":
            item = event.get("item", {})
            if item.get("type") == "agent_message":
                answer_text = item.get("text")
        elif etype == "turn.completed":
            u = event.get("usage", {})
            usage["input_tokens"] = u.get("input_tokens", 0)
            usage["output_tokens"] = u.get("output_tokens", 0)
        elif etype in ("error", "turn.failed"):
            msg = event.get("message") or event.get("error", {}).get("message")
            if msg:
                return {}, msg[:300]

    if not answer_text:
        return {}, "empty answer from codex"

    return {
        "id": f"chatcmpl-{int(time.time())}",
        "object": "chat.completion",
        "model": "chatgpt/codex",
        "choices": [{
            "index": 0,
            "message": {"role": "assistant", "content": answer_text},
            "finish_reason": "stop"
        }],
        "usage": {
            "prompt_tokens": usage["input_tokens"],
            "completion_tokens": usage["output_tokens"],
            "total_tokens": usage["input_tokens"] + usage["output_tokens"]
        }
    }, None


def ask(
    messages: List[Dict[str, Any]],
    model: Optional[str] = None,
    effort: Optional[str] = None,
    timeout: int = 300,
    search: bool = False,
    sysprompt: Optional[str] = None,
) -> dict:
    if not enabled():
        raise BridgeError(3, "bridge not enabled")
    bin_path = codex_bin()
    if not bin_path:
        raise BridgeError(2, "codex binary not found")
    if calls_today() >= _cap():
        raise BridgeError(4, "daily cap reached")

    prompt = _flatten_messages(messages, sysprompt)
    privacy = privacy_problem(prompt)
    if privacy:
        _append_ledger({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "ok": False, "code": 5, "ms": 0, "mode": "ask"})
        raise BridgeError(5, privacy)

    argv = _build_argv(bin_path, model, effort, search)
    start = time.time()
    result, error = _run_codex(argv, prompt, timeout)
    elapsed = int((time.time() - start) * 1000)

    if error:
        code = 2 if error == "codex binary not found" else 1
        _append_ledger({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "ok": False, "code": code, "ms": elapsed, "mode": "ask"})
        raise BridgeError(code, error)

    if model:
        result["model"] = f"chatgpt/{model}"
    _append_ledger({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "ok": True, "code": 0, "ms": elapsed, "mode": "ask"})
    return result


def _job_sysprompt(mode: str) -> str:
    if mode == "research":
        return "Provide bullet points with source URL and date. Mark each point UNVERIFIED."
    if mode == "concept":
        return "State the problem, then 2-3 options with trade-offs, then a recommendation."
    return ""


def submit(mode: str, prompt: str) -> str:
    if mode not in ("research", "concept"):
        raise ValueError("mode must be 'research' or 'concept'")
    privacy = privacy_problem(prompt)
    if privacy:
        raise BridgeError(5, privacy)

    job_id = time.strftime("%m%d-%H%M%S-") + sha256((mode + prompt).encode()).hexdigest()[:6]
    job_dir = _ensure_state_dir() / "jobs" / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    meta = {
        "id": job_id,
        "mode": mode,
        "state": "running",
        "t0": time.time(),
        "t1": None,
        "error": None,
    }
    meta_path = job_dir / "meta.json"
    tmp_path = job_dir / "meta.json.tmp"
    with tmp_path.open("w") as f:
        json.dump(meta, f)
    tmp_path.replace(meta_path)

    def run_job():
        try:
            result = ask(
                [{"role": "user", "content": prompt}],
                search=True,
                effort="medium",
                timeout=240,
                sysprompt=_job_sysprompt(mode),
            )
            text = result["choices"][0]["message"]["content"]
            result_path = job_dir / "result.txt"
            with result_path.open("w") as f:
                f.write(text)
            meta["state"] = "done"
            meta["t1"] = time.time()
        except Exception as e:
            meta["state"] = "failed"
            meta["t1"] = time.time()
            meta["error"] = str(e)[:300]
        finally:
            with tmp_path.open("w") as f:
                json.dump(meta, f)
            tmp_path.replace(meta_path)

    threading.Thread(target=run_job, daemon=True).start()
    return job_id


def result(job_id: str) -> dict:
    job_dir = _state_dir() / "jobs" / job_id
    meta_path = job_dir / "meta.json"
    if not meta_path.exists():
        raise BridgeError(1, "job not found")
    with meta_path.open("r") as f:
        meta = json.load(f)
    if meta.get("state") == "done":
        result_path = job_dir / "result.txt"
        if result_path.exists():
            with result_path.open("r") as f:
                meta["text"] = f.read()
    return meta


def jobs(limit: int = 15) -> List[dict]:
    jobs_dir = _state_dir() / "jobs"
    if not jobs_dir.exists():
        return []
    entries = []
    for job_dir in jobs_dir.iterdir():
        if not job_dir.is_dir():
            continue
        meta_path = job_dir / "meta.json"
        if not meta_path.exists():
            continue
        try:
            with meta_path.open("r") as f:
                meta = json.load(f)
            entries.append(meta)
        except json.JSONDecodeError:
            continue
    entries.sort(key=lambda x: x.get("t0", 0), reverse=True)
    return entries[:limit]