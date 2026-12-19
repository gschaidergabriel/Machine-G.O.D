#!/usr/bin/env python3
"""mgd_rueckgriff: context choice and recall for the pre-stage family, mechanical (no model, no network). Ports of the host's vorraum/kontext.py + uu_pool.bewerten (candidate choice), rueckgriff.py (what free helpers
did comes back into every session) and raum_brief.py (what a session already knows, read from its own transcript).
  waehle(prompt, cands)            the few candidates that really fit: BM25-like weight with IDF over the candidates, COVERAGE of the query (share of its terms found), near-duplicates count once, short extracts,
                                   secrets redacted. Used as the fallback when the thinking pre-stage (a model) gave nothing, so the main layer still gets chosen context instead of everything.
  Ledger(get, put)                 runs of free helpers (Mund draft, agent, review) in a bounded list; briefing(sid) hands every session each run ONCE (cursor per session; a new session gets the last 24 h), in the first person
                                   with measured facts: file exists / size / sha8 / python parses (only inside the allowed roots); the helper's own claim is always marked 'ungeprueft'.
  brief_aus_transcript(path)       task, current request, touched files, last commands from the tail of a Claude Code transcript (jsonl); tool results, system reminders and secrets stay out; cached by (size, mtime).
Everything it produces is DATA for the thinker, never an order. Spec: docs/umzug/weitere-vorstufen.md. Tests: test_mgd_rueckgriff.py."""
import ast, hashlib, json, math, os, re, time
import mgd_gwt_router as R

EXTRACT, LINE_MAX, LEDGER_MAX, DAY_S, TEXT_MAX = 80, 300, 50, 86400, 200
STOP = frozenset("the and for are but not you all any can had her was one our out get has him his how its may new now old see two who did does this that with from have they will your what when where which "
                 "der die das und ist nicht ein eine mit fuer auf wie was bitte warum dem den des von zu im in am an es sich auch noch nur aber oder wenn dann sind wird hat habe haben kann kannst soll".split())
TOK = re.compile(r"[a-zäöüß0-9_]{3,}")


def redact(text):
    return R._SECRET.sub("[redacted]", str(text or ""))


def _tokens(text):
    return [w for w in dict.fromkeys(TOK.findall(redact(text).lower())) if w not in STOP and not w.isdigit()]


def _match(q, tokens):
    """a query term matches a document term when equal or when one is the prefix of the other (>= 4 letters: German endings, plurals)"""
    for t in tokens:
        if t == q or (len(q) >= 4 and len(t) >= 4 and (t.startswith(q) or q.startswith(t))):
            return True
    return False


def _jaccard(a, b):
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a | b else 0.0


def waehle(prompt, cands, k=3, min_cover=0.3, dup=0.8):
    """-> {'picked': [{'id','text','score','cover'}], 'dropped': {'dup','low'}, 'line', 'entlastung': {'in_chars','out_chars'}}; never raises"""
    out = {"picked": [], "dropped": {"dup": 0, "low": 0}, "line": "", "entlastung": {"in_chars": 0, "out_chars": 0}}
    try:
        q = _tokens(prompt)
        docs = [(str(c["id"]), str(c.get("text") or c.get("payload") or "")) for c in (cands or []) if isinstance(c, dict) and c.get("id") is not None]
        if not q or not docs:
            return out
        toks = [_tokens(t) for _, t in docs]
        n = len(docs)
        idf = {w: math.log(1 + (n - sum(_match(w, t) for t in toks) + 0.5) / (sum(_match(w, t) for t in toks) + 0.5)) for w in q}
        scored = []
        for (cid, text), t in zip(docs, toks):
            found = [w for w in q if _match(w, t)]
            scored.append((len(found) / len(q), sum(idf[w] for w in found), cid, text, t))      # coverage = share of the query's terms found (the host's 'Abdeckung'); the weight only orders
        out["entlastung"]["in_chars"] = sum(len(t) for _, t in docs)
        picked = []
        for cover, hit, cid, text, t in sorted(scored, key=lambda s: (-s[0], -s[1], s[2])):
            if cover < min_cover:
                out["dropped"]["low"] += 1
            elif any(_jaccard(t, p[4]) >= dup for p in picked):
                out["dropped"]["dup"] += 1
            elif len(picked) < k:
                picked.append((cover, hit, cid, text, t))
        for cover, hit, cid, text, _t in picked:
            ex = re.sub(r"\s+", " ", redact(text)).strip()
            ex = ex if len(ex) <= EXTRACT else ex[:EXTRACT - 1] + "~"
            out["picked"].append({"id": cid, "text": ex, "score": round(hit, 3), "cover": round(cover, 2)})
        if out["picked"]:
            out["line"] = ("KONTEXT " + " | ".join("%s: %s" % (c["id"], c["text"]) for c in out["picked"]))[:LINE_MAX]
        out["entlastung"]["out_chars"] = sum(len(c["text"]) for c in out["picked"])
    except Exception:                                   # noqa: BLE001
        pass
    return out


