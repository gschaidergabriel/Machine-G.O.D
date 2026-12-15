"""SmallH entity layer for API-OMNI-BRAIN: observes, models, regulates, learns.
Never sees or touches keys. No model/LLM calls anywhere.

Stdlib only: hashlib, json, random, sqlite3, threading, time.
Standalone: do NOT import anything from ~/.claude.

MIT License, github.com/gschaidergabriel/smallH for the `clay_` id scheme.
"""
import hashlib
import json
import random
import sqlite3
import threading
import time

TMIN = 20
TMAX = 180
CANARY_SHARE = 0.05
MIN_OBS_CANARY = 20

FRAMES = {
    "code": [
        "Reply with the code only, inside one ```python fenced block, no explanation.",
        "You are a code generator. Output exactly one ```python block containing a complete runnable definition and nothing else."
    ],
    "json": [
        "Output a single valid JSON object only. No markdown fence, no text before or after.",
        "Respond with raw JSON (RFC 8259) only; the first character must be { and the last must be }."
    ],
    "de": [
        "Antworte ausschließlich auf Deutsch, in vollständigen Sätzen, ohne Aufzählung.",
        "Answer strictly in German (Deutsch), plain prose, no lists, no English words."
    ],
    "reason": [
        "Work it out silently step by step, then output only the final answer on one line.",
        "Think carefully about the ordering of all names first; then answer with just the name."
    ],
    "long": [
        "Read the whole text carefully, including the middle part; answer with the exact requested value only.",
        "Search the entire text for the requested item before answering; output only that value."
    ],
}


def mint():
    """Generate clay_ id: 10 chars big-endian time (ms) in Crockford base32 + 16 random chars."""
    # Crockford base32 alphabet (no I, L, O to avoid confusion)
    alphabet = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
    
    # Current time in milliseconds since epoch
    ms = int(time.time() * 1000)
    
    # Convert to big-endian base32 (10 chars)
    time_part = []
    for _ in range(10):
        ms, r = divmod(ms, 32)
        time_part.append(alphabet[r])
    time_part.reverse()
    time_str = ''.join(time_part)
    
    # 16 random chars
    random_part = ''.join(random.SystemRandom().choice(alphabet) for _ in range(16))
    
    return "clay_" + time_str + random_part


def cfg_hash(cfg):
    """First 12 hex chars of sha256 of json.dumps(cfg, sort_keys=True)."""
    data = json.dumps(cfg, sort_keys=True)
    return hashlib.sha256(data.encode()).hexdigest()[:12]


def init(c):
    """Create tables if not exist."""
    c.execute("""
    CREATE TABLE IF NOT EXISTS ent(
        id TEXT PRIMARY KEY,
        parent TEXT,
        root TEXT,
        kind TEXT,
        provider TEXT,
        model TEXT,
        gen INT,
        cfg TEXT,
        cfg_hash TEXT,
        state TEXT CHECK(state IN ('aktiv', 'kanarie', 'zurueck', 'abgeloest')),
        born REAL,
        note TEXT
    )
    """)
    c.execute("CREATE INDEX IF NOT EXISTS idx_ent_provider_model_state ON ent(provider, model, state)")
    
    c.execute("""
    CREATE TABLE IF NOT EXISTS ent_obs(
        ts REAL,
        ent TEXT,
        klasse TEXT,
        ok INT,
        lat REAL,
        status INT,
        timeout INT,
        PRIMARY KEY(ts, ent, klasse)
    )
    """)
    c.execute("CREATE INDEX IF NOT EXISTS idx_ent_obs_ent_ts ON ent_obs(ent, ts)")
    
    c.execute("""
    CREATE TABLE IF NOT EXISTS ent_log(
        ts REAL,
        ent TEXT,
        art TEXT,
        text TEXT
    )
    """)
    
    c.execute("""
    CREATE TABLE IF NOT EXISTS ent_kal(
        ts REAL,
        ent TEXT,
        klasse TEXT,
        frame_idx INT,
        passes INT,
        tries INT
    )
    """)
    c.commit()


