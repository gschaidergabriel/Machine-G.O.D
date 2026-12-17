#!/usr/bin/env python3
"""mgd_fasgwt_adapter: both GWTs receive the SAME signals and the same cycle; every decision pair is logged in mg72_gwt_vergleich (own tables, mg72_ prefix, nothing existing is touched).
  Duo(router, fas, db_path).post(...)  -> router.post(...) unchanged result; if the router ACCEPTED the signal, the FAS-GWT gets it too (same typed arguments, the router's significance as strength)
  Duo.cycle(prompt, cands, ...)        -> router.cycle(...) unchanged result; FAS-GWT is advanced to the same moment; one comparison row per cycle
The FAS side can never change the return value or raise: shadow. Wiring into mgd_gwt_router / mgd-gui is a patch proposal for the oversight (docs/72h/berichte/fasgwt-patches/)."""
import json, os, sqlite3, time

SCHEMA = """
create table if not exists mg72_gwt_vergleich(
  id integer primary key autoincrement, ts real not null, art text not null,            -- art: post | cycle | fas_broadcast
  signal_id text, turn_id text, kind text,
  alt_gewinner text, alt_konzept text, fas_gewinner text, fas_konzept text, uebereinstimmung integer,
  latenz_alt_us integer, latenz_fas_us integer, fas_verzoegerung_s real, fas_score real, alt_n integer, fas_n integer, modus text);
create index if not exists mg72_gwt_vergleich_ts on mg72_gwt_vergleich(ts);
create table if not exists mg72_fasgwt_log(
  id integer primary key autoincrement, ts real not null, event_id text, konzept text, signale text, score real, verzoegerung_s real);
"""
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
    def __init__(self, router, fas, db_path, clock=time.time, record=True):
        self.router, self.fas, self.db_path, self.clock, self.record = router, fas, db_path, clock, record
        self._post, self._cycle = router.post, router.cycle      # the ORIGINAL callables, so install() may replace them on the router instance without recursion
        self.errors, self.rows = 0, 0
        if record:
            ensure_tables(db_path)

    def _write(self, rows):
        if not self.record or not rows:
            return
        try:
            c = sqlite3.connect(self.db_path, timeout=5)
            try:
                c.execute("pragma busy_timeout=5000")
                c.executemany("insert into mg72_gwt_vergleich(ts,art,signal_id,turn_id,kind,alt_gewinner,alt_konzept,fas_gewinner,fas_konzept,uebereinstimmung,latenz_alt_us,latenz_fas_us,fas_verzoegerung_s,fas_score,alt_n,fas_n,modus) "
                              "values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
                if self.rows % 500 == 0:
                    c.execute("delete from mg72_gwt_vergleich where id < (select max(id) from mg72_gwt_vergleich) - ?", (KEEP_ROWS,))
                c.commit()
                self.rows += len(rows)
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
                r = self.fas.signal(kind, key, text, severity, value, sig=res.get("sig"), t=self.clock())
                self._write([(self.clock(), "post", r.get("id") or "sig:%s:%s" % (kind, key), "", kind, "", "", "", r.get("concept") or "", None, alt_us, r.get("us"), None, None, None, None, self.fas.mode())])
                self._broadcasts(kind)
        except Exception:
            self.errors += 1
        return res

    def _broadcasts(self, kind=""):
        """pick up what the FAS workspace decided in the meantime (its ignition is ~3 s after the observation) and log it as art=fas_broadcast"""
        c = self.fas.cycle(now=self.clock())
        rows = []
        for b in c["broadcasts"]:
            rows.append((self.clock(), "fas_broadcast", (b["signals"] or [""])[0], "", kind, "", "", "%s|%s" % (b["concept"], ",".join(b["signals"])), b["concept"], None, None, c["us"], b["delay_s"], b["score"], None, len(b["signals"]), self.fas.mode()))
        self._write(rows)
        return c

    def cycle(self, prompt, cands, budget_tokens=None, budget_chars=None):
        t0 = time.perf_counter_ns()
        out = self._cycle(prompt, cands, budget_tokens, budget_chars)
        alt_us = (time.perf_counter_ns() - t0) // 1000
        try:
            from mgd_fasgwt import concept_of
            top = alt_top(out)
            alt_c = concept_of("", None, 0.0, top) if top else ""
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
        return {"errors": self.errors, "rows": self.rows, "fas": self.fas.status()}

    def install(self):
        """make every producer that calls router.post / router.cycle feed both GWTs (instance-level override; undo() restores)"""
        self.router.post, self.router.cycle = self.post, self.cycle
        return self

    def undo(self):
        self.router.post, self.router.cycle = self._post, self._cycle

    def tick(self):
        """pick up broadcasts that became due since the last call (no input needed)"""
        try:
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
