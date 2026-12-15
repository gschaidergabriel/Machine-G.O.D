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

# Owner name: env RETINA_SELF_OWNER > STATE/OWNER file > 'gabriel'
def _resolve_owner():
    """Resolve owner name lazily so tests that set RETINA_SELF_STATE before importing still work."""
    owner = os.environ.get("RETINA_SELF_OWNER")
    if owner and owner.strip():
        return owner.strip()
    owner_file = os.path.join(STATE, "OWNER")
    try:
        with open(owner_file, "r") as f:
            owner = f.read().strip()
            if owner:
                return owner
    except OSError:
        pass
    return "gabriel"

OWNER = _resolve_owner()

def set_owner(name):
    """Write owner name to STATE/OWNER with mode 600."""
    if not name or not name.strip():
        raise ValueError("owner name cannot be empty")
    os.makedirs(STATE, mode=0o700, exist_ok=True)
    owner_file = os.path.join(STATE, "OWNER")
    with open(owner_file, "w") as f:
        f.write(name.strip())
    os.chmod(owner_file, 0o600)
    # Update the module-level OWNER for the current process
    global OWNER
    OWNER = name.strip()

SCHEMA = """
CREATE TABLE IF NOT EXISTS person(id INTEGER PRIMARY KEY, name TEXT, kind TEXT DEFAULT 'auto', created REAL, last_seen REAL, n_voice INT DEFAULT 0, n_face INT DEFAULT 0, note TEXT);
CREATE TABLE IF NOT EXISTS personvec(id INTEGER PRIMARY KEY, person_id INT, ts REAL, backend TEXT, modality TEXT, vec BLOB, source TEXT);
CREATE TABLE IF NOT EXISTS voiceprint(id INTEGER PRIMARY KEY, who TEXT, ts REAL, backend TEXT, dim INT, vec BLOB, kind TEXT DEFAULT 'enrol', note TEXT);
CREATE TABLE IF NOT EXISTS faceprint(id INTEGER PRIMARY KEY, who TEXT, ts REAL, backend TEXT, dim INT, vec BLOB, note TEXT);
CREATE TABLE IF NOT EXISTS utterance(id INTEGER PRIMARY KEY, ts REAL, source TEXT, text TEXT, lang TEXT, speaker TEXT, score REAL, dur_ms INT, flags TEXT);
CREATE TABLE IF NOT EXISTS pref(id INTEGER PRIMARY KEY, key TEXT, value TEXT, status TEXT, conf REAL, ts REAL, evidence TEXT, n INT DEFAULT 1);
CREATE TABLE IF NOT EXISTS staging(id INTEGER PRIMARY KEY, ent_id TEXT, art TEXT, key TEXT, slot TEXT, wert TEXT, konf REAL, evid TEXT, explicit INT DEFAULT 0,
  n INT DEFAULT 1, first_ts REAL, last_ts REAL, status TEXT DEFAULT 'tentative', flag TEXT, world_id INT, promoted_ts REAL, promoted_n INT, UNIQUE(ent_id,art,key));
CREATE TABLE IF NOT EXISTS reflection(id INTEGER PRIMARY KEY, ts REAL, staging_id INT, decision TEXT, reason TEXT);
CREATE TABLE IF NOT EXISTS drift(id INTEGER PRIMARY KEY, ts REAL, modality TEXT, metric TEXT, value REAL, ref_ts REAL);
CREATE TABLE IF NOT EXISTS trait(id INTEGER PRIMARY KEY, person_id INT, trait TEXT, value TEXT, score REAL, ts REAL, source TEXT, evid TEXT);
CREATE TABLE IF NOT EXISTS prior(id INTEGER PRIMARY KEY, person_id INT, trait TEXT, value TEXT, score REAL, ts REAL, source TEXT);
CREATE TABLE IF NOT EXISTS lens(person_id INT, trait TEXT, value TEXT, post REAL, unc REAL, sharp REAL, n_indep INT, contra INT, ts REAL);
CREATE TABLE IF NOT EXISTS passive_clip(ts REAL PRIMARY KEY, vec BLOB, score REAL, state TEXT);
CREATE INDEX IF NOT EXISTS trait_person_trait_value ON trait(person_id, trait, value);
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

def obs(ent_id, art, wert, konf=None, quelle="retina_self", evid=None, key=None, slot=None, explicit=False):
    """Stage 2->3: a feature observation goes ONLY into the staging store (self.db). It never reaches unified.db from here;
    reflect.py is the single writer of the world model (stage 4->5)."""
    ev = evid if isinstance(evid, (str, type(None))) else json.dumps(evid, default=str)
    key = key if key is not None else str(wert)
    c = db(); t = now(); k = 0.5 if konf is None else float(konf)
    r = c.execute("SELECT id,konf,n,explicit FROM staging WHERE ent_id=? AND art=? AND key=?", (ent_id, art, key)).fetchone()
    if r:
        nk = 1.0 if explicit else min(0.95, 1 - (1 - r[1]) * (1 - k))
        c.execute("UPDATE staging SET wert=?,konf=?,evid=?,n=n+1,last_ts=?,explicit=? WHERE id=?", (str(wert), nk, ev, t, int(explicit or r[3]), r[0]))
    else:
        c.execute("INSERT INTO staging(ent_id,art,key,slot,wert,konf,evid,explicit,first_ts,last_ts) VALUES(?,?,?,?,?,?,?,?,?,?)",
                  (ent_id, art, key, slot, str(wert), k, ev, int(explicit), t, t))
    c.commit(); c.close()

def world_write(ent_id, art, wert, konf, evid):
    """Stage 5: the ONLY write into unified.db f2_retina_obs. Called by reflect.py for promoted items."""
    c = sqlite3.connect(UNIFIED, timeout=30)
    try:
        cur = c.execute("INSERT INTO f2_retina_obs(ts,ent_id,art,wert,konf,quelle,evid) VALUES(?,?,?,?,?,?,?)", (now(), ent_id, art, wert, konf, "retina_self", evid))
        c.commit(); return cur.lastrowid
    finally:
        c.close()
