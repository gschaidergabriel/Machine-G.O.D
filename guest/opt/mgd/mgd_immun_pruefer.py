#!/usr/bin/env python3
"""mgd_immun_pruefer: the checkers of the complete immune system in Machine God (host tools ported / cut for the guest, see docs/umzug/immun-komplett.md).
Every checker is fn(cfg, ctx) -> (status, detail, kennzahl[, daten]); status ok | warn | rot | unmessbar. They only READ (files, local HTTP of the GUI/relay, systemctl show); repairs are
playbooks in the frame (mgd_immun.py), never here. Values of secrets are never returned: only table.column, kind, counts. Every checker has a hard time bound."""
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import urllib.request
from urllib.parse import quote

OK, WARN, ROT, UNMESSBAR = "ok", "warn", "rot", "unmessbar"
BOOT_GRACE_S = 180


# ---------------------------------------------------------------- helpers
def http(url, body=None, headers=None, timeout=5):
    """(code, json|None); (None, None) when nothing answers"""
    try:
        rq = urllib.request.Request(url, data=(json.dumps(body).encode() if body is not None else None), headers=dict(headers or {}, **({"Content-Type": "application/json"} if body is not None else {})))
        with urllib.request.urlopen(rq, timeout=timeout) as r:
            raw = r.read(1 << 20)
            try:
                return r.status, json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                return r.status, None
    except urllib.error.HTTPError as e:
        return e.code, None
    except Exception:
        return None, None


def sc_show(cfg, unit, props):
    try:
        r = subprocess.run(list(cfg["systemctl"]) + ["show", "--timestamp=unix", "-p", ",".join(props), unit], capture_output=True, text=True, timeout=15)
    except Exception:
        return None
    d = {}
    for ln in r.stdout.splitlines():
        if "=" in ln:
            k, v = ln.split("=", 1)
            d[k] = v
    return d


def boot_ts(cfg, now):
    if cfg.get("boot_ts"):
        return cfg["boot_ts"]
    try:
        return now - float(open("/proc/uptime").read().split()[0])
    except (OSError, ValueError):
        return 0.0


def in_grace(cfg, ctx):
    return ctx.now() - boot_ts(cfg, ctx.now()) < cfg.get("grace_s", BOOT_GRACE_S)


def _df(cfg, path):
    if cfg.get("df"):
        return cfg["df"](path)
    s = os.statvfs(path)
    total = s.f_blocks * s.f_frsize
    return total / 1e9, (100.0 * (total - s.f_bavail * s.f_frsize) / total) if total else 0.0


# ---------------------------------------------------------------- mounts (fluechtig-pruefen + db-autoritaet: the data and brain disks must really be mounted, or state lands in the volatile overlay)
def pr_mounts(cfg, ctx):
    try:
        lines = [l.split() for l in open(cfg["proc_mounts"]) if l.strip()]
    except OSError:
        return UNMESSBAR, "mounts nicht lesbar", 0
    by = {l[1]: l for l in lines if len(l) >= 4}
    bad = []
    for label, mp in (("Datenplatte", cfg["home"]), ("Brain-Platte", cfg["brain"])):
        m = by.get(mp)
        if not m:
            bad.append("%s %s nicht eingehängt (Zustand landet im flüchtigen Overlay)" % (label, mp))
        elif "ro" in m[3].split(","):
            bad.append("%s %s nur lesbar (ro)" % (label, mp))
    return (ROT, "; ".join(bad), len(bad)) if bad else (OK, "Daten- und Brain-Platte eingehängt, schreibbar", 0)


# ---------------------------------------------------------------- dienste (immun chk_units + betrieb-pruefen: FEHLT / GESTOPPT / LAEUFT apart)
def pr_dienste(cfg, ctx):
    if in_grace(cfg, ctx):
        return OK, "Start-Schonfrist", 0
    fehlt, gestoppt, bad_units, n = [], [], [], 0
    for u, kind in sorted(cfg["units"].items()):
        if kind == "optional":
            continue
        n += 1
        d = sc_show(cfg, u, ["LoadState", "ActiveState", "Result"])
        if d is None:
            return UNMESSBAR, "systemctl nicht lesbar", 0
        if d.get("LoadState") == "not-found":
            fehlt.append(u)
        elif d.get("ActiveState") in ("active", "activating", "reloading"):
            continue
        elif kind == "einmal" and d.get("ActiveState") == "inactive" and d.get("Result") == "success":
            continue
        else:
            gestoppt.append("%s (%s)" % (u, d.get("ActiveState")))
            bad_units.append(u)
    parts = (["FEHLT: " + ", ".join(fehlt)] if fehlt else []) + (["GESTOPPT: " + ", ".join(gestoppt)] if gestoppt else [])
    if parts:
        return ROT, "; ".join(parts), len(fehlt) + len(gestoppt), {"bad_units": bad_units}
    return OK, "%d Dienste laufen" % n, 0


