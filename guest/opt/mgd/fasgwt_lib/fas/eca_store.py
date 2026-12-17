"""ECA persistence: save/load ECA state to/from SQLite."""
import json, os, sqlite3
from hashlib import sha256 as _sha256


def _sha(data):
    return _sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


class ECAStore:
    def __init__(self, path):
        self.path = path

    def save(self, eca):
        snap = eca.snapshot()
        payload = json.dumps(snap, sort_keys=True)
        expected = _sha(snap)
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600); os.close(fd)
        db = sqlite3.connect(self.path)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE IF NOT EXISTS eca_state (id INTEGER PRIMARY KEY CHECK(id=1), sha TEXT, payload TEXT)")
        db.execute("INSERT OR REPLACE INTO eca_state (id, sha, payload) VALUES (1, ?, ?)", (expected, payload))
        db.commit()
        db.close()

    def load(self, candidates, *, allow=()):
        if not os.path.exists(self.path):
            return None
        try:
            db = sqlite3.connect(self.path)
            row = db.execute("SELECT sha, payload FROM eca_state WHERE id=1").fetchone()
            db.close()
            if row is None:
                return None
            sha_val, payload = row
            snap = json.loads(payload)
            if _sha(snap) != sha_val:
                return None
            from .eca import ECA
            return ECA.restore(snap, candidates, allow=allow)
        except Exception:
            return None