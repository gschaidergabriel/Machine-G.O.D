"""mgd DB bridge switch for unmodified Python scripts: put THIS directory on PYTHONPATH (env, not code) and every interpreter start runs install().
Effect ONLY when MGD_DB_BRIDGE_URL is set: then sqlite3.connect(<unified.db path>) goes through the bridge (sync/mgd_dbclient.py); without the variable this file does
nothing at all (no import of the client, no output). Any other sitecustomize on the path (Ubuntu apport) is chained, not shadowed.
Does not work for `python3 -I` / `-S` (they ignore PYTHONPATH): those scripts need the 2-line stanza from docs/umzug/db.md 3.3.
Switch on for a systemd user unit:  Environment=PYTHONPATH=%h/entityos-mgd/sync/pyhook MGD_DB_BRIDGE_URL=http://127.0.0.1:8871 ...  (see sync/mgd-cutover-umschalten)."""
import importlib.machinery
import importlib.util
import os
import sys


def _chain():
    here = os.path.dirname(os.path.abspath(__file__))
    rest = [p for p in sys.path if os.path.abspath(p or ".") != here]
    spec = importlib.machinery.PathFinder.find_spec("sitecustomize", rest)
    if spec is not None and spec.origin and os.path.abspath(spec.origin) != os.path.abspath(__file__):
        try:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        except Exception:
            pass


def _bridge():
    if not os.environ.get("MGD_DB_BRIDGE_URL"):
        return
    try:
        d = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if d not in sys.path:
            sys.path.append(d)
        import mgd_dbclient
        if mgd_dbclient.install():
            # children started as [sys.executable, "-I", ...] (merke.py, frank3_status.py, vorraum, titan hook ...) must reach the bridge too: point sys.executable at the shim
            shim = os.path.join(d, "pyshim", "python3")
            if os.path.isfile(shim) and sys.executable:
                os.environ.setdefault("MGD_PY_REAL", sys.executable)
                sys.executable = shim
    except Exception as e:  # never break the interpreter; the frozen host DB is read-only, so a missed redirect fails loudly later
        sys.stderr.write("mgd sitecustomize: bridge install failed: %s\n" % type(e).__name__)


_chain()
_bridge()
