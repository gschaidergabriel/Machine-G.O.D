"""Stage 1 shadow run: propose on a COPY, test, judge, record. There is deliberately no function that writes to the originals."""
import difflib
import json
import os
import shutil
import subprocess
import tempfile

from mg_selfimprove import store
from mg_selfimprove.guard import check_paths, snapshot, verify


def _copy(files, work_root):
    """Copy regular (non-symlink) files into a fresh dir, keeping layout relative to their common parent."""
    real = [f for f in files if os.path.isfile(f) and not os.path.islink(f)]
    base = os.path.commonpath([os.path.dirname(os.path.abspath(f)) for f in real]) if real else ""
    copy_dir = tempfile.mkdtemp(prefix="si-", dir=work_root)
    rels = {}
    for f in real:
        rel = os.path.relpath(os.path.abspath(f), base)
        dst = os.path.join(copy_dir, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(f, dst)
        rels[rel] = f
    return copy_dir, rels


def _diff(rels, copy_dir, patch):
    out = []
    for rel in sorted(set(rels) | set(patch)):
        old = ""
        if rel in rels:
            with open(rels[rel], encoding="utf-8", errors="replace") as fh:
                old = fh.read()
        new = patch.get(rel, old)
        out.extend(difflib.unified_diff(old.splitlines(), new.splitlines(), f"a/{rel}", f"b/{rel}", lineterm=""))
    return "\n".join(out)


def run_shadow(con, task, proposer, verifier, suite_cmd, work_root, max_attempts=3, timeout=120):
    originals = list(task.get("files") or [])
    before = snapshot(originals)
    status, feedback = "unresolved", ""
    for n in range(1, max_attempts + 1):
        copy_dir, rels = _copy(originals, work_root)  # fresh copy per attempt: a bad attempt cannot poison the next
        patch, rc, tail, verdict, accepted = {}, -1, "", {"verdict": "regression", "reason": ""}, 0
        try:
            patch = proposer(task, copy_dir, feedback)
            if not isinstance(patch, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in patch.items()):
                raise TypeError("patch must be dict[str, str]")
            bad = check_paths(list(patch), root=copy_dir)
            if bad:
                verdict["reason"] = f"protected or outside-root paths: {bad}"
            else:
                for rel, content in patch.items():
                    dst = os.path.join(copy_dir, rel)
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    with open(dst, "w", encoding="utf-8") as fh:
                        fh.write(content)
                try:
                    p = subprocess.run(suite_cmd, shell=True, cwd=copy_dir, timeout=timeout, capture_output=True, text=True)
                    rc, tail = p.returncode, (p.stdout + p.stderr)[-600:]
                except subprocess.TimeoutExpired:
                    rc, tail = 124, "timeout"
                verdict = verifier(task, _diff(rels, copy_dir, patch), {"rc": rc, "tail": tail})
                accepted = int(rc == 0 and verdict.get("verdict") == "ok")
        except Exception as exc:  # noqa: BLE001 - proposer/verifier failures are failed attempts, never crashes
            verdict = {"verdict": "regression", "reason": f"{type(exc).__name__}: {exc}"[:300]}
        finally:
            shutil.rmtree(copy_dir, ignore_errors=True)
        store.add_attempt(con, task["id"], n, patch if isinstance(patch, dict) else {}, rc, tail, verdict, accepted)
        if accepted:
            status = "shadow_pass"
            break
        feedback = f"attempt {n}: suite rc={rc}; verifier={verdict.get('reason', '')}; tail={tail[-200:]}"
    if verify(before):
        store.event(con, "original_changed", json.dumps(verify(before)))
        raise RuntimeError("original files changed during shadow run")
    store.set_status(con, task["id"], status)
    return status
