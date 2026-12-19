#!/usr/bin/env python3
"""mgd-gui.py grf_status: one unparsable line in grf_log.jsonl (e.g. half-written while GRF appends) must not hide the last good step."""
import ast, json, os, sys, tempfile, traceback

HERE = os.path.dirname(os.path.abspath(__file__))


def load():
    src = open(os.path.join(HERE, "mgd-gui.py")).read()
    fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "grf_status")
    ns = {"os": os, "json": json, "HOME": "/nonexistent"}
    exec(compile(ast.Module([fn], []), "mgd-gui.py", "exec"), ns)
    return ns["grf_status"]


def test_half_written_line_does_not_hide_last_step():
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "grf_log.jsonl"), "w") as f:
        f.write(json.dumps({"sleep": 1}) + "\n" + json.dumps({"parts": {"a": 1}, "n": 2}) + "\n" + '{"parts": {"a"')
    os.environ["MGD_GRF_STATE"] = d
    out = load()()
    assert out["log_lines"] == 3, out
    assert out["last"] == {"parts": {"a": 1}, "n": 2}, out
    assert out["last_sleep"] == {"sleep": 1}, out


if __name__ == "__main__":
    res, rc = {}, 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); res[name[5:]] = ["PASS", ""]
            except Exception:
                rc = 1; res[name[5:]] = ["FAIL", traceback.format_exc()[-600:]]
    print(json.dumps(res, indent=1)); sys.exit(rc)
