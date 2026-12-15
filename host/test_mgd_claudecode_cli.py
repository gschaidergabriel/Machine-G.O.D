#!/usr/bin/env python3
"""Acceptance for the paid route over the logged-in `claude` CLI (Gabriel 2026-12-15: no API key, "das machen wir alles ueber die cli").
Written before the code; never edited to pass. A fake `claude` on PATH stands in for the CLI.
paid_cli(path, body) -> (status, body_dict): runs `claude -p --output-format json` with the conversation on stdin, no key in its env,
hooks and tools off; returns an Anthropic message for /v1/messages and an OpenAI completion for /v1/chat/completions; raises when the CLI fails."""
import json, os, stat, sys, tempfile, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_claudecode_relay as R  # noqa: E402


def fake(result, is_error=False):
    d = tempfile.mkdtemp()
    log = os.path.join(d, "log")
    p = os.path.join(d, "claude")
    open(p, "w").write("#!/bin/sh\n{ echo \"ARGS $*\"; env | grep -c '^ANTHROPIC_API_KEY=' ; cat; } > %s\necho '%s'\n" % (log, json.dumps({"is_error": is_error, "result": result})))
    os.chmod(p, 0o755)
    os.environ["PATH"] = d + os.pathsep + os.environ["PATH"]
    os.environ["ANTHROPIC_API_KEY"] = "must-not-reach-the-cli"
    return log


def msg(**kw):
    return dict({"model": "claudecode-intelligence", "max_tokens": 50, "system": "be brief", "messages": [{"role": "user", "content": "fix it"}]}, **kw)


def test_messages_shape_and_prompt_on_stdin():
    log = fake("done")
    st, body = R.paid_cli("/v1/messages", msg())
    assert st == 200 and body["content"][0]["text"] == "done", body
    seen = open(log).read()
    assert "-p" in seen and "--output-format json" in seen and "fix it" in seen and "be brief" in seen, seen
    assert seen.splitlines()[1] == "0", "ANTHROPIC_API_KEY must not reach the CLI"


def test_openai_shape_for_chat_completions():
    fake("ok")
    st, body = R.paid_cli("/v1/chat/completions", {"model": "claudecode-auto", "messages": [{"role": "user", "content": [{"type": "text", "text": "hi"}]}]})
    assert st == 200 and body["choices"][0]["message"]["content"] == "ok", body


def test_cli_error_raises():
    fake("Failed to authenticate", is_error=True)
    try:
        R.paid_cli("/v1/messages", msg()); raised = False
    except Exception:
        raised = True
    assert raised


def test_main_uses_the_cli_route():
    assert "paid_cli" in open(os.path.join(HERE, "mgd_claudecode_relay.py")).read().split("def main")[1]


if __name__ == "__main__":
    res, rc = {}, 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); res[name[5:]] = ["PASS", ""]
            except Exception:
                rc = 1; res[name[5:]] = ["FAIL", traceback.format_exc()[-400:]]
    print(json.dumps(res, indent=1)); print("CLAUDECODE_CLI_OK" if rc == 0 else "CLAUDECODE_CLI_FAIL"); sys.exit(rc)
