"""Model adapters (free pool via last-resort/llm.py). Before ANY text leaves for a model, secrets and geodata are screened."""
import json
import os
import re
import sys

from mg_selfimprove.guard import is_protected

SECRET = re.compile(r"(api[_-]?key|secret|passw(or)?d|token|bearer)\s*[=:]\s*\S{8,}|-----BEGIN [A-Z ]*PRIVATE|\b(nvapi|sk|gsk|ghp)[-_][A-Za-z0-9]{16,}", re.I)
GEO = re.compile(r"-?\d{1,3}\.\d{3,}\s*[,;/ ]\s*-?\d{1,3}\.\d{3,}|\d{1,3}\s*°\s*\d{1,2}\s*['′’]|\bgeo:-?\d|geodat|\bgps\b|geolocat|latitude|longitude|koordinat|breitengrad|laengengrad|längengrad|\bstandort", re.I)


def screen(files):
    """Return (ok, reason, {path: text}). Protected files, secrets, geodata or unreadable/huge files -> not ok."""
    texts = {}
    base = os.path.commonpath([os.path.dirname(os.path.abspath(f)) for f in files]) if files else ""
    for f in files:
        # judge the path below the common parent only: a project folder called 'keys' or 'tokens' must not decide
        if is_protected("/" + os.path.relpath(os.path.abspath(f), base)):
            return False, f"protected file: {os.path.basename(f)}", {}
        try:
            if os.path.getsize(f) > 40000:
                return False, f"too large: {os.path.basename(f)}", {}
            t = open(f, encoding="utf-8").read()
        except (OSError, UnicodeDecodeError):
            return False, f"unreadable: {os.path.basename(f)}", {}
        if SECRET.search(t) or GEO.search(t):
            return False, f"secret or geodata pattern in {os.path.basename(f)}", {}
        texts[f] = t
    return True, "", texts


def _chat(messages, max_tokens=3000):
    sys.path.insert(0, os.path.expanduser("~/last-resort"))
    import llm  # noqa: PLC0415
    r = llm.chat(messages, max_tokens=max_tokens, temperature=0.2)
    return r[0] if isinstance(r, tuple) else r


def _json_obj(text):
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0)) if m else {}


def make_proposer(texts):
    def proposer(task, copy_dir, feedback):
        base = os.path.commonpath([os.path.dirname(f) for f in texts]) if texts else ""
        files = {os.path.relpath(f, base): t for f, t in texts.items()}
        prompt = ("Improve these files so the same kind of task fails less often (fix real defects only, keep behaviour, keep every public name). "
                  "Answer ONLY with a JSON object {\"relative/path\": \"complete new file content\"} for files you change.\n"
                  f"Last outcome: {task.get('outcome')} {task.get('error_text', '')[:300]}\nFeedback from previous attempt: {feedback}\n\n"
                  + "\n".join(f"### {k}\n{v}" for k, v in files.items()))
        return _json_obj(_chat([{"role": "user", "content": prompt}], 6000))
    return proposer


def verifier(task, diff, suite):
    prompt = ("You are a strict reviewer. Look for regressions: removed behaviour, weakened checks, changed public names, hidden side effects, "
              "anything touching secrets, rules or safety gates. Answer ONLY JSON {\"verdict\":\"ok\"|\"regression\",\"reason\":\"short\"}.\n"
              f"Suite rc={suite['rc']}\nSuite tail:\n{suite['tail'][-300:]}\n\nDiff:\n{diff[:6000]}")
    out = _json_obj(_chat([{"role": "system", "content": "Reviewer. Be sceptical. JSON only."}, {"role": "user", "content": prompt}], 800))
    return out if out.get("verdict") in ("ok", "regression") else {"verdict": "regression", "reason": "unparseable verdict"}
