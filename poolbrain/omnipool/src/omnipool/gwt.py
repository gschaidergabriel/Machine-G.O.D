"""Global workspace of the Pool Brain: organs post events, one wins each cycle and is broadcast to every subscribed organ."""
import json
import threading
import time

_SUB = {}                                       # art or "*" -> [handler]
ZYKLUS_S = 30
MIN_SALIENZ = 0.1


def _schema(c):
    c.executescript("""
CREATE TABLE IF NOT EXISTS gwt_event(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, organ TEXT, art TEXT, inhalt TEXT, salienz REAL);
CREATE TABLE IF NOT EXISTS gwt_broadcast(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, organ TEXT, art TEXT, inhalt TEXT, salienz REAL);
CREATE TABLE IF NOT EXISTS gwt_seen(slot TEXT PRIMARY KEY, hash8 TEXT);""")


def abonniere(art, fn):
    _SUB.setdefault(art, []).append(fn)


def melde(c, organ, art, inhalt, salienz):
    _schema(c)
    c.execute("INSERT INTO gwt_event(ts, organ, art, inhalt, salienz) VALUES(?,?,?,?,?)", (time.time(), organ, art, json.dumps(inhalt), float(salienz)))
    c.commit()


def zyklus(c):
    """one competition -> the broadcast dict, or None when nothing is pending"""
    _schema(c)
    row = c.execute("SELECT id, ts, organ, art, inhalt, salienz FROM gwt_event ORDER BY salienz DESC, id ASC LIMIT 1").fetchone()
    if not row:
        return None
    c.execute("DELETE FROM gwt_event WHERE id=?", (row[0],))
    c.execute("UPDATE gwt_event SET salienz=salienz*0.5")
    c.execute("DELETE FROM gwt_event WHERE salienz<?", (MIN_SALIENZ,))
    b = {"organ": row[2], "art": row[3], "inhalt": json.loads(row[4]), "salienz": row[5], "ts": time.time()}
    c.execute("INSERT INTO gwt_broadcast(ts, organ, art, inhalt, salienz) VALUES(?,?,?,?,?)", (b["ts"], b["organ"], b["art"], row[4], b["salienz"]))
    c.commit()
    for fn in list(_SUB.get(b["art"], [])) + list(_SUB.get("*", [])):
        try:
            fn(b)
        except Exception:  # noqa: BLE001  one broken organ never breaks the cycle
            pass
    return b


def letzte(c, n=10):
    _schema(c)
    return [{"organ": o, "art": a, "inhalt": json.loads(i), "salienz": s, "ts": t}
            for t, o, a, i, s in c.execute("SELECT ts, organ, art, inhalt, salienz FROM gwt_broadcast ORDER BY id DESC LIMIT ?", (n,))]


def scanner(c):
    """Scanner organ: a new or changed key in the pool posts a high-salience event"""
    _schema(c)
    seen = dict(c.execute("SELECT slot, hash8 FROM gwt_seen"))
    for slot, prov, h8 in c.execute("SELECT slot, provider, hash8 FROM key").fetchall():
        if seen.get(slot) != h8:
            c.execute("INSERT OR REPLACE INTO gwt_seen(slot, hash8) VALUES(?,?)", (slot, h8))
            if seen:                                    # the first pass only records the baseline
                melde(c, "Scanner", "neuer_key", {"slot": slot, "provider": prov}, 0.9)
    c.commit()


def loop(db_fn, stop=lambda: False, every=ZYKLUS_S):
    """background thread body: scan, then run one cycle, forever; core.aus() halts it"""
    from . import core, sinne
    while not stop():
        try:
            if not core.aus():
                c = db_fn()
                scanner(c)
                sinne.takt(c)
                zyklus(c)
        except Exception:  # noqa: BLE001
            pass
        time.sleep(every)


def start(db_fn):
    threading.Thread(target=loop, args=(db_fn,), daemon=True).start()
