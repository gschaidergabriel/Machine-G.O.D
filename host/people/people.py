"""People management with profiles, links, tasks, and consent (stdlib only, sqlite3)."""
import os
import re
import sqlite3
import time
from contextlib import contextmanager
from typing import Any, Dict, List, Optional, Union


class ConsentError(Exception):
    """Raised when an operation is attempted on a person with revoked consent."""
    pass


class People:
    def __init__(self, db_path: str, flag_path: Optional[str] = None):
        self.db_path = db_path
        self.flag_path = flag_path
        self._init_db()

    def _is_off(self) -> bool:
        return self.flag_path is not None and os.path.exists(self.flag_path)

    @contextmanager
    def _conn(self):
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        try:
            yield con
            con.commit()
        finally:
            con.close()

    def _init_db(self):
        with self._conn() as con:
            con.execute("""
                CREATE TABLE IF NOT EXISTS people (
                    id INTEGER PRIMARY KEY,
                    name TEXT,
                    role TEXT DEFAULT 'guest',
                    consent INTEGER DEFAULT 1,
                    created REAL NOT NULL,
                    last_seen REAL NOT NULL
                )
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS face_links (
                    person_id INTEGER NOT NULL,
                    face_id TEXT NOT NULL,
                    score REAL NOT NULL,
                    PRIMARY KEY (person_id, face_id),
                    FOREIGN KEY (person_id) REFERENCES people(id) ON DELETE CASCADE
                )
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS voice_links (
                    person_id INTEGER NOT NULL,
                    voice_id TEXT NOT NULL,
                    score REAL NOT NULL,
                    PRIMARY KEY (person_id, voice_id),
                    FOREIGN KEY (person_id) REFERENCES people(id) ON DELETE CASCADE
                )
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS jid_links (
                    person_id INTEGER NOT NULL,
                    jid TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    confirmed_by_owner INTEGER DEFAULT 0,
                    PRIMARY KEY (person_id, jid),
                    FOREIGN KEY (person_id) REFERENCES people(id) ON DELETE CASCADE
                )
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS emotions (
                    id INTEGER PRIMARY KEY,
                    person_id INTEGER NOT NULL,
                    source TEXT NOT NULL,
                    label TEXT NOT NULL,
                    valence REAL NOT NULL,
                    arousal REAL NOT NULL,
                    created REAL NOT NULL,
                    FOREIGN KEY (person_id) REFERENCES people(id) ON DELETE CASCADE
                )
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY,
                    person_id INTEGER NOT NULL,
                    channel TEXT NOT NULL,
                    what TEXT NOT NULL,
                    created REAL NOT NULL,
                    FOREIGN KEY (person_id) REFERENCES people(id) ON DELETE CASCADE
                )
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS voice_summaries (
                    id INTEGER PRIMARY KEY,
                    person_id INTEGER NOT NULL,
                    f0_median REAL NOT NULL,
                    f0_range REAL NOT NULL,
                    rate REAL NOT NULL,
                    energy REAL NOT NULL,
                    created REAL NOT NULL,
                    FOREIGN KEY (person_id) REFERENCES people(id) ON DELETE CASCADE
                )
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS reflections (
                    id INTEGER PRIMARY KEY,
                    person_id INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    created REAL NOT NULL,
                    FOREIGN KEY (person_id) REFERENCES people(id) ON DELETE CASCADE
                )
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS merges (
                    id INTEGER PRIMARY KEY,
                    surviving_id INTEGER NOT NULL,
                    merged_id INTEGER NOT NULL,
                    actor TEXT NOT NULL,
                    created REAL NOT NULL,
                    undone INTEGER DEFAULT 0
                )
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS merge_links (
                    merge_id INTEGER NOT NULL,
                    table_name TEXT NOT NULL,
                    column_name TEXT NOT NULL,
                    value TEXT NOT NULL,
                    score REAL,
                    PRIMARY KEY (merge_id, table_name, column_name, value),
                    FOREIGN KEY (merge_id) REFERENCES merges(id) ON DELETE CASCADE
                )
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY,
                    person_id INTEGER NOT NULL,
                    requested_by TEXT NOT NULL,
                    request TEXT NOT NULL,
                    approval TEXT NOT NULL,
                    status TEXT DEFAULT 'open',
                    evidence TEXT,
                    created REAL NOT NULL,
                    approved_by_owner_at REAL,
                    FOREIGN KEY (person_id) REFERENCES people(id) ON DELETE CASCADE
                )
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS guest_keys (
                    channel TEXT NOT NULL,
                    key TEXT NOT NULL,
                    person_id INTEGER NOT NULL,
                    PRIMARY KEY (channel, key),
                    FOREIGN KEY (person_id) REFERENCES people(id) ON DELETE CASCADE
                )
            """)

    def _check_consent(self, pid: int, allow_read: bool = False):
        if allow_read:
            return
        with self._conn() as con:
            row = con.execute("SELECT consent FROM people WHERE id=?", (pid,)).fetchone()
            if not row:
                return
            if row["consent"] == 0:
                raise ConsentError("consent revoked")

    def _now(self) -> float:
        return time.time()

    def ensure_guest(self, channel: str, key: str, name: Optional[str] = None) -> Optional[int]:
        if self._is_off():
            return None
        with self._conn() as con:
            row = con.execute(
                "SELECT person_id FROM guest_keys WHERE channel=? AND key=?",
                (channel, key)
            ).fetchone()
            if row:
                pid = row["person_id"]
                con.execute("UPDATE people SET last_seen=? WHERE id=?", (self._now(), pid))
                return pid
            now = self._now()
            cur = con.execute(
                "INSERT INTO people (name, role, consent, created, last_seen) VALUES (?, 'guest', 1, ?, ?)",
                (name, now, now)
            )
            pid = cur.lastrowid
            con.execute(
                "INSERT INTO guest_keys (channel, key, person_id) VALUES (?, ?, ?)",
                (channel, key, pid)
            )
            con.execute(
                "INSERT INTO jid_links (person_id, jid, actor, confirmed_by_owner) VALUES (?, ?, 'owner', 1)",
                (pid, key)
            )
            return pid

    def get(self, pid: int) -> Optional[Dict[str, Any]]:
        with self._conn() as con:
            row = con.execute("SELECT * FROM people WHERE id=?", (pid,)).fetchone()
            if not row:
                return None
            face_ids = [r["face_id"] for r in con.execute("SELECT face_id FROM face_links WHERE person_id=?", (pid,))]
            voice_ids = [r["voice_id"] for r in con.execute("SELECT voice_id FROM voice_links WHERE person_id=?", (pid,))]
            jids = [r["jid"] for r in con.execute("SELECT jid FROM jid_links WHERE person_id=?", (pid,))]
            return {
                "id": row["id"],
                "name": row["name"],
                "role": row["role"],
                "face_ids": face_ids,
                "voice_ids": voice_ids,
                "jids": jids,
                "consent": bool(row["consent"]),
                "created": row["created"],
                "last_seen": row["last_seen"],
            }

    def link_face(self, pid: int, face_id: str, score: float):
        self._check_consent(pid)
        if score < 0.80:
            raise ValueError("score below threshold")
        with self._conn() as con:
            con.execute(
                "INSERT OR REPLACE INTO face_links (person_id, face_id, score) VALUES (?, ?, ?)",
                (pid, face_id, score)
            )
            con.execute("UPDATE people SET last_seen=? WHERE id=?", (self._now(), pid))

    def link_voice(self, pid: int, voice_id: str, score: float):
        self._check_consent(pid)
        if score < 0.80:
            raise ValueError("score below threshold")
        with self._conn() as con:
            con.execute(
                "INSERT OR REPLACE INTO voice_links (person_id, voice_id, score) VALUES (?, ?, ?)",
                (pid, voice_id, score)
            )
            con.execute("UPDATE people SET last_seen=? WHERE id=?", (self._now(), pid))

    def link_jid(self, pid: int, jid: str, actor: str, confirmed_by_owner: bool = False):
        self._check_consent(pid)
        if actor != "owner" and not confirmed_by_owner:
            raise PermissionError("only owner or confirmed_by_owner")
        with self._conn() as con:
            con.execute(
                "INSERT OR REPLACE INTO jid_links (person_id, jid, actor, confirmed_by_owner) VALUES (?, ?, ?, ?)",
                (pid, jid, actor, 1 if confirmed_by_owner else 0)
            )
            con.execute("UPDATE people SET last_seen=? WHERE id=?", (self._now(), pid))

    def merge(self, a: int, b: int, actor: str) -> int:
        if actor != "owner":
            raise PermissionError("owner only")
        with self._conn() as con:
            # verify both exist
            if not con.execute("SELECT 1 FROM people WHERE id=?", (a,)).fetchone():
                raise ValueError("person a not found")
            if not con.execute("SELECT 1 FROM people WHERE id=?", (b,)).fetchone():
                raise ValueError("person b not found")
            # record links from b before moving
            link_tables = [
                ("face_links", "face_id", True),
                ("voice_links", "voice_id", True),
                ("jid_links", "jid", False),
            ]
            now = self._now()
            cur = con.execute(
                "INSERT INTO merges (surviving_id, merged_id, actor, created) VALUES (?, ?, ?, ?)",
                (a, b, actor, now)
            )
            merge_id = cur.lastrowid
            # store and move links
            for table, col, has_score in link_tables:
                if has_score:
                    rows = con.execute(f"SELECT {col}, score FROM {table} WHERE person_id=?", (b,)).fetchall()
                    for row in rows:
                        val = row[col]
                        score = row["score"]
                        con.execute(
                            "INSERT INTO merge_links (merge_id, table_name, column_name, value, score) VALUES (?, ?, ?, ?, ?)",
                            (merge_id, table, col, val, score)
                        )
                        con.execute(
                            f"INSERT OR REPLACE INTO {table} (person_id, {col}, score) VALUES (?, ?, ?)",
                            (a, val, score)
                        )
                else:
                    rows = con.execute(f"SELECT {col} FROM {table} WHERE person_id=?", (b,)).fetchall()
                    for row in rows:
                        val = row[col]
                        con.execute(
                            "INSERT INTO merge_links (merge_id, table_name, column_name, value) VALUES (?, ?, ?, ?)",
                            (merge_id, table, col, val)
                        )
                        con.execute(
                            f"INSERT OR IGNORE INTO {table} (person_id, {col}) VALUES (?, ?)",
                            (a, val)
                        )
            # move other data (emotions, events, voice_summaries, reflections)
            for table in ("emotions", "events", "voice_summaries", "reflections"):
                con.execute(f"UPDATE {table} SET person_id=? WHERE person_id=?", (a, b))
            # delete merged person
            con.execute("DELETE FROM people WHERE id=?", (b,))
            con.execute("UPDATE people SET last_seen=? WHERE id=?", (now, a))
            return merge_id

    def unmerge(self, merge_id: int, actor: str):
        if actor != "owner":
            raise PermissionError("owner only")
        with self._conn() as con:
            row = con.execute(
                "SELECT surviving_id, merged_id, undone FROM merges WHERE id=?",
                (merge_id,)
            ).fetchone()
            if not row:
                raise ValueError("merge not found")
            if row["undone"]:
                raise ValueError("already undone")
            a, b = row["surviving_id"], row["merged_id"]
            # restore person b (copy basic info from a)
            person_a = con.execute("SELECT name, role, consent, created FROM people WHERE id=?", (a,)).fetchone()
            if not person_a:
                raise ValueError("surviving person gone")
            now = self._now()
            con.execute(
                "INSERT INTO people (id, name, role, consent, created, last_seen) VALUES (?, ?, ?, ?, ?, ?)",
                (b, person_a["name"], person_a["role"], person_a["consent"], person_a["created"], now)
            )
            # restore links from merge_links
            link_rows = con.execute(
                "SELECT table_name, column_name, value, score FROM merge_links WHERE merge_id=?",
                (merge_id,)
            ).fetchall()
            for lr in link_rows:
                if lr["score"] is not None:
                    con.execute(
                        f"INSERT OR REPLACE INTO {lr['table_name']} (person_id, {lr['column_name']}, score) VALUES (?, ?, ?)",
                        (b, lr['value'], lr['score'])
                    )
                else:
                    con.execute(
                        f"INSERT OR IGNORE INTO {lr['table_name']} (person_id, {lr['column_name']}) VALUES (?, ?)",
                        (b, lr['value'])
                    )
                con.execute(
                    f"DELETE FROM {lr['table_name']} WHERE person_id=? AND {lr['column_name']}=?",
                    (a, lr['value'])
                )
            # mark merge as undone
            con.execute("UPDATE merges SET undone=1 WHERE id=?", (merge_id,))
            con.execute("UPDATE people SET last_seen=? WHERE id=?", (now, a))

    def add_emotion(self, pid: int, source: str, label: str, valence: float, arousal: float):
        self._check_consent(pid)
        if source not in ("face", "voice", "text"):
            raise ValueError("invalid source")
        with self._conn() as con:
            con.execute(
                "INSERT INTO emotions (person_id, source, label, valence, arousal, created) VALUES (?, ?, ?, ?, ?, ?)",
                (pid, source, label, valence, arousal, self._now())
            )
            con.execute("UPDATE people SET last_seen=? WHERE id=?", (self._now(), pid))

    def add_event(self, pid: int, channel: str, what: str, **kwargs):
        self._check_consent(pid)
        if "body" in kwargs:
            raise TypeError("body keyword not allowed")
        if len(what) > 160:
            raise ValueError("event too long")
        if "\n" in what:
            raise ValueError("event must be one line")
        with self._conn() as con:
            con.execute(
                "INSERT INTO events (person_id, channel, what, created) VALUES (?, ?, ?, ?)",
                (pid, channel, what, self._now())
            )
            con.execute("UPDATE people SET last_seen=? WHERE id=?", (self._now(), pid))

    def add_voice_summary(self, pid: int, f0_median: float, f0_range: float, rate: float, energy: float):
        self._check_consent(pid)
        with self._conn() as con:
            con.execute(
                "INSERT INTO voice_summaries (person_id, f0_median, f0_range, rate, energy, created) VALUES (?, ?, ?, ?, ?, ?)",
                (pid, f0_median, f0_range, rate, energy, self._now())
            )
            con.execute("UPDATE people SET last_seen=? WHERE id=?", (self._now(), pid))

    def add_reflection(self, pid: int, text: str):
        self._check_consent(pid)
        if len(text) > 600:
            raise ValueError("reflection too long")
        with self._conn() as con:
            con.execute(
                "INSERT INTO reflections (person_id, text, created) VALUES (?, ?, ?)",
                (pid, text, self._now())
            )
            con.execute("UPDATE people SET last_seen=? WHERE id=?", (self._now(), pid))

    def context_for(self, pid: int) -> Dict[str, Any]:
        self._check_consent(pid, allow_read=True)
        with self._conn() as con:
            person = con.execute("SELECT * FROM people WHERE id=?", (pid,)).fetchone()
            if not person:
                return {}
            emotions = con.execute(
                "SELECT source, label, valence, arousal FROM emotions WHERE person_id=? ORDER BY created DESC LIMIT 10",
                (pid,)
            ).fetchall()
            events = con.execute(
                "SELECT channel, what FROM events WHERE person_id=? ORDER BY created DESC LIMIT 10",
                (pid,)
            ).fetchall()
            voice_summaries = con.execute(
                "SELECT f0_median, f0_range, rate, energy FROM voice_summaries WHERE person_id=? ORDER BY created DESC LIMIT 5",
                (pid,)
            ).fetchall()
            reflections = con.execute(
                "SELECT text FROM reflections WHERE person_id=? ORDER BY created DESC LIMIT 5",
                (pid,)
            ).fetchall()
            return {
                "name": person["name"],
                "role": person["role"],
                "emotions": [dict(e) for e in emotions],
                "events": [dict(e) for e in events],
                "voice_summaries": [dict(v) for v in voice_summaries],
                "reflections": [dict(r) for r in reflections],
            }

    def delete(self, pid: int, actor: str):
        if actor != "owner":
            raise PermissionError("owner only")
        with self._conn() as con:
            # clean up merges referencing this person
            merge_rows = con.execute("SELECT id FROM merges WHERE surviving_id=? OR merged_id=?", (pid, pid)).fetchall()
            for mr in merge_rows:
                con.execute("DELETE FROM merge_links WHERE merge_id=?", (mr["id"],))
            con.execute("DELETE FROM merges WHERE surviving_id=? OR merged_id=?", (pid, pid))
            con.execute("DELETE FROM people WHERE id=?", (pid,))

    def revoke_consent(self, pid: int):
        with self._conn() as con:
            con.execute("UPDATE people SET consent=0 WHERE id=?", (pid,))

    def _is_forbidden_task(self, request: str) -> bool:
        request_lower = request.lower()
        forbidden_patterns = [
            r"überweis",
            r"übertrag",
            r"delete all files",
            r"send.*document.*email",
            r"send.*to.*customer",
            r"änder.*systemeinstellung",
            r"change.*system",
            r"system settings",
            r"systemeinstellung",
        ]
        for pattern in forbidden_patterns:
            if re.search(pattern, request_lower):
                return True
        return False

    def add_task(self, pid: int, requested_by: str, request: str) -> Dict[str, Any]:
        self._check_consent(pid)
        now = self._now()
        if requested_by == "owner":
            approval = "owner_order"
        else:
            if self._is_forbidden_task(request):
                approval = "denied"
            else:
                approval = "pending"
        with self._conn() as con:
            cur = con.execute(
                "INSERT INTO tasks (person_id, requested_by, request, approval, status, created) VALUES (?, ?, ?, ?, 'open', ?)",
                (pid, requested_by, request, approval, now)
            )
            task_id = cur.lastrowid
            con.execute("UPDATE people SET last_seen=? WHERE id=?", (now, pid))
            return {"id": task_id, "approval": approval, "status": "open"}

    def approve(self, task_id: int, actor: str):
        if actor != "owner":
            raise PermissionError("owner only")
        with self._conn() as con:
            row = con.execute("SELECT id, approval FROM tasks WHERE id=?", (task_id,)).fetchone()
            if not row:
                raise ValueError("task not found")
            if row["approval"] == "denied":
                raise PermissionError("cannot approve denied task")
            con.execute(
                "UPDATE tasks SET approval='owner_approved', approved_by_owner_at=? WHERE id=?",
                (self._now(), task_id)
            )

    def deny(self, task_id: int, actor: str):
        if actor != "owner":
            raise PermissionError("owner only")
        with self._conn() as con:
            row = con.execute("SELECT id FROM tasks WHERE id=?", (task_id,)).fetchone()
            if not row:
                raise ValueError("task not found")
            con.execute("UPDATE tasks SET approval='denied' WHERE id=?", (task_id,))

    def set_status(self, task_id: int, status: str, evidence: Optional[str] = None):
        if status not in ("open", "done", "failed"):
            raise ValueError("invalid status")
        with self._conn() as con:
            row = con.execute("SELECT approval, status FROM tasks WHERE id=?", (task_id,)).fetchone()
            if not row:
                raise ValueError("task not found")
            if status == "done" and row["approval"] in ("pending", "denied"):
                raise PermissionError("cannot set done on pending or denied task")
            con.execute(
                "UPDATE tasks SET status=?, evidence=? WHERE id=?",
                (status, evidence, task_id)
            )

    def list_tasks(self, pid: int, status: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._conn() as con:
            if status:
                rows = con.execute(
                    "SELECT * FROM tasks WHERE person_id=? AND status=? ORDER BY created",
                    (pid, status)
                ).fetchall()
            else:
                rows = con.execute(
                    "SELECT * FROM tasks WHERE person_id=? ORDER BY created",
                    (pid,)
                ).fetchall()
            return [dict(r) for r in rows]