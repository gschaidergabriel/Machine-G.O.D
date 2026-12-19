#!/usr/bin/env python3
"""mgd_fasgwt_adapter: both GWTs receive the SAME signals and the same cycle; every decision pair is logged in mg72_gwt_vergleich (own tables, mg72_ prefix, nothing existing is touched).
  Duo(router, fas, db_path).post(...)  -> router.post(...) unchanged result; if the router ACCEPTED the signal, the FAS-GWT gets it too (same typed arguments, the router's significance as strength)
  Duo.cycle(prompt, cands, ...)        -> router.cycle(...) unchanged result; FAS-GWT is advanced to the same moment; one comparison row per cycle
The FAS side can never change the return value or raise: shadow. Wiring into mgd_gwt_router / mgd-gui is a patch proposal for the oversight (docs/72h/berichte/fasgwt-patches/)."""
import json, os, sqlite3, time
import mgd_fasgwt_debounce as DB

SCHEMA = """
create table if not exists mg72_gwt_vergleich(
  id integer primary key autoincrement, ts real not null, art text not null,            -- art: post | cycle | fas_broadcast
  signal_id text, turn_id text, kind text,
  alt_gewinner text, alt_konzept text, fas_gewinner text, fas_konzept text, uebereinstimmung integer,
  latenz_alt_us integer, latenz_fas_us integer, fas_verzoegerung_s real, fas_score real, alt_n integer, fas_n integer, modus text);
create index if not exists mg72_gwt_vergleich_ts on mg72_gwt_vergleich(ts);
create table if not exists mg72_fasgwt_log(
  id integer primary key autoincrement, ts real not null, event_id text, konzept text, signale text, score real, verzoegerung_s real);
-- FAS2: one row per accepted post (fed to FAS or not) with the raw inputs of the decision, plus broadcasts and grid frames. The old table stays as it was.
create table if not exists mg72_gwt_vergleich2(
  id integer primary key autoincrement, ts real not null, art text not null,           -- art: post | fas_broadcast | grid
  system text, kind text, key text, source text, signal_id text, sev real, sig real, vhash text, konzept text,
  entscheidung text, grund text,                                                       -- entscheidung: fed | dropped | grid_fed | grid_quiet
  latenz_fas_us integer, fas_signale text, fas_verzoegerung_s real, fas_score real, modus text, param_hash text);
create index if not exists mg72_gwt_vergleich2_ts on mg72_gwt_vergleich2(ts);
"""
GRID_CELL_CONCEPT = {"G1": "novelty", "G2": "uncertain", "G3": "context", "G4": "novelty", "G5": "conflict", "G6": "test", "G7": "hypothesis", "G8": "memory", "G9": "novelty", "G10": "context"}   # as in fasgwt/vergleich.py (frozen v1/v2)
GRID_POLL_S = 5.0
KEEP_ROWS = 200000


def ensure_tables(db_path):
    c = sqlite3.connect(db_path, timeout=5)
    try:
        c.execute("pragma busy_timeout=5000")
        c.executescript(SCHEMA)
        c.commit()
    finally:
        c.close()


def alt_top(out):
    """the old GWT's winner of a cycle: first selected candidate id ('' if none)"""
    sel = (out or {}).get("selected") or []
    return str(sel[0].get("id", "")) if sel else ""