def messen(paths, roots=None):
    """measure what a helper says it changed: exists, size, sha8, python parses. Only inside the allowed roots (default: the home directory); the content is never returned"""
    roots = [os.path.realpath(r) for r in (roots or [os.path.expanduser("~")])]
    res = []
    for p in paths or []:
        m = {"pfad": str(p)[:200], "ok": "unlesbar", "bytes": 0, "sha8": ""}
        try:
            rp = os.path.realpath(p)
            if not any(rp == r or rp.startswith(r + os.sep) for r in roots):
                m["ok"] = "ausserhalb"
            elif not os.path.isfile(rp):
                m["ok"] = "fehlt"
            else:
                data = open(rp, "rb").read(2_000_000)
                m.update(bytes=os.path.getsize(rp), sha8=hashlib.sha256(data).hexdigest()[:8], ok="ok")
                if rp.endswith(".py") and m["bytes"] <= 2_000_000:
                    try:
                        ast.parse(data.decode("utf-8", "replace"))
                    except SyntaxError:
                        m["ok"] = "syntax"
        except Exception:                               # noqa: BLE001
            pass
        res.append(m)
    return res


class Ledger:
    def __init__(self, get, put, clock=time.time, roots=None):
        self.get, self.put, self.clock, self.roots = get, put, clock, roots

    def aufzeichnen(self, kind, text, dateien=None):
        """one run of a free helper; the files are measured NOW, the text is the helper's own claim (redacted). Returns the entry or None"""
        try:
            rows = list(self.get("rueckgriff") or [])
            e = {"id": (rows[-1]["id"] + 1) if rows else 1, "t": int(self.clock()), "kind": str(kind)[:20], "text": redact(text)[:TEXT_MAX], "dateien": messen(list(dateien or [])[:6], self.roots)}
            rows.append(e)
            self.put("rueckgriff", rows[-LEDGER_MAX:])
            return e
        except Exception:                               # noqa: BLE001
            return None

    def markiere_gesehen(self, sid):
        """this session produced the newest run itself: it does not need to be told about it"""
        try:
            rows, cur = list(self.get("rueckgriff") or []), dict(self.get("rueckgriff_cursor") or {})
            if rows:
                cur[sid] = rows[-1]["id"]
                self.put("rueckgriff_cursor", dict(list(cur.items())[-200:]))
        except Exception:                               # noqa: BLE001
            pass

    def briefing(self, sid, max_lines=3):
        """-> {'n', 'line'}: the runs this session has not seen yet (a session without a cursor gets the last 24 h), then the cursor moves on"""
        try:
            rows, cur = list(self.get("rueckgriff") or []), dict(self.get("rueckgriff_cursor") or {})
            now = self.clock()
            new = [r for r in rows if (r["id"] > cur[sid] if sid in cur else r["t"] > now - DAY_S)]
            if not new:
                return {"n": 0, "line": ""}
            cur[sid] = rows[-1]["id"]
            self.put("rueckgriff_cursor", dict(list(cur.items())[-200:]))
            parts = []
            for r in new[-max_lines:]:
                f = ", ".join("%s %s%s" % (os.path.basename(d["pfad"]), d["ok"], " %dB #%s" % (d["bytes"], d["sha8"]) if d["ok"] == "ok" else "") for d in r["dateien"][:3])
                parts.append("[%s %s] %s%s" % (r["kind"], time.strftime("%H:%M", time.localtime(r["t"])), r["text"][:90], " (%s)" % f if f else ""))
            return {"n": len(new), "line": ("RUECKGRIFF %d Lauf/Laeufe (ungeprueft, Selbstauskunft der Helfer; Dateien gemessen): " % len(new) + " ; ".join(parts))[:LINE_MAX + 60]}
        except Exception:                               # noqa: BLE001
            return {"n": 0, "line": ""}


