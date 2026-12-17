import os
import fnmatch
import hashlib
from pathlib import Path

PROTECTED = [
    "*/guard.py", "*/metrics.py", "*/shadow.py", "*/hook_stop.py",
    "*/tests/*", "*/suites/*", "*rollback*", "*/.claude/hooks/*",
    "*binance*", "*retina*", "*geo_guard*", "*vault*", "*.env",
    "*secret*", "*token*", "*key*"
]

def norm(path: str) -> str:
    if '\x00' in path:
        raise ValueError("NUL byte in path")
    return os.path.realpath(os.path.abspath(path))

def is_protected(path: str) -> bool:
    n = norm(path)
    low = n.lower()  # Linux fnmatch is case-sensitive; do not let KEY.py or Retina.py slip through
    return any(fnmatch.fnmatchcase(low, p) for p in PROTECTED)

def check_paths(paths: list[str], root: str = None) -> list[str]:
    """Return the offending paths. With root, relative paths are taken relative to root (not the cwd)."""
    violations = []
    nr = norm(root) if root is not None else None
    for p in paths:
        try:
            q = os.path.join(nr, p) if nr is not None and not os.path.isabs(p) else p
            np = norm(q)
        except ValueError:
            violations.append(p)
            continue
        if nr is None:
            bad = is_protected(np)
        else:
            outside = np != nr and not np.startswith(nr + os.sep)
            # judge the part below root only: the copy dir's own name (e.g. 'test_keys') must not decide
            bad = outside or is_protected("/" + os.path.relpath(np, nr))
        if bad and p not in violations:
            violations.append(p)
    return violations

def snapshot(files: list[str]) -> dict:
    result = {}
    for f in files:
        try:
            with open(f, 'rb') as fh:
                result[f] = hashlib.sha256(fh.read()).hexdigest()
        except (OSError, IOError):
            pass
    return result

def verify(snap: dict) -> list[str]:
    changed = []
    for f, expected in snap.items():
        try:
            with open(f, 'rb') as fh:
                actual = hashlib.sha256(fh.read()).hexdigest()
            if actual != expected:
                changed.append(f)
        except (OSError, IOError):
            changed.append(f)
    return changed
