"""retina-self common: paths, consent/pause switches, DB access. Local only; no raw audio/video is ever written."""
import json, os, sqlite3, time

HOME = os.path.expanduser("~")
STATE = os.environ.get("RETINA_SELF_STATE") or os.path.join(HOME, ".local/share/retina-self")
SELF_DB = os.path.join(STATE, "self.db")
UNIFIED = os.environ.get("RETINA_SELF_UNIFIED") or os.path.join(HOME, ".local/share/agentzero/unified.db")
CONSENT = os.path.join(STATE, "CONSENT")      # json {granted_by, ts, scope}; absent = nothing runs
PAUSE = os.path.join(STATE, "PAUSE")          # exists = all sensing pauses (own switch)
VISION_PAUSE = os.path.join(HOME, "vision/PAUSE")   # sicht pause also pauses us (retina-frei on -> sicht pause)
FEED_STOP_FLAG = os.path.join(STATE, "FEED_RELEASED")

SCHEMA = """
CREATE TABLE IF NOT EXISTS voiceprint(id INTEGER PRIMARY KEY, who TEXT, ts REAL, backend TEXT, dim INT, vec BLOB, kind TEXT DEFAULT 'enrol', note TEXT);
CREATE TABLE IF NOT EXISTS faceprint(id INTEGER PRIMARY KEY, who TEXT, ts REAL, backend TEXT, dim INT, vec BLOB, note TEXT);
CREATE TABLE IF NOT EXISTS utterance(id INTEGER PRIMARY KEY, ts REAL, source TEXT, text TEXT, lang TEXT, speaker TEXT, score REAL, dur_ms INT, flags TEXT);
CREATE TABLE IF NOT EXISTS pref(id INTEGER PRIMARY KEY, key TEXT, value TEXT, status TEXT, conf REAL, ts REAL, evidence TEXT, n INT DEFAULT 1);
CREATE TABLE IF NOT EXISTS drift(id INTEGER PRIMARY KEY, ts REAL, modality TEXT, metric TEXT, value REAL, ref_ts REAL);
"""

def now(): return time.time()

def db():
    os.makedirs(STATE, mode=0o700, exist_ok=True)
    c = sqlite3.connect(SELF_DB, timeout=30)
    c.executescript(SCHEMA)
    os.chmod(SELF_DB, 0o600)
    return c

def consent():
    try: return json.load(open(CONSENT))
    except Exception: return None

def active():
    """(ok, reason). Sensing runs only with consent and no pause switch."""
    if not consent(): return False, "no consent file"
    if os.path.exists(PAUSE): return False, "retina-self PAUSE"
    if os.path.exists(VISION_PAUSE): return False, "sicht PAUSE (retina-frei on / sicht pause)"
    return True, "ok"

def obs(ent_id, art, wert, konf=None, quelle="retina_self", evid=None):
    """Append one Retina observation to unified.db (f2_retina_obs)."""
    c = sqlite3.connect(UNIFIED, timeout=30)
    try:
        c.execute("INSERT INTO f2_retina_obs(ts,ent_id,art,wert,konf,quelle,evid) VALUES(?,?,?,?,?,?,?)",
                  (now(), ent_id, art, wert, konf, quelle, json.dumps(evid) if not isinstance(evid, (str, type(None))) else evid))
        c.commit()
    finally:
        c.close()
