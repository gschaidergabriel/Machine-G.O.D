"""Preference model. explicit statement -> status 'confirmed' (conf 1.0); observation -> 'tentative' with timestamp/confidence/evidence.
Repeated observations of the same key+value raise confidence (noisy-or); a contradicting explicit statement replaces. Editable + deletable."""
import time
from . import common

def state(key, value, evidence="explicit statement by Gabriel"):
    c = common.db()
    c.execute("DELETE FROM pref WHERE key=? AND status='tentative'", (key,))      # an explicit statement supersedes guesses
    c.execute("DELETE FROM pref WHERE key=? AND status='confirmed'", (key,))
    c.execute("INSERT INTO pref(key,value,status,conf,ts,evidence) VALUES(?,?, 'confirmed',1.0,?,?)", (key, value, common.now(), evidence))
    c.commit(); c.close()
    common.obs(common.OWNER, "praeferenz_bestaetigt", f"{key}={value}", 1.0, evid=evidence, key=key, slot=None, explicit=True)

def observe(key, value, conf, evidence):
    c = common.db()
    if c.execute("SELECT 1 FROM pref WHERE key=? AND status='confirmed'", (key,)).fetchone():
        c.close(); return "confirmed-exists"
    r = c.execute("SELECT id,conf,n FROM pref WHERE key=? AND value=? AND status='tentative'", (key, value)).fetchone()
    if r:
        nc = 1 - (1 - r[1]) * (1 - conf)
        c.execute("UPDATE pref SET conf=?,n=n+1,ts=?,evidence=? WHERE id=?", (round(min(nc, 0.95), 3), common.now(), evidence, r[0]))
    else:
        c.execute("INSERT INTO pref(key,value,status,conf,ts,evidence) VALUES(?,?, 'tentative',?,?,?)", (key, value, conf, common.now(), evidence))
    c.commit(); c.close()
    common.obs(common.OWNER, "praeferenz_beobachtet", f"{key}={value}", conf, evid=evidence, key=f"{key}={value}", slot=key)
    return "ok"

def listing():
    c = common.db(); rows = c.execute("SELECT id,key,value,status,conf,ts,evidence,n FROM pref ORDER BY status,key").fetchall(); c.close(); return rows

def delete(pid=None, key=None):
    c = common.db()
    n = c.execute("DELETE FROM pref WHERE id=?", (pid,)).rowcount if pid else c.execute("DELETE FROM pref WHERE key=?", (key,)).rowcount
    c.commit(); c.close(); return n