# ---------------------------------------------------------------- uhren (puls-pruefen A-C: timer active, not masked, beating)
def pr_uhren(cfg, ctx):
    bad, n = [], 0
    now = ctx.now()
    for t, period in sorted(cfg["timers"].items()):
        n += 1
        d = sc_show(cfg, t, ["LoadState", "ActiveState", "UnitFileState", "LastTriggerUSec"])
        if d is None:
            return UNMESSBAR, "systemctl nicht lesbar", 0
        if d.get("LoadState") == "not-found":
            bad.append("%s FEHLT" % t)
            continue
        if d.get("UnitFileState", "").startswith("masked"):
            bad.append("%s maskiert" % t)
            continue
        if d.get("ActiveState") != "active":
            bad.append("%s nicht aktiv (%s)" % (t, d.get("ActiveState")))
            continue
        limit = max(3 * period, period + 900)
        lt = d.get("LastTriggerUSec", "")
        m = re.match(r"@(\d+)", lt)
        if m:
            age = now - int(m.group(1))
            if age > limit:
                bad.append("%s schlägt nicht mehr (letzter Schlag vor %d min, erwartet alle %d min)" % (t, age // 60, period // 60))
        elif now - boot_ts(cfg, now) > limit:
            bad.append("%s nie ausgelöst (seit Start %d min)" % (t, (now - boot_ts(cfg, now)) // 60))
    return (ROT, "; ".join(bad), len(bad)) if bad else (OK, "%d Uhren schlagen" % n, 0)


# ---------------------------------------------------------------- gui / omni (immun chk_omni)
def pr_gui(cfg, ctx):
    if in_grace(cfg, ctx):
        return OK, "Start-Schonfrist", 0
    code, j = http(cfg["gui_base"] + "/health")
    if code != 200 or not isinstance(j, dict):
        return ROT, "GUI antwortet nicht auf /health (%s)" % code, 0
    if not j.get("omnibrain"):
        return WARN, "GUI laeuft, aber omnibrain=false (Omnipool nicht erreichbar)", 0
    return OK, "GUI ok, omnibrain ok", 1


def pr_omni(cfg, ctx):
    if in_grace(cfg, ctx):
        return OK, "Start-Schonfrist", 0
    code, j = http(cfg["relay_base"] + "/api/waehle", {"klasse": "code"}, {"X-Omnipool": "1"}, timeout=8)
    if code != 200 or not isinstance(j, dict):
        return ROT, "Omnipool über das Relay nicht erreichbar (%s)" % code, 0
    rang = j.get("rang")
    good = [r for r in rang if isinstance(r, dict) and r.get("status") == "ok"] if isinstance(rang, list) else []
    return (OK, "Rang mit %d gesunden Modellen" % len(good), len(good)) if good else (WARN, "Omnipool liefert keinen gesunden Code-Rang", 0)


# ---------------------------------------------------------------- datenbank (immun chk_unified + db-snapshot-pruefen + db-autoritaet)
def _ro(path):
    return sqlite3.connect("file:%s?mode=ro" % quote(path), uri=True, timeout=5)


def pr_datenbank(cfg, ctx):
    db = cfg["db"]
    if not os.path.exists(db):
        return ROT, "unified.db fehlt: %s" % db, 0
    notes = []
    try:
        c = _ro(db)
        try:
            n = c.execute("SELECT count(*) FROM sqlite_master").fetchone()[0]
            if n <= 0:
                return ROT, "unified.db hat keine Tabellen", 0
            if ctx.now() - float(ctx.get("db_qc_ts", 0)) > 6 * 3600:
                deadline = time.time() + 20
                c.set_progress_handler(lambda: 1 if time.time() > deadline else 0, 20000)
                try:
                    qc = c.execute("PRAGMA quick_check(1)").fetchone()[0]
                except sqlite3.OperationalError:
                    qc = "abgebrochen"
                if qc == "abgebrochen":
                    notes.append("quick_check abgebrochen (Last)")
                elif qc != "ok":
                    return ROT, "unified.db quick_check: %s" % scrub_short(qc), 0
                else:
                    ctx.put("db_qc_ts", ctx.now())
        finally:
            c.close()
    except sqlite3.DatabaseError as e:
        return ROT, "unified.db nicht lesbar: %s" % type(e).__name__, 0
    wal = db + "-wal"
    if os.path.exists(wal) and os.path.getsize(wal) > 512 << 20:
        notes.append("WAL %d MB" % (os.path.getsize(wal) >> 20))
    # db-autoritaet: every other file named unified.db must be the SAME inode (symlink) or it is a second authority
    try:
        me = os.stat(db)
    except OSError:
        return ROT, "unified.db fehlt: %s" % db, 0
    others, seen = [], 0
    for root_dir in cfg.get("db_search", []):
        for dp, dns, fns in os.walk(root_dir):
            dns[:] = [d for d in dns if d not in (".git", "node_modules", "__pycache__")]
            if dp[len(root_dir):].count(os.sep) >= 4:
                dns[:] = []
            seen += len(fns)
            if seen > 30000:
                break
            if "unified.db" in fns:
                p = os.path.join(dp, "unified.db")
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                if (st.st_ino, st.st_dev) != (me.st_ino, me.st_dev):
                    others.append("%s (%d Byte)" % (p, st.st_size))
    if others:
        return WARN, "zweite unified.db neben der Autorität: " + ", ".join(others[:3]), len(others)
    return OK, "unified.db lesbar, eine Autorität%s" % (" (" + "; ".join(notes) + ")" if notes else ""), 1 if not notes else 0


def scrub_short(s):
    return re.sub(r"\s+", " ", str(s))[:120]


# ---------------------------------------------------------------- klartext (klartext-pruefen: new plaintext secrets in the DB; values never shown)
KT_PATTERNS = [
    ("sk-Schluessel", re.compile(r"sk-[A-Za-z0-9_\-]{16,}")),
    ("GitHub-Token", re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}")),
    ("Google-Key", re.compile(r"AIza[0-9A-Za-z_\-]{30,}")),
    ("NVIDIA-Key", re.compile(r"nvapi-[A-Za-z0-9_\-]{20,}")),
    ("Slack-Token", re.compile(r"xox[abp]-[A-Za-z0-9\-]{20,}")),
    ("privater Schluessel", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("Passwort/Token", re.compile(r"(?i)\b(?:passwor[dt]|passwd|token|secret|api[_-]?key)\b\s*[=:]\s*([^\s\"',;]{8,})")),
]
KT_PLACEHOLDER = re.compile(r"⟦TRESOR:[^⟧]*⟧")
KT_SKIP_TABLE = re.compile(r"(_fts\w*|_data|_idx|_content|_docsize|_config|_segments|_segdir|_stat)$|^sqlite_")
KT_NACHLAUF = 50
KT_BATCH = 3000


def kt_scan_text(txt):
    txt = KT_PLACEHOLDER.sub(" ", txt)
    out = []
    for kind, rx in KT_PATTERNS:
        for m in rx.finditer(txt):
            if kind == "Passwort/Token":
                v = m.group(1)
                if v[0] in "*[<{(%$" or set(v) <= set("*xX.-_"):
                    continue
            out.append(kind)
    return out


def _kt_tables(c):
    return [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() if not KT_SKIP_TABLE.search(r[0])]


def pr_klartext(cfg, ctx):
    db = cfg["db"]
    if not os.path.exists(db):
        return UNMESSBAR, "keine DB zum Pruefen", 0
    find = json.loads(ctx.get("kt_findings", "{}"))
    t_end = time.time() + 8
    try:
        c = _ro(db)
        try:
            for t in _kt_tables(c):
                if time.time() > t_end:
                    break
                qt = '"%s"' % t.replace('"', '""')
                cols = [r[1] for r in c.execute("PRAGMA table_info(%s)" % qt).fetchall() if any(x in (r[2] or "").upper() for x in ("CHAR", "TEXT", "CLOB", "")) and not (r[2] or "").upper().startswith(("INT", "REAL", "BLOB", "NUM"))]
                if not cols:
                    continue
                wm = int(ctx.get("kt_wm:" + t, 0))
                floor = int(ctx.get("kt_floor:" + t, 0))
                sel = ", ".join('"%s"' % x.replace('"', '""') for x in cols)
                try:
                    rows = c.execute("SELECT rowid, %s FROM %s WHERE rowid > ? ORDER BY rowid LIMIT ?" % (sel, qt), (max(wm - KT_NACHLAUF, floor), KT_BATCH)).fetchall()
                except sqlite3.DatabaseError:
                    continue
                top = wm
                for row in rows:
                    top = max(top, row[0])
                    for col, val in zip(cols, row[1:]):
                        if isinstance(val, str) and len(val) >= 8:
                            for kind in kt_scan_text(val[:20000]):
                                ids = find.setdefault("%s.%s|%s" % (t, col, kind), [])
                                if row[0] not in ids and len(ids) < 500:
                                    ids.append(row[0])
                ctx.put("kt_wm:" + t, top)
        finally:
            c.close()
    except sqlite3.DatabaseError as e:
        return UNMESSBAR, "DB nicht lesbar: %s" % type(e).__name__, 0
    ctx.put("kt_findings", json.dumps(find))
    total = sum(len(v) for v in find.values())
    if not total:
        return OK, "keine Klartext-Geheimnisse in neuen Zeilen", 0
    per = {}
    for k, v in find.items():
        tc, kind = k.split("|")
        per.setdefault(tc, []).append("%s x%d" % (kind, len(v)))
    detail = "%d Klartext-Fund(e), Werte nie gezeigt: %s" % (total, "; ".join("%s (%s)" % (tc, ", ".join(v)) for tc, v in sorted(per.items())[:6]))
    return WARN, detail, total


def klartext_ack(cfg, ctx):
    """acknowledge the open findings: remember the current top rowid of every table as the floor, so only rows written AFTER this are scanned again"""
    try:
        c = _ro(cfg["db"])
        try:
            for t in _kt_tables(c):
                try:
                    top = c.execute('SELECT coalesce(max(rowid),0) FROM "%s"' % t.replace('"', '""')).fetchone()[0]
                except sqlite3.DatabaseError:
                    continue
                ctx.put("kt_floor:" + t, top)
        finally:
            c.close()
    except sqlite3.DatabaseError:
        pass
    ctx.put("kt_findings", "{}")


# ---------------------------------------------------------------- hooks (hook-doppel-pruefen: a hook registered twice, scripts that do not exist, broken settings)
def pr_hooks(cfg, ctx):
    p = cfg["settings"]
    if not os.path.exists(p):
        return ROT, "settings.json fehlt (Hooks weg)", 0
    try:
        s = json.load(open(p))
    except ValueError:
        return ROT, "settings.json ist kein gültiges JSON", 0
    seen, dup, missing, n = {}, [], [], 0
    for ev, groups in (s.get("hooks") or {}).items():
        for g in groups if isinstance(groups, list) else []:
            for h in g.get("hooks", []) if isinstance(g, dict) else []:
                cmd = h.get("command", "") if isinstance(h, dict) else ""
                n += 1
                k = (ev, g.get("matcher", ""), cmd)
                seen[k] = seen.get(k, 0) + 1
                if seen[k] == 2:
                    dup.append("%s: %s" % (ev, cmd[:70]))
                for tok in cmd.split():
                    tok = tok.strip("\"'")
                    if tok.endswith((".py", ".sh")) and (tok.startswith("/") or tok.startswith("~")):
                        tp = os.path.expanduser(tok.replace("~", cfg["home"], 1)) if tok.startswith("~") else tok
                        if not os.path.exists(tp):
                            missing.append(os.path.basename(tok))
    parts = (["doppelt angemeldet: " + "; ".join(dup[:3])] if dup else []) + (["Skript fehlt: " + ", ".join(sorted(set(missing))[:5])] if missing else [])
    return (WARN, "; ".join(parts), len(dup) + len(missing)) if parts else (OK, "%d Hooks, keine Doppelten, alle Skripte da" % n, 0)


# ---------------------------------------------------------------- hook_zeit (zuglimit-pruefen, cut down: hooks losing the race against their time limit)
HOOK_RX = re.compile(r"hook timeout|time limit reached")


def pr_hook_zeit(cfg, ctx):
    p = cfg["hook_log"]
    if not os.path.exists(p):
        return OK, "kein hook.log (nichts zu zählen)", 0
    now = ctx.now()
    try:
        size = os.path.getsize(p)
        with open(p, "rb") as f:
            f.seek(max(0, size - (2 << 20)))
            tail = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return UNMESSBAR, "hook.log nicht lesbar", 0
    n24 = n1 = 0
    for ln in tail:
        if not HOOK_RX.search(ln):
            continue
        try:
            ts = time.mktime(time.strptime(ln[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone
        except ValueError:
            continue
        if now - ts <= 86400:
            n24 += 1
            if now - ts <= 3600:
                n1 += 1
    d = "%d Hook-Zeitlimits in 24 h (%d in der letzten Stunde)" % (n24, n1)
    return (WARN, d + " (Last?)", n24) if n24 > cfg.get("hook_zeit_warn_24h", 60) else (OK, d, n24)


# ---------------------------------------------------------------- speicher (speicher-wache: RAM and disks of the guest)
def pr_speicher(cfg, ctx):
    try:
        mem = {}
        for l in open(cfg["meminfo"]):
            k, v = l.split(":", 1)
            mem[k] = int(v.split()[0]) // 1024
    except (OSError, ValueError):
        return UNMESSBAR, "meminfo nicht lesbar", 0
    avail = mem.get("MemAvailable", 0)
    sev, parts = OK, ["RAM frei %d MB" % avail]
    if avail < 50:
        sev = ROT
    elif avail < 150:
        sev = WARN
    for label, path in (("Daten", cfg["home"]), ("Brain", cfg["brain"]), ("Root", "/")):
        try:
            tot, pct = _df(cfg, path)
        except OSError:
            continue
        parts.append("%s %d%%" % (label, pct))
        if pct >= 98:
            sev = ROT
            parts.append("%s fast voll" % label)
        elif pct >= 95 and sev != ROT:
            sev = WARN
            parts.append("%s voll" % label)
    return sev, ", ".join(parts), avail


# ---------------------------------------------------------------- fluechtig (fluechtig-pruefen: state in the volatile overlay is lost at the next `mgd up`)
def pr_fluechtig(cfg, ctx):
    prefix = cfg.get("fs_root_prefix", "")
    bt = boot_ts(cfg, ctx.now())
    ign = tuple(prefix + i for i in cfg.get("fl_ignore", []))
    found, seen, t_end = [], 0, time.time() + 5
    for d in cfg.get("fl_dirs", []):
        for dp, dns, fns in os.walk(prefix + d):
            dns[:] = [x for x in dns if not os.path.join(dp, x).startswith(ign)]
            for fn in fns:
                seen += 1
                p = os.path.join(dp, fn)
                if seen > 40000 or time.time() > t_end:
                    break
                try:
                    st = os.lstat(p)
                    if not os.path.isfile(p) or os.path.islink(p) or st.st_size < 512 or st.st_mtime < bt:
                        continue
                    with open(p, "rb") as f:
                        if f.read(16) == b"SQLite format 3\x00":
                            found.append(p[len(prefix):])
                except OSError:
                    continue
    if found:
        return WARN, "%d Zustandsdatenbank(en) im flüchtigen Overlay (gehen beim nächsten Start verloren): %s" % (len(found), ", ".join(found[:4])), len(found)
    return OK, "keine SQLite-Zustandsdateien im flüchtigen Overlay (%d Dateien angesehen)" % seen, 0


# ---------------------------------------------------------------- okulus (okulus-wache)
def pr_okulus(cfg, ctx):
    if in_grace(cfg, ctx):
        return OK, "Start-Schonfrist", 0
    code, j = http(cfg["gui_base"] + "/api/gwt/okulus")
    if code != 200 or not isinstance(j, dict) or not isinstance(j.get("organs"), dict):
        return UNMESSBAR, "Okulus-Zustand nicht lesbar (%s)" % code, 0
    bad = ["%s (%s)" % (k, str(v.get("detail", ""))[:30]) for k, v in sorted(j["organs"].items()) if isinstance(v, dict) and v.get("status") == "fehler"]
    return (WARN, "Okulus-Organ im Fehler: " + ", ".join(bad), len(bad)) if bad else (OK, "%d Okulus-Organe ok" % len(j["organs"]), 0)


# ---------------------------------------------------------------- rl2 (retrieval-waechter, cut down: the index exists and is not stale)
def pr_rl2(cfg, ctx):
    d = cfg["rl2_dir"]
    if not os.path.isdir(d):
        return WARN, "RL2-Verzeichnis fehlt: %s" % d, 0
    newest, n = 0.0, 0
    for dp, dns, fns in os.walk(d):
        for fn in fns:
            n += 1
            try:
                newest = max(newest, os.path.getmtime(os.path.join(dp, fn)))
            except OSError:
                pass
            if n > 20000:
                break
    if not n:
        return WARN, "RL2-Index leer", 0
    age = ctx.now() - newest
    if age > cfg.get("rl2_max_age_s", 7 * 86400):
        return WARN, "RL2-Index seit %d Tagen nicht aktualisiert" % (age // 86400), n
    return OK, "RL2-Index da (%d Dateien, jüngste vor %d h)" % (n, age // 3600), n


# ---------------------------------------------------------------- gatter (gatter-pruefen, cut down: which gates are open; code arming is a warning)
def pr_gatter(cfg, ctx):
    h = cfg["home"]
    gates = [("gwt-immune/ARMED", os.path.join(cfg["gwt_flags"], "ARMED"), False), ("gwt-immune/ARMED_CODE", os.path.join(cfg["gwt_flags"], "ARMED_CODE"), True),
             ("immune/ARMED", os.path.join(cfg["immune_state"], "ARMED"), False), ("immun/ARMED", os.path.join(cfg["flags_dir"], "ARMED"), False),
             ("okulus/VORSTUFE_GATE_AN", os.path.join(h, ".machine-god", "okulus", "VORSTUFE_GATE_AN"), False), ("kamera/AN", os.path.join(h, ".mgd", "kamera", "AN"), False)]
    offen = [(n, w) for n, p, w in gates if os.path.exists(p)]
    if not offen:
        return OK, "Gatter: alle zu", 0
    txt = "offen: " + ", ".join(n for n, _ in offen)
    return (WARN, txt + " (Code-Eingriffe scharf)", len(offen)) if any(w for _, w in offen) else (OK, txt, len(offen))


# ---------------------------------------------------------------- selbsttests (selbsttests-waechter: the acceptance tests keep passing)
def pr_selbsttests(cfg, ctx):
    ok, bad, n = 0, [], 0
    for t in cfg.get("tests", []):
        if not os.path.exists(t):
            bad.append(os.path.basename(t) + " (fehlt)")
            continue
        n += 1
        try:
            r = subprocess.run(["nice", "-n", "15", sys.executable, t], capture_output=True, text=True, timeout=300, cwd=os.path.dirname(t) or ".", env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
            if r.returncode == 0:
                ok += 1
            else:
                bad.append("%s (rc=%d)" % (os.path.basename(t), r.returncode))
        except subprocess.TimeoutExpired:
            bad.append(os.path.basename(t) + " (Zeitlimit)")
    return (WARN, "Selbsttest fällt: " + ", ".join(bad), ok) if bad else (OK, "%d Selbsttests bestanden" % ok, ok)


# ---------------------------------------------------------------- the two older immune systems as parts of the one picture
def pr_immune_supervisor(cfg, ctx):
    p = os.path.join(cfg["immune_state"], "status.json")
    try:
        st = json.load(open(p))
    except (OSError, ValueError):
        return ROT, "mgd-immune: kein Status (Supervisor tot oder nie gelaufen)", 0
    if st.get("mode") == "halted":
        return WARN, "mgd-immune angehalten (AUS-Datei)", 0
    age = ctx.now() - float(st.get("ts", 0))
    if age > 90:
        return ROT, "mgd-immune: Status zu alt (%d s), Supervisor hängt oder ist tot" % age, 0
    rot = [u for u, z in (st.get("dienste") or {}).items() if z == "rot"]
    if rot:
        return ROT, "mgd-immune: Dienst im Zustand rot (Circuit offen): " + ", ".join(sorted(rot)), len(rot)
    flap = {}
    for i in st.get("incidents") or []:
        if i.get("event") == "restart" and ctx.now() - float(i.get("ts", 0)) < 86400:
            flap[i.get("service")] = flap.get(i.get("service"), 0) + 1
    flapping = ["%s %dx" % (u, n) for u, n in sorted(flap.items()) if n >= 6]
    if flapping:
        return WARN, "mgd-immune: viele Neustarts in 24 h: " + ", ".join(flapping), sum(flap.values())
    orange = [u for u, z in (st.get("dienste") or {}).items() if z == "orange"]
    if orange:
        return WARN, "mgd-immune startet gerade neu: " + ", ".join(sorted(orange)), len(orange)
    return OK, "mgd-immune ok (%s, %d Dienste gruen)" % (st.get("mode"), len(st.get("dienste") or {})), len(st.get("dienste") or {})


def pr_gwt_immune(cfg, ctx):
    if in_grace(cfg, ctx):
        return OK, "Start-Schonfrist", 0
    code, j = http(cfg["gui_base"] + "/api/gwt/immune", timeout=15)
    if code != 200 or not isinstance(j, dict):
        return ROT, "gwt-immune nicht erreichbar (%s)" % code, 0
    t = (j.get("equilibrium") or {}).get("t")
    if t is None or ctx.now() - float(t) > 600:
        return ROT, "GWT-Immun-Thread tot oder hängt (Gleichgewicht seit %s s nicht aktualisiert)" % ("?" if t is None else int(ctx.now() - float(t))), 0
    if j.get("persona_changed"):
        return WARN, "gwt-immune: Persona-Datei weicht vom gespeicherten Hash ab (Persona geändert)", 1
    if j.get("halted"):
        return WARN, "gwt-immune angehalten (AUS-Datei)", 1
    eq = j.get("equilibrium") or {}
    if (eq.get("queue_fill") or 0) >= 1.0 and (eq.get("inbox_fill") or 0) >= 1.0:
        return WARN, "gwt-immune: Warteschlange und Eingangskorb voll (100 %)", 1
    return OK, "gwt-immune ok (%s)" % j.get("mode"), 1


def pr_doktor(cfg, ctx):
    seen = ctx.doktor_seen()
    if seen is None:
        return OK, "Host-Doktor hat noch nie Kontakt aufgenommen (nicht aktiv oder noch nicht eingespielt)", 0
    age = ctx.now() - float(seen)
    if age > 1800:
        return WARN, "Host-Doktor schweigt seit %d min (er hält MGD von außen gesund)" % (age // 60), age
    return OK, "Host-Doktor zuletzt vor %d min gesehen" % (age // 60), age


def R(name, fn, every_s, herkunft, confirm=2, ladder=None, first_s=0, slow=False):
    return dict(name=name, fn=fn, every_s=every_s, herkunft=herkunft, confirm=confirm, ladder=ladder or [], first_s=first_s, **({"async": True} if slow else {}))


REGISTRY = [
    R("mounts", pr_mounts, 60, "fluechtig-pruefen.sh, db-autoritaet.sh", confirm=1),
    R("dienste", pr_dienste, 30, "immun.py chk_units, betrieb-pruefen.sh", ladder=["restart_units"]),
    R("uhren", pr_uhren, 120, "puls-pruefen.py"),
    R("gui", pr_gui, 30, "immun.py (Gesundheit), mgd-vm-wache"),
    R("omni", pr_omni, 120, "immun.py chk_omni"),
    R("datenbank", pr_datenbank, 300, "immun.py chk_unified, db-snapshot-pruefen.py, db-autoritaet.sh, frank-db-wache"),
    R("klartext", pr_klartext, 900, "klartext-pruefen.py"),
    R("hooks", pr_hooks, 600, "hook-doppel-pruefen.py"),
    R("hook_zeit", pr_hook_zeit, 900, "zuglimit-pruefen.py"),
    R("speicher", pr_speicher, 120, "speicher-wache.py"),
    R("fluechtig", pr_fluechtig, 900, "fluechtig-pruefen.sh"),
    R("okulus", pr_okulus, 300, "okulus-wache"),
    R("rl2", pr_rl2, 1800, "retrieval-waechter"),
    R("gatter", pr_gatter, 300, "gatter-pruefen.sh"),
    R("selbsttests", pr_selbsttests, 6 * 3600, "selbsttests-waechter.py, regressions-waechter.py", confirm=1, first_s=900, slow=True),
    R("immune_supervisor", pr_immune_supervisor, 30, "mgd-immune.py (bestehend)"),
    R("gwt_immune", pr_gwt_immune, 60, "mgd_gwt_immune.py (bestehend)", confirm=3),
    R("doktor", pr_doktor, 300, "Host-Doktor (bin/mgd-doktor)"),
]