def holen(c, p, m):
    """Get or create active entity for (provider, model)."""
    try:
        init(c)
        
        # Check for existing active entity
        r = c.execute("""
        SELECT id, parent, root, kind, provider, model, gen, cfg, cfg_hash, state, born, note
        FROM ent WHERE provider=? AND model=? AND state='aktiv'
        """, (p, m)).fetchone()
        
        if r:
            return {
                'id': r[0], 'parent': r[1], 'root': r[2], 'kind': r[3],
                'provider': r[4], 'model': r[5], 'gen': r[6],
                'cfg': json.loads(r[7]), 'hash': r[8], 'state': r[9],
                'born': r[10], 'note': r[11]
            }
        
        # Create new entity
        ent_id = mint()
        cfg = {"timeout": 120}
        cfg_h = cfg_hash(cfg)
        
        c.execute("""
        INSERT INTO ent(id, parent, root, kind, provider, model, gen, cfg, cfg_hash, state, born, note)
        VALUES(?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (ent_id, ent_id, "origin", p, m, 1, json.dumps(cfg), cfg_h, "aktiv", time.time(), "ORIGIN"))
        
        c.execute("INSERT INTO ent_log(ts, ent, art, text) VALUES(?, ?, ?, ?)",
                  (time.time(), ent_id, "ENTITY_BIRTH", f"origin entity {p}/{m}"))
        c.commit()
        
        return {
            'id': ent_id, 'parent': None, 'root': ent_id, 'kind': "origin",
            'provider': p, 'model': m, 'gen': 1,
            'cfg': cfg, 'hash': cfg_h, 'state': "aktiv", 'born': time.time(), 'note': "ORIGIN"
        }
    except Exception:
        # Return safe default on any exception
        return {'id': None, 'parent': None, 'root': None, 'kind': None, 'provider': p, 'model': m, 'gen': 0,
                'cfg': {"timeout": 120}, 'hash': None, 'state': None, 'born': None, 'note': None}


def waehle(c, p, m, rnd=random.random):
    """Choose entity: return (entity_id, cfg). Prefer active, sometimes canary."""
    try:
        init(c)
        
        # Get active entity
        r = c.execute("""
        SELECT id, cfg FROM ent WHERE provider=? AND model=? AND state='aktiv'
        """, (p, m)).fetchone()
        
        if not r:                                        # first contact: ORIGIN birth, never fall back to a short timeout
            e = holen(c, p, m)
            _thread_local.entity = (p, m, e["id"])
            return e["id"], e["cfg"]
        
        entity_id, cfg_json = r
        cfg = json.loads(cfg_json)
        
        # Check for canary
        canary_r = c.execute("""
        SELECT id, cfg FROM ent WHERE provider=? AND model=? AND state='kanarie' AND parent=?
        """, (p, m, entity_id)).fetchone()
        
        if canary_r and rnd() < CANARY_SHARE:
            canary_id, canary_cfg_json = canary_r
            canary_cfg = json.loads(canary_cfg_json)
            # Store in thread-local for beobachte
            _thread_local.entity = (p, m, canary_id)
            return canary_id, canary_cfg
        
        # Store in thread-local for beobachte
        _thread_local.entity = (p, m, entity_id)
        return entity_id, cfg
    except Exception:
        return None, {"timeout": 120}


def timeout_fuer(c, p, m, stream):
    """Get timeout: 60 for stream, else clamp(cfg["timeout"], TMIN, TMAX)."""
    try:
        entity_id, cfg = waehle(c, p, m)
        if entity_id is None:
            return 60 if stream else 120
        
        timeout = cfg["timeout"]
        if stream:
            return 60
        return max(TMIN, min(TMAX, timeout))
    except Exception:
        return 60 if stream else 120


# Thread-local storage for beobachte
_thread_local = threading.local()


def beobachte(c, p, m, klasse, ok, lat, status=200):
    """Record observation if thread-local entity matches (p, m)."""
    try:
        init(c)
        
        # Check if we have a matching entity in thread-local
        if not hasattr(_thread_local, 'entity'):
            return
        
        tp, tm, entity_id = _thread_local.entity
        if tp != p or tm != m:
            return
        
        # Get entity's timeout for threshold calculation
        r = c.execute("SELECT cfg FROM ent WHERE id=?", (entity_id,)).fetchone()
        if not r:
            return
        
        cfg = json.loads(r[0])
        timeout_threshold = 0.9 * cfg["timeout"]
        
        # Determine if timeout should be recorded
        record_timeout = (not ok and (status in (0, 408, 504) or lat >= timeout_threshold))
        timeout_val = 1 if record_timeout else 0
        
        # Insert observation (replace if exists for same ts, ent, klasse)
        c.execute("""
        INSERT OR REPLACE INTO ent_obs(ts, ent, klasse, ok, lat, status, timeout)
        VALUES(?, ?, ?, ?, ?, ?, ?)
        """, (time.time(), entity_id, klasse, 1 if ok else 0, lat, status, timeout_val))
        
        # Clear thread-local
        del _thread_local.entity
        c.commit()
    except Exception:
        # Never raises
        pass


def rahmen_fuer(c, p, m, klasse):
    """Get the active entity's frame for the given class. Returns frame text or empty string."""
    try:
        ent = holen(c, p, m)
        frames_cfg = ent.get("cfg", {}).get("frames", {})
        idx = frames_cfg.get(klasse)
        if idx is not None and klasse in FRAMES and isinstance(idx, int) and 0 <= idx < len(FRAMES[klasse]):
            return FRAMES[klasse][idx]
    except Exception:
        pass
    return ""


def mit_rahmen(prompt, frame):
    """Prepend frame to prompt with double newline separator if frame is not empty."""
    if frame:
        return frame + "\n\n" + prompt
    return prompt


def rahme_body(body, frame):
    """Return a NEW dict copy of an OpenAI-style chat body with frame as system message."""
    if not frame:
        return body
    
    new_body = dict(body)
    messages = body.get("messages", [])
    if not messages:
        new_body["messages"] = [{"role": "system", "content": frame}]
        return new_body
    
    new_messages = [dict(msg) for msg in messages]
    first = new_messages[0]
    if first.get("role") == "system" and isinstance(first.get("content"), str):
        first["content"] = first["content"] + "\n\n" + frame
    else:
        new_messages.insert(0, {"role": "system", "content": frame})
    new_body["messages"] = new_messages
    return new_body


def kalibriere(c, p, m, klasse, runner, now=None):
    """Calibrate a frame for the active entity. Returns dict with adopted info or None."""
    if now is None:
        now = time.time()
    
    try:
        init(c)
        
        # Precondition: klasse in FRAMES
        if klasse not in FRAMES:
            return None
        
        # Get active entity
        ent = holen(c, p, m)
        ent_id = ent.get("id")
        if not ent_id:
            return None
        
        # Precondition: active entity has no frame for this klasse yet
        frames_cfg = ent.get("cfg", {}).get("frames", {})
        if klasse in frames_cfg:
            return None
        
        # Precondition: sonde table has exactly last 3 rows for (p,m,klasse) with >=2 ok=0
        sonde_rows = c.execute("""
            SELECT ok FROM sonde 
            WHERE provider=? AND model=? AND klasse=?
            ORDER BY ts DESC LIMIT 3
        """, (p, m, klasse)).fetchall()
        
        if len(sonde_rows) != 3:
            return None
        
        ok_count = sum(1 for (ok,) in sonde_rows if ok == 0)
        if ok_count < 2:
            return None
        
        # Precondition: no ent_kal row for (this entity, klasse) newer than now-86400
        recent_kal = c.execute("""
            SELECT 1 FROM ent_kal 
            WHERE ent=? AND klasse=? AND ts>=?
        """, (ent_id, klasse, now - 86400)).fetchone()
        if recent_kal:
            return None
        
        # Precondition: fork budget not exhausted (max 2 forks in last 24h)
        recent_forks = c.execute("""
            SELECT COUNT(*) FROM ent 
            WHERE provider=? AND model=? AND note LIKE 'FORK%' AND born>=?
        """, (p, m, now - 24*3600)).fetchone()[0]
        if recent_forks >= 2:
            return None
        
        # Try at most 2 variants in order
        for idx in range(min(2, len(FRAMES[klasse]))):
            frame_text = FRAMES[klasse][idx]
            passes = 0
            tries = 0
            
            for _ in range(2):
                tries += 1
                try:
                    if runner(frame_text):
                        passes += 1
                except Exception:
                    pass  # Exception counts as False
            
            # Insert ent_kal row
            c.execute("""
                INSERT INTO ent_kal(ts, ent, klasse, frame_idx, passes, tries)
                VALUES(?, ?, ?, ?, ?, ?)
            """, (now, ent_id, klasse, idx, passes, tries))
            
            if passes == 2:
                # Adopt this variant: fork new child entity
                child_id = mint()
                parent_id = ent_id
                root_id = ent.get("root") or ent_id
                gen = ent.get("gen", 1) + 1
                
                new_cfg = dict(ent.get("cfg", {}))
                if "frames" not in new_cfg:
                    new_cfg["frames"] = {}
                new_cfg["frames"][klasse] = idx
                new_cfg_hash = cfg_hash(new_cfg)
                
                c.execute("""
                    INSERT INTO ent(id, parent, root, kind, provider, model, gen, cfg, cfg_hash, state, born, note)
                    VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (child_id, parent_id, root_id, "frame", p, m, gen, 
                      json.dumps(new_cfg), new_cfg_hash, "aktiv", now,
                      f"FORK frame {klasse}={idx} (calibration 2/2)"))
                
                # Parent becomes abgeloest
                c.execute("UPDATE ent SET state='abgeloest' WHERE id=?", (parent_id,))
                
                # Log
                c.execute("INSERT INTO ent_log(ts, ent, art, text) VALUES(?, ?, ?, ?)",
                          (now, child_id, "ENTITY_BIRTH", f"frame fork {p}/{m} {klasse}={idx}"))
                
                c.commit()
                return {"adopted": idx, "id": child_id}
        
        c.commit()
        return None
    except Exception:
        return None


def ueberwache(c, p, m, klasse, ok):
    """Monitor frame performance after a class probe. Returns True if rollback happened."""
    if ok:
        return False
    
    try:
        init(c)
        
        # Get active entity
        ent = holen(c, p, m)
        ent_id = ent.get("id")
        if not ent_id:
            return False
        
        # Check if active entity has a parent
        parent_id = ent.get("parent")
        if not parent_id:
            return False
        
        # Check if cfg.frames has this klasse
        frames_cfg = ent.get("cfg", {}).get("frames", {})
        if klasse not in frames_cfg:
            return False
        
        # Check last 2 sonde rows for (p,m,klasse) are both ok=0
        sonde_rows = c.execute("""
            SELECT ok FROM sonde 
            WHERE provider=? AND model=? AND klasse=?
            ORDER BY ts DESC LIMIT 2
        """, (p, m, klasse)).fetchall()
        
        if len(sonde_rows) != 2:
            return False
        
        if sonde_rows[0][0] == 0 and sonde_rows[1][0] == 0:
            # Rollback: active entity state 'zurueck', parent state 'aktiv'
            c.execute("UPDATE ent SET state='zurueck' WHERE id=?", (ent_id,))
            c.execute("UPDATE ent SET state='aktiv' WHERE id=?", (parent_id,))
            c.execute("INSERT INTO ent_log(ts, ent, art, text) VALUES(?, ?, ?, ?)",
                      (time.time(), ent_id, "ROLLBACK", f"frame {klasse} failed twice in re-probe"))
            c.commit()
            return True
        
        return False
    except Exception:
        return False


def stats(c, ent_id, since=0.0):
    """Calculate stats for entity since timestamp."""
    try:
        init(c)
        
        r = c.execute("""
        SELECT 
            COUNT(*) as n,
            SUM(ok) as success_sum,
            SUM(timeout) as timeout_sum,
            AVG(lat) as avg_lat
        FROM ent_obs 
        WHERE ent=? AND ts>=?
        """, (ent_id, since)).fetchone()
        
        if not r or r[0] == 0:
            return {'n': 0, 'success': None, 'lat': None, 'timeout_rate': None}
        
        n = r[0]
        success_sum = r[1] or 0
        timeout_sum = r[2] or 0
        avg_lat = r[3] or 0
        
        return {
            'n': n,
            'success': success_sum / n if n > 0 else None,
            'lat': avg_lat,
            'timeout_rate': timeout_sum / n if n > 0 else None
        }
    except Exception:
        return {'n': 0, 'success': None, 'lat': None, 'timeout_rate': None}


def puls(c, now=None):
    """Regulation pass: canary promotion/rollback, forking, memory curation."""
    if now is None:
        now = time.time()
    
    actions = []
    
    try:
        init(c)
        
        # Step 1: Canary promotion/rollback
        canaries = c.execute("""
        SELECT c.id, c.born, c.parent, p.born as parent_born
        FROM ent c JOIN ent p ON c.parent = p.id 
        WHERE c.state='kanarie' AND c.parent IS NOT NULL
        """).fetchall()
        
        for canary_id, canary_born, parent_id, parent_born in canaries:
            s_c = stats(c, canary_id, since=canary_born)
            s_p = stats(c, parent_id, since=max(0, parent_born - 7*24*3600))
            
            if s_c['n'] < MIN_OBS_CANARY:
                if now - canary_born > 3*24*3600:
                    c.execute("UPDATE ent SET state='zurueck' WHERE id=?", (canary_id,))
                    c.execute("INSERT INTO ent_log(ts, ent, art, text) VALUES(?, ?, ?, ?)",
                              (now, canary_id, "ROLLBACK", "canary too few observations"))
                    actions.append(("rollback", canary_id))
                continue
            
            # Treat None as 0 for comparison
            s_c_success = s_c['success'] or 0
            s_p_success = s_p['success'] or 0
            s_c_timeout = s_c['timeout_rate'] or 0
            s_p_timeout = s_p['timeout_rate'] or 0
            
            worse = (s_c_success < s_p_success - 0.02) or (s_c_timeout > s_p_timeout + 0.02)
            better = (s_c_timeout < s_p_timeout) or (s_c_success > s_p_success)
            
            if worse or not better:
                # Rollback
                c.execute("UPDATE ent SET state='zurueck' WHERE id=?", (canary_id,))
                c.execute("INSERT INTO ent_log(ts, ent, art, text) VALUES(?, ?, ?, ?)",
                          (now, canary_id, "ROLLBACK", "canary performance worse"))
                actions.append(("rollback", canary_id))
            else:
                # Promote
                c.execute("UPDATE ent SET state='abgeloest' WHERE id=?", (parent_id,))
                c.execute("UPDATE ent SET state='aktiv' WHERE id=?", (canary_id,))
                c.execute("INSERT INTO ent_log(ts, ent, art, text) VALUES(?, ?, ?, ?)",
                          (now, canary_id, "PROMOTE", "canary promoted to active"))
                actions.append(("promote", canary_id))
        
        # Step 2: Forking
        actives = c.execute("""
        SELECT e.id, e.cfg, e.born, e.provider, e.model, e.root, e.gen
        FROM ent e
        WHERE e.state='aktiv'
        """).fetchall()

        for entity_id, cfg_json, born, provider, model, root_id, gen in actives:
            # Check if canary already exists
            canary_exists = c.execute("""
            SELECT 1 FROM ent WHERE provider=? AND model=? AND state='kanarie' AND parent=?
            """, (provider, model, entity_id)).fetchone()
            
            if canary_exists:
                continue
            
            # Get stats
            s = stats(c, entity_id, since=now - 2*24*3600)
            
            # Check fork conditions
            if (s['n'] >= 30 and 
                s['timeout_rate'] and 
                s['timeout_rate'] > 0.05):
                
                # Check fork budget
                recent_forks = c.execute("""
                SELECT COUNT(*) FROM ent 
                WHERE provider=? AND model=? AND note LIKE 'FORK%' AND born>=?
                """, (provider, model, now - 24*3600)).fetchone()[0]
                
                if recent_forks >= 2:
                    continue
                
                # Create canary
                cfg = json.loads(cfg_json)
                current_timeout = cfg["timeout"]
                new_timeout = min(TMAX, int(current_timeout * 1.5))
                
                if new_timeout > current_timeout:
                    canary_id = mint()
                    new_cfg = dict(cfg)
                    new_cfg["timeout"] = new_timeout
                    new_cfg_hash = cfg_hash(new_cfg)
                    
                    c.execute("""
                    INSERT INTO ent(id, parent, root, kind, provider, model, gen, cfg, cfg_hash, state, born, note)
                    VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (canary_id, entity_id, root_id or entity_id, "model", provider, model,
                          (gen or 1) + 1, json.dumps(new_cfg), new_cfg_hash, "kanarie", 
                          now, f"FORK timeout {current_timeout}->{new_timeout}"))
                    
                    c.execute("INSERT INTO ent_log(ts, ent, art, text) VALUES(?, ?, ?, ?)",
                              (now, canary_id, "ENTITY_BIRTH", f"fork entity {provider}/{model}"))
                    actions.append(("fork", canary_id))
        
        # Step 3: Memory curation
        c.execute("DELETE FROM ent_obs WHERE ts<?", (now - 7*24*3600,))
        c.commit()
        
    except Exception:
        # Swallow exceptions
        pass
    
    return actions


def uebersicht(c):
    """Overview: entity counts, recent events, goals."""
    try:
        init(c)
        
        # Entity counts by state
        counts = {}
        r = c.execute("SELECT state, COUNT(*) FROM ent GROUP BY state").fetchall()
        for state, count in r:
            counts[state] = count
        
        # Recent log entries
        logs = []
        r = c.execute("""
        SELECT ts, ent, art, text FROM ent_log 
        ORDER BY ts DESC LIMIT 8
        """).fetchall()
        for ts, ent, art, text in r:
            logs.append({
                'ts': ts,
                'ent': ent,
                'art': art,
                'text': text
            })
        
        return {
            'entities': counts,
            'last_events': logs,
            'goals': {
                'success_rate': 0.95,
                'latency_s': 30.0,
                'timeout_rate': 0.05
            },
            'note': 'smallH entity regulation'
        }
    except Exception:
        return {
            'entities': {},
            'last_events': [],
            'goals': {'success_rate': 0.95, 'latency_s': 30.0, 'timeout_rate': 0.05},
            'note': 'smallH entity regulation'
        }


def loop(open_db, every=60):
    """Infinite loop: puls() every `every` seconds."""
    while True:
        try:
            c = open_db()
            puls(c)
            c.close()
        except Exception:
            # Swallow exceptions
            pass
        finally:
            try:
                from . import core
                core.close_thread_dbs()                      # a failed puls() must not leave its connection (2 fds) behind every minute
            except Exception:  # noqa: BLE001
                pass
        time.sleep(every)