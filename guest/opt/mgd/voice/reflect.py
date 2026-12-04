import sqlite3
import os
import time

# Module-level cache of last processed timestamp per database
_last_ts = {}

def _ensure_tables(conn):
    """Create tables if they do not exist."""
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS voice_observation (
            ts INTEGER,
            n_people INTEGER,
            mood TEXT,
            valence REAL,
            arousal REAL,
            activity TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS voice_reflection (
            ts INTEGER,
            summary TEXT,
            change TEXT,
            todo TEXT
        )
    """)
    conn.commit()

def run_once(db_path, source, now_s, off_flag=None, min_interval_s=60):
    """
    Run a single observation.
    - db_path: path to sqlite database file
    - source: callable returning dict with keys 'people', 'activity', 'text', 'frame'
    - now_s: current timestamp (int)
    - off_flag: path to off-switch file; if exists, do nothing
    - min_interval_s: minimum seconds between observations
    Returns a row dict or None.
    """
    # Off-switch check
    if off_flag is not None and os.path.exists(off_flag):
        return None

    # Connect and ensure tables exist
    conn = sqlite3.connect(db_path)
    _ensure_tables(conn)
    cur = conn.cursor()

    # Rate limit check
    cur.execute("SELECT MAX(ts) FROM voice_observation")
    row = cur.fetchone()
    last_ts = row[0] if row and row[0] is not None else 0
    if now_s - last_ts < min_interval_s:
        conn.close()
        return None

    # Get observation data
    data = source()
    people = data.get("people", [])
    n_people = len(people)
    if n_people == 0:
        conn.close()
        return None

    # Compute averages
    total_valence = sum(p["valence"] for p in people)
    avg_valence = total_valence / n_people
    avg_arousal = sum(p["arousal"] for p in people) / n_people

    # Derive mood label (short, <=24 chars)
    if avg_valence > 0.0:
        mood = "happy"
    elif avg_valence < 0.0:
        mood = "sad"
    else:
        mood = "neutral"

    # Short activity label (<=40 chars)
    activity = data.get("activity", "")[:40]

    # Insert observation
    cur.execute("""
        INSERT INTO voice_observation (ts, n_people, mood, valence, arousal, activity)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (now_s, n_people, mood, avg_valence, avg_arousal, activity))
    conn.commit()
    conn.close()

    return {
        "ts": now_s,
        "n_people": n_people,
        "mood": mood,
        "valence": avg_valence,
        "arousal": avg_arousal,
        "activity": activity
    }

def reflect_once(db_path, llm, now_s, off_flag=None, min_obs=3):
    """
    Periodic reflection.
    - db_path: path to sqlite database file
    - llm: callable taking a summary string and returning {'change': str, 'todo': str}
    - now_s: current timestamp (int)
    - off_flag: path to off-switch file; if exists, do nothing
    - min_obs: minimum number of new observations required (int)
    Returns a row dict or None.
    """
    # Ensure min_obs is integer
    min_obs = int(min_obs)

    if off_flag is not None and os.path.exists(off_flag):
        return None

    conn = sqlite3.connect(db_path)
    _ensure_tables(conn)
    cur = conn.cursor()

    # Fetch all observation timestamps as integers
    cur.execute("SELECT ts FROM voice_observation ORDER BY ts")
    ts_rows = []
    for r in cur.fetchall():
        ts_val = r[0]
        if ts_val is not None:
            try:
                ts_int = int(ts_val)
                ts_rows.append(ts_int)
            except (ValueError, TypeError):
                # Skip invalid timestamps
                continue
    last_processed = _last_ts.get(db_path, 0)
    new_ts = [ts for ts in ts_rows if ts > last_processed]

    if len(new_ts) < min_obs:
        conn.close()
        return None

    # Get the latest observation data for summary
    latest_ts = max(new_ts)
    cur.execute("""
        SELECT n_people, mood, valence, arousal, activity
        FROM voice_observation
        WHERE ts = ?
    """, (latest_ts,))
    n_people, mood, valence, arousal, activity = cur.fetchone()

    # Build summary from numbers only (≤600 chars)
    summary = f"n_people={n_people} avg_valence={valence:.2f} avg_arousal={arousal:.2f}"
    if len(summary) > 600:
        summary = summary[:600]

    # Run LLM to obtain change and todo
    result = llm(summary)
    change = result.get("change", "")
    todo = result.get("todo", "")

    # Insert reflection row
    cur.execute("""
        INSERT INTO voice_reflection (ts, summary, change, todo)
        VALUES (?, ?, ?, ?)
    """, (now_s, summary, change, todo))
    conn.commit()
    conn.close()

    # Update cache
    _last_ts[db_path] = now_s

    return {
        "ts": now_s,
        "summary": summary,
        "change": change,
        "todo": todo
    }

def latest_context(db_path, n=3):
    """
    Return the latest n observation rows as dicts, newest first.
    Not required for the unit test but useful for live mode.
    """
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("""
        SELECT ts, n_people, mood, valence, arousal, activity
        FROM voice_observation
        ORDER BY ts DESC
        LIMIT ?
    """, (n,))
    rows = cur.fetchall()
    conn.close()
    # Convert to list of dicts
    return [
        {
            "ts": ts,
            "n_people": n_people,
            "mood": mood,
            "valence": valence,
            "arousal": arousal,
            "activity": activity
        }
        for ts, n_people, mood, valence, arousal, activity in rows
    ]