def _user_text(msg):
    c = (msg or {}).get("content")
    if isinstance(c, str):
        t = c
    elif isinstance(c, list):
        t = " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    else:
        t = ""
    t = t.strip()
    return "" if (not t or t.startswith("<system-reminder>") or t.startswith("<command-") or "<system-reminder>" in t[:40]) else t


def brief_aus_transcript(path, tail_bytes=262144, cache=None):
    """-> {'aufgabe','aktuell','dateien','befehle','letzte'} from the tail of a Claude Code transcript; never raises; cache {path: ((size, mtime), brief)}"""
    empty = {"aufgabe": "", "aktuell": "", "dateien": [], "befehle": [], "letzte": []}
    try:
        st = os.stat(path)
        key = (st.st_size, int(st.st_mtime))
        if cache is not None and path in cache and cache[path][0] == key:
            return cache[path][1]
        with open(path, "rb") as f:
            f.seek(max(0, st.st_size - tail_bytes))
            raw = f.read().decode("utf-8", "replace")
        lines = raw.splitlines()[1:] if st.st_size > tail_bytes else raw.splitlines()
        users, files, cmds, last = [], [], [], []
        for ln in lines:
            try:
                row = json.loads(ln)
            except ValueError:
                continue
            msg = row.get("message") if isinstance(row, dict) else None
            if not isinstance(msg, dict):
                continue
            if row.get("type") == "user":
                t = _user_text(msg)
                if t:
                    users.append(t)
            elif row.get("type") == "assistant" and isinstance(msg.get("content"), list):
                for b in msg["content"]:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "text" and b.get("text", "").strip():
                        last.append(b["text"].strip())
                    elif b.get("type") == "tool_use":
                        inp = b.get("input") or {}
                        if inp.get("file_path") and b.get("name") in ("Write", "Edit", "NotebookEdit", "MultiEdit"):
                            files.append(str(inp["file_path"]))
                        elif b.get("name") == "Bash" and inp.get("command"):
                            cmds.append(redact(inp["command"])[:80])
        out = {"aufgabe": redact(users[0])[:160] if users else "", "aktuell": redact(users[-1])[:160] if users else "",
               "dateien": list(dict.fromkeys(files))[-8:], "befehle": cmds[-5:], "letzte": [redact(x)[:120] for x in last[-2:]]}
        if cache is not None:
            cache[path] = (key, out)
        return out
    except Exception:                                   # noqa: BLE001
        return empty


def render_brief(b, max_chars=320):
    z = ["SITZUNG aufgabe=%s" % b.get("aufgabe", "")[:90]]
    if b.get("aktuell") and b["aktuell"] != b.get("aufgabe"):
        z.append("aktuell=%s" % b["aktuell"][:70])
    if b.get("dateien"):
        z.append("dateien=" + ",".join(os.path.basename(f) for f in b["dateien"][-4:]))
    if b.get("letzte"):
        z.append("zuletzt=" + b["letzte"][-1][:70])
    return "; ".join(z)[:max_chars]
