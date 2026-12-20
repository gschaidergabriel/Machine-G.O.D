"""Stream visibility + expectation ledger for the ECA organ (shadow only, no authority).
stream_line(): one sanitized, aged line from the live ECA store, or an explicit 'unknown'.
Ledger: an event binds to an own expectation; open expectations persist across turns and steer choose();
closing needs evidence; each choice records the stream sha it was based on (workspace -> decision -> state)."""
import hashlib, json, os, sqlite3, time

STORE = os.path.expanduser("~/.local/share/machine-god/fas-eca.sqlite")


def stream_line(db=STORE, now=None, max_age=120):
    now = now or time.time()
    try:
        c = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=1)
        sha, payload = c.execute("select sha,payload from eca_state where id=1").fetchone()
        s = json.loads(payload)
        age = int(now - max(os.stat(db).st_mtime, os.stat(db + "-wal").st_mtime if os.path.exists(db + "-wal") else 0))
        r = (s.get("receipts") or [{}])[-1]
        rt = s.get("retry")
        txt = (f"ECA stream (shadow, variant {s.get('variant')}): step {s['n']}, A={r.get('A')}, armed={'yes' if s.get('armed') else 'no'}, "
               f"last fire winner={r.get('winner')}, retry={'none' if not rt or rt.get('due') is None else rt}, store age {age}s, state sha {sha[:8]}")
        if age > max_age:
            txt += f" -- STALE (> {max_age}s)"
        return txt
    except Exception as e:  # missing, locked or unreadable: say so, never invent
        return f"ECA stream unknown for this turn ({type(e).__name__})"


class Ledger:
    def __init__(self, path):
        self.c = sqlite3.connect(path)
        self.c.executescript("""create table if not exists expect(id integer primary key, text text, check_cmd text, opened real, closed real, evidence text);
        create table if not exists choice(id integer primary key, asked text, picked text, expect_id integer, stream_sha text, at real);""")

    def open(self, text, check_cmd):
        cur = self.c.execute("insert into expect(text,check_cmd,opened) values(?,?,?)", (text, check_cmd, time.time()))
        self.c.commit(); return cur.lastrowid

    def close(self, eid, evidence):
        if not evidence or not evidence.strip():
            raise ValueError("closing an expectation needs evidence")
        self.c.execute("update expect set closed=?, evidence=? where id=? and closed is null", (time.time(), evidence, eid)); self.c.commit()

    def choose(self, asked, default, stream_sha=None):
        row = self.c.execute("select id, check_cmd from expect where closed is null order by opened, id limit 1").fetchone()
        picked, eid = (row[1], row[0]) if row else (default, None)
        self.c.execute("insert into choice(asked,picked,expect_id,stream_sha,at) values(?,?,?,?,?)", (asked, picked, eid, stream_sha, time.time()))
        self.c.commit(); return picked, eid

    def why(self, picked_id):
        return self.c.execute("select c.picked, e.text, e.closed is not null, e.evidence, c.stream_sha from choice c left join expect e on e.id=c.expect_id where c.id=?", (picked_id,)).fetchone()
