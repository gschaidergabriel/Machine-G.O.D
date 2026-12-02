"""Read a Claude-Code-style JSONL transcript and summarise one finished task. Never raises."""
import json
import re

EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
TEST_CMD = re.compile(r"(pytest|cargo test|npm test|go test|unittest|make test|check\.sh)")
EMPTY = {"files": [], "tools": [], "outcome": "unknown", "error_text": "", "is_code_task": False}


def _items(obj):
    msg = obj.get("message") if isinstance(obj, dict) else None
    content = msg.get("content") if isinstance(msg, dict) else None
    return [i for i in content if isinstance(i, dict)] if isinstance(content, list) else []


def _text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(i.get("text", "")) for i in content if isinstance(i, dict))
    return ""


def extract(transcript_path: str) -> dict:
    try:
        files, tools, test_ids = [], [], set()
        last_test = None  # tool_use_id of the last test command; its result decides the outcome
        result = {}
        with open(transcript_path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(obj, dict) or obj.get("type") not in ("assistant", "user"):
                    continue
                for it in _items(obj):
                    if it.get("type") == "tool_use" and obj.get("type") == "assistant":
                        name, inp = str(it.get("name", "")), it.get("input") or {}
                        if name and name not in tools:
                            tools.append(name)
                        if name in EDIT_TOOLS and isinstance(inp, dict):
                            fp = inp.get("file_path") or inp.get("path") or inp.get("notebook_path")
                            if fp and fp not in files:
                                files.append(str(fp))
                        if name == "Bash" and isinstance(inp, dict) and TEST_CMD.search(str(inp.get("command", ""))):
                            last_test = it.get("id")
                    elif it.get("type") == "tool_result" and obj.get("type") == "user":
                        result[it.get("tool_use_id")] = (bool(it.get("is_error")), _text(it.get("content")))
        outcome, err = "unknown", ""
        if last_test is not None and last_test in result:
            is_err, text = result[last_test]
            outcome, err = ("fail", text[-400:]) if is_err else ("pass", "")
        return {"files": files, "tools": tools, "outcome": outcome, "error_text": err, "is_code_task": bool(files)}
    except Exception:  # noqa: BLE001
        return dict(EMPTY, files=[], tools=[])