class Duo:
    def __init__(self, router, fas, db_path, clock=time.time, record=True, debounce=None, grid=None, grid_tables=None):
        """debounce: None = env MGD_FASGWT_DEBOUNCE (on/1 -> Debounce with MGD_FASGWT_DEBOUNCE_PARAMS) else OFF (old behaviour); False = off; a Debounce instance = that one.
        grid: None = env MGD_FASGWT_GRID (on/1) else OFF; True = FAS gets the GRID frames from grid_tables (default f3_grid_v2_log; env MGD_FASGWT_GRID_TABLES, comma separated) of the same db."""
        self.router, self.fas, self.db_path, self.clock, self.record = router, fas, db_path, clock, record
        on = lambda n: os.environ.get(n, "").strip().lower() in ("on", "1", "yes", "true")
        if debounce is None:
            debounce = DB.Debounce.from_env(os.environ.get("MGD_FASGWT_DEBOUNCE_PARAMS", "")) if on("MGD_FASGWT_DEBOUNCE") else False
        self.deb = debounce or None
        self.param_hash = DB.params_hash(self.deb.p) if self.deb else "off"
        self.grid = on("MGD_FASGWT_GRID") if grid is None else bool(grid)
        self.grid_tables = tuple(grid_tables or [t for t in os.environ.get("MGD_FASGWT_GRID_TABLES", "f3_grid_v2_log").split(",") if t.strip()])
        self.grid_cursor, self.grid_t, self.rejected = {}, 0.0, {}
        self._post, self._cycle = router.post, router.cycle      # the ORIGINAL callables, so install() may replace them on the router instance without recursion
        self.errors, self.rows = 0, 0
        if record:
            ensure_tables(db_path)

    def _write(self, rows, rows2=()):
        if not self.record or not (rows or rows2):
            return
        try:
            c = sqlite3.connect(self.db_path, timeout=5)
            try:
                c.execute("pragma busy_timeout=5000")
                if rows:
                    c.executemany("insert into mg72_gwt_vergleich(ts,art,signal_id,turn_id,kind,alt_gewinner,alt_konzept,fas_gewinner,fas_konzept,uebereinstimmung,latenz_alt_us,latenz_fas_us,fas_verzoegerung_s,fas_score,alt_n,fas_n,modus) "
                                  "values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
                if rows2:
                    c.executemany("insert into mg72_gwt_vergleich2(ts,art,system,kind,key,source,signal_id,sev,sig,vhash,konzept,entscheidung,grund,latenz_fas_us,fas_signale,fas_verzoegerung_s,fas_score,modus,param_hash) "
                                  "values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows2)
                if self.rows % 500 == 0:
                    c.execute("delete from mg72_gwt_vergleich where id < (select max(id) from mg72_gwt_vergleich) - ?", (KEEP_ROWS,))
                    c.execute("delete from mg72_gwt_vergleich2 where id < (select max(id) from mg72_gwt_vergleich2) - ?", (KEEP_ROWS,))
                c.commit()
                self.rows += len(rows) + len(rows2)
            finally:
                c.close()
        except Exception:
            self.errors += 1

    def post(self, system, kind, key, text, severity=0.0, value=None):
        t0 = time.perf_counter_ns()
        res = self._post(system, kind, key, text, severity, value)
        alt_us = (time.perf_counter_ns() - t0) // 1000
        try:
            if res.get("accepted"):
                now = self.clock()
                from mgd_fasgwt import concept_of
                try:
                    sev = min(1.0, max(0.0, float(severity)))
                except (TypeError, ValueError):
                    sev = 0.0
                concept = concept_of(kind, value, sev) or ""
                feed, why, vh = (True, "debounce_off", DB.content_hash(text, value)) if not self.deb else self.deb.decide(kind, key, text, value, sev, res.get("sig"), concept, now)
                sid = "sig:%s:%s" % (kind, key)
                if not feed:
                    self._write([], [(now, "post", system, kind, key, system, sid, sev, res.get("sig"), vh, concept, "dropped", why, None, None, None, None, self.fas.mode(), self.param_hash)])
                    self._grid_poll()
                    return res
                r = self.fas.signal(kind, key, text, severity, value, sig=res.get("sig"), t=now)
                self._write([(now, "post", r.get("id") or sid, "", kind, "", "", "", r.get("concept") or "", None, alt_us, r.get("us"), None, None, None, None, self.fas.mode())],
                            [(now, "post", system, kind, key, system, sid, sev, res.get("sig"), vh, r.get("concept") or concept, "fed", why, r.get("us"), None, None, None, self.fas.mode(), self.param_hash)])
                self._broadcasts(kind)
                self._grid_poll()
            else:
                self.rejected[res.get("reason", "?")] = self.rejected.get(res.get("reason", "?"), 0) + 1
        except Exception:
            self.errors += 1
        return res

    def _grid_poll(self, force=False):
        """FAS gets the GRID frames: new rows of the grid log tables since the last poll (cursor starts at the current end: no backlog). A frame with a winner cell = evidence
        (concept of the cell, strength = score / (2 thresh)); an abstain frame = no evidence (V1 of fasgwt/vergleich_v2.py: quiet frames flooded v1). Read only, never raises."""
        if not self.grid or not self.record:
            return
        now = self.clock()
        if not force and now - self.grid_t < GRID_POLL_S:
            return
        self.grid_t = now
        rows2 = []
        try:
            c = sqlite3.connect("file:%s?mode=ro" % self.db_path, uri=True, timeout=2)
            try:
                for tb in self.grid_tables:
                    if tb not in ("f3_grid_v2_log", "mg72_grid_v2x_log", "f3_grid_v2x_log"):
                        continue
                    if tb not in self.grid_cursor:
                        self.grid_cursor[tb] = (c.execute("select coalesce(max(id),0) from %s" % tb).fetchone()[0])
                        continue
                    for (i, ts, v2, ab, score, th) in c.execute("select id, ts, v2_winner, abstain, max_score, thresh from %s where id>? order by id limit 50" % tb, (self.grid_cursor[tb],)).fetchall():
                        self.grid_cursor[tb] = i
                        if ab or not v2:
                            rows2.append((now, "grid", "grid", "grid.frame", str(i), tb, "f%s:%d" % (tb[-6:], i), 0.0, None, "", "quiet", "grid_quiet", "abstain", None, None, None, None, self.fas.mode(), self.param_hash))
                            continue
                        th = float(th or 1e-9)
                        sig = min(1.0, max(0.01, float(score or 0) / (2 * th)))
                        sev = min(1.0, max(0.0, (float(score or 0) - th) / (2 * th)))
                        concept = GRID_CELL_CONCEPT.get(v2, "context")
                        r = self.fas.signal("grid.frame", str(i), "", sev, None, sig=sig, t=max(now, 0.0), id_="f%s:%d" % (tb[-6:], i), concept=concept)
                        rows2.append((now, "grid", "grid", "grid.frame", str(i), tb, r.get("id") or "f%d" % i, sev, sig, "", concept, "grid_fed", r.get("reason") or "", r.get("us"), None, None, None, self.fas.mode(), self.param_hash))
            finally:
                c.close()
        except Exception:
            self.errors += 1
        if rows2:
            self._write([], rows2)
            self._broadcasts("grid")

    def _broadcasts(self, kind=""):
        """pick up what the FAS workspace decided in the meantime (its ignition is ~3 s after the observation) and log it as art=fas_broadcast"""
        c = self.fas.cycle(now=self.clock())
        rows, rows2 = [], []
        for b in c["broadcasts"]:
            rows.append((self.clock(), "fas_broadcast", (b["signals"] or [""])[0], "", kind, "", "", "%s|%s" % (b["concept"], ",".join(b["signals"])), b["concept"], None, None, c["us"], b["delay_s"], b["score"], None, len(b["signals"]), self.fas.mode()))
            rows2.append((self.clock(), "fas_broadcast", "", kind, "", "", (b["signals"] or [""])[0], None, None, "", b["concept"], "broadcast", "", c["us"], ",".join(b["signals"]), b["delay_s"], b["score"], self.fas.mode(), self.param_hash))
        self._write(rows, rows2)
        return c

    def cycle(self, prompt, cands, budget_tokens=None, budget_chars=None):
        t0 = time.perf_counter_ns()
        out = self._cycle(prompt, cands, budget_tokens, budget_chars)
        alt_us = (time.perf_counter_ns() - t0) // 1000
        try:
            from mgd_fasgwt import concept_of
            top = alt_top(out)
            alt_c = concept_of("", None, 0.0, top) if top else ""
            self._grid_poll()
            c = self._broadcasts("cycle")
            fas_c = c["broadcasts"][-1]["concept"] if c["broadcasts"] else ""
            fas_w = "%s|%s" % (fas_c, ",".join(c["broadcasts"][-1]["signals"])) if c["broadcasts"] else ("ABSTAIN" if c["abstain"] else "")
            agree = None if not (top and fas_c) else int(bool(alt_c) and alt_c == fas_c or top in (c["broadcasts"][-1]["signals"] if c["broadcasts"] else []))
            self._write([(self.clock(), "cycle", top, "", "", top, alt_c or "", fas_w, fas_c, agree, alt_us, c["us"],
                          c["broadcasts"][-1]["delay_s"] if c["broadcasts"] else None, c["broadcasts"][-1]["score"] if c["broadcasts"] else None,
                          len(out.get("selected") or []), len(c["broadcasts"]), self.fas.mode())])
        except Exception:
            self.errors += 1
        return out

    def status(self):
        return {"errors": self.errors, "rows": self.rows, "debounce": (dict(self.deb.p, counts=dict(self.deb.counts), hash=self.param_hash) if self.deb else None), "grid": self.grid, "router_rejected": dict(self.rejected), "fas": self.fas.status()}

    def install(self):
        """make every producer that calls router.post / router.cycle feed both GWTs (instance-level override; undo() restores)"""
        self.router.post, self.router.cycle = self.post, self.cycle
        return self

    def undo(self):
        self.router.post, self.router.cycle = self._post, self._cycle

    def tick(self):
        """pick up broadcasts that became due since the last call (no input needed)"""
        try:
            self._grid_poll()
            return self._broadcasts("tick")
        except Exception:
            self.errors += 1


def summary(db_path, since=0.0):
    """numbers for /api/gwt/vergleich: rows per art, agreement of the cycles where both decided, latencies p50/p99 (us), FAS ignition delay"""
    c = sqlite3.connect(db_path, timeout=5)
    try:
        q = lambda sql, *a: c.execute(sql, a).fetchall()
        arts = dict(q("select art, count(*) from mg72_gwt_vergleich where ts>=? group by art", since))
        both = q("select sum(uebereinstimmung), count(uebereinstimmung) from mg72_gwt_vergleich where art='cycle' and ts>=? and uebereinstimmung is not null", since)[0]
        def pc(col, art):
            xs = sorted(r[0] for r in q("select %s from mg72_gwt_vergleich where art=? and ts>=? and %s is not null" % (col, col), art, since))
            return {"n": len(xs), "p50": xs[len(xs) // 2] if xs else None, "p99": xs[min(len(xs) - 1, int(len(xs) * .99))] if xs else None}
        return {"rows": arts, "agreement": {"agree": both[0] or 0, "both_decided": both[1]}, "post_alt_us": pc("latenz_alt_us", "post"), "post_fas_us": pc("latenz_fas_us", "post"), "cycle_alt_us": pc("latenz_alt_us", "cycle"),
                "cycle_fas_us": pc("latenz_fas_us", "cycle"), "fas_delay_s": pc("fas_verzoegerung_s", "fas_broadcast")}
    finally:
        c.close()
