"""mgd_db_pth: DB-bridge switch for EVERY plain `python3` of the user (also where the PATH has no pyshim and PYTHONPATH has no pyhook, e.g. Desktop sessions, cron, sudo-less
shells). Installed next to mgd_db.pth in the user site (sync/mgd-pth-install); the .pth line `import mgd_db_pth` runs it at interpreter start.
Effect ONLY when MGD_DB_BRIDGE_URL is set: sqlite3.connect(<unified.db path>) then goes through the bridge (sync/mgd_dbclient.py), exactly like sync/pyhook/sitecustomize.py
(same install(), idempotent: both together are fine). Without the variable it imports nothing and prints nothing. It never raises.
Not active for `python3 -I`, `-s`, `-S` (the interpreter then skips the user site): those children are started through sync/pyshim/python3 (sys.executable is pointed there
once the bridge is installed, as pyhook does). Repo location: $MGD_REPO or ~/entityos-mgd."""
import os
import sys


def _install():
    try:
        repo = os.environ.get("MGD_REPO") or os.path.join(os.path.expanduser("~"), "entityos-mgd")
        sync = os.path.join(repo, "sync")
        if not os.path.isfile(os.path.join(sync, "mgd_dbclient.py")):
            return
        if sync not in sys.path:
            sys.path.append(sync)
        import mgd_dbclient
        if mgd_dbclient.install():
            shim = os.path.join(sync, "pyshim", "python3")
            if os.path.isfile(shim) and sys.executable and not sys.executable.endswith("/pyshim/python3"):
                os.environ.setdefault("MGD_PY_REAL", sys.executable)
                sys.executable = shim
    except Exception as e:  # never break the interpreter
        sys.stderr.write("mgd_db_pth: bridge install failed: %s\n" % type(e).__name__)


class _OnSqlite:
    """meta-path finder that fires once, when `sqlite3` is imported for the first time: scripts that never touch sqlite pay nothing (the eager variant costs ~35 ms per start)"""

    def find_spec(self, name, path=None, target=None):
        if name != "sqlite3":
            return None
        try:
            sys.meta_path.remove(self)
            import importlib.util
            spec = importlib.util.find_spec("sqlite3")
            loader = spec.loader
            real = loader.exec_module

            def exec_module(module):
                real(module)
                _install()
            loader.exec_module = exec_module
            return spec
        except Exception:
            return None


def _go():
    if not os.environ.get("MGD_DB_BRIDGE_URL"):
        return
    if "sqlite3" in sys.modules:
        _install()
    else:
        sys.meta_path.insert(0, _OnSqlite())


_go()
