import os
import sqlite3
import json
import time
from typing import Optional, List, Dict, Any

def default_path() -> str:
    return os.environ.get("MG_SI_DB") or os.path.expanduser("~/.local/share/machine-god/selfimprove.db")


def connect(path: Optional[str] = None) -> sqlite3.Connection:
    """Own sqlite file (never unified.db). Creates the directory; WAL; busy timeout 2 s."""
    db_path = path or default_path()
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    con = sqlite3.connect(db_path, timeout=2.0)
    con.execute('PRAGMA busy_timeout=2000')
    con.execute('PRAGMA journal_mode=WAL')
    con.execute('''CREATE TABLE IF NOT EXISTS si_task (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts INTEGER, session TEXT, cwd TEXT, files TEXT, tools TEXT,
        outcome TEXT, error_text TEXT, status TEXT DEFAULT 'queued'
    )''')
    con.execute('''CREATE TABLE IF NOT EXISTS si_attempt (
        id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INT, n INT, ts INT,
        patch TEXT, suite_rc INT, suite_tail TEXT, verifier TEXT, accepted INT
    )''')
    con.execute('''CREATE TABLE IF NOT EXISTS si_event (
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts INT, kind TEXT, detail TEXT
    )''')
    con.commit()
    return con

def enqueue(con: sqlite3.Connection, session: str, cwd: str, files: List[str], tools: List[str], outcome: str, error_text: str) -> int:
    ts = int(time.time() * 1000)
    files_json = json.dumps(files)
    tools_json = json.dumps(tools)
    # Dedupe check: same session+files+outcome within 60s
    cur = con.execute('SELECT id FROM si_task WHERE session=? AND files=? AND outcome=? AND ts > ? - 60000', (session, files_json, outcome, ts))
    row = cur.fetchone()
    if row:
        return row[0]
    cur = con.execute('INSERT INTO si_task (ts, session, cwd, files, tools, outcome, error_text) VALUES (?,?,?,?,?,?,?)',
                      (ts, session, cwd, files_json, tools_json, outcome, error_text))
    con.commit()
    return cur.lastrowid

def next_queued(con: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    cur = con.execute("SELECT id, ts, session, cwd, files, tools, outcome, error_text FROM si_task WHERE status = 'queued' ORDER BY ts ASC, id ASC LIMIT 1")
    row = cur.fetchone()
    if row is None:
        return None
    return {
        'id': row[0], 'ts': row[1], 'session': row[2], 'cwd': row[3],
        'files': json.loads(row[4]), 'tools': json.loads(row[5]),
        'outcome': row[6], 'error_text': row[7]
    }

def set_status(con: sqlite3.Connection, id: int, status: str) -> None:
    con.execute('UPDATE si_task SET status=? WHERE id=?', (status, id))
    con.commit()

def add_attempt(con: sqlite3.Connection, task_id: int, n: int, patch: Dict[str, str], suite_rc: int, suite_tail: str, verifier: Dict[str, Any], accepted: int) -> int:
    ts = int(time.time() * 1000)
    patch_json = json.dumps(patch)
    verifier_json = json.dumps(verifier)
    cur = con.execute('INSERT INTO si_attempt (task_id, n, ts, patch, suite_rc, suite_tail, verifier, accepted) VALUES (?,?,?,?,?,?,?,?)',
                      (task_id, n, ts, patch_json, suite_rc, suite_tail, verifier_json, accepted))
    con.commit()
    return cur.lastrowid

def event(con: sqlite3.Connection, kind: str, detail: str) -> None:
    ts = int(time.time() * 1000)
    con.execute('INSERT INTO si_event (ts, kind, detail) VALUES (?,?,?)', (ts, kind, detail))
    con.commit()

def outcomes(con: sqlite3.Connection, limit: int = 500) -> List[str]:
    cur = con.execute('SELECT outcome FROM si_task ORDER BY ts DESC, id DESC LIMIT ?', (limit,))
    return [row[0] for row in cur.fetchall()]

def counts(con: sqlite3.Connection) -> Dict[str, int]:
    cur = con.execute('SELECT status, COUNT(*) FROM si_task GROUP BY status')
    return {row[0]: row[1] for row in cur.fetchall()}
