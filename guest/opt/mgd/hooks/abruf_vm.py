#!/usr/bin/env python3
"""abruf_vm.py (MGD-Gast): Gegenstueck zu Host ~/.claude/abruf/abruf_hook.py (Titan-Quelle 'abruf_hook': Wissen zur Nutzerfrage).
Lexikalisch (stdlib, kein Netz, kein Modell): (1) Memory-Dateien des Gastes (~/.claude/projects/*/memory/**/*.md, Kopf name/description gewichtet),
(2) Fallback unified.db der VM (durable_memory, nur lesend, nur wenn Dateien nichts liefern). Ohne Treffer: KEINE Ausgabe. Ueberspringt Kurz-/Bestaetigungs-/System-Prompts.
Treffer nur mit Pfad bzw. Tabellen-Quelle (Herkunft nennen). Geheimnis-Muster (Passwort/Token/IBAN) werden nie ausgegeben. Fail-silent, Exit 0, harte Zeitgrenze 2 s.
Umgebung: MGD_MEMORY_GLOB (Tests), MGD_UNIFIED_DB."""
import glob, json, math, os, re, signal, sqlite3, sys

HOME = os.path.expanduser("~")
GLOB = os.environ.get("MGD_MEMORY_GLOB") or os.path.join(HOME, ".claude", "projects", "*", "memory", "**", "*.md")
DB = os.environ.get("MGD_UNIFIED_DB") or os.path.join(HOME, ".local", "share", "agentzero", "unified.db")
UML = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "Ä": "ae", "Ö": "oe", "Ü": "ue"})
WORT = re.compile(r"[a-zA-Z0-9äöüÄÖÜß]+")
BEST = {"ok", "okay", "ja", "jo", "nein", "no", "yes", "danke", "gut", "passt", "super", "weiter", "mach", "los", "genau", "klar", "bitte", "dann", "also", "so", "top", "prima"}
STOP = {"der", "die", "das", "und", "oder", "ich", "du", "wir", "ist", "sind", "war", "mir", "dir", "mit", "von", "fuer", "auf", "ein", "eine", "einen", "was", "wie", "wo", "wer", "zu", "im", "in", "an", "es", "den", "dem", "des", "nicht", "kein", "bitte", "mal", "hast", "habe", "haben", "kannst", "sag", "zeig", "schlag", "nach", "gedaechtnis", "woher", "dass", "wir", "festgelegt", "gilt", "bei", "welchen", "welche", "welcher", "pro", "hat", "gibt", "gab", "wurde", "wird", "mein", "meine", "unser"}
GEHEIM = re.compile(r"password|passwort|token|secret|api[_-]?key|IBAN\s*:?\s*AT\d", re.I)
SKIP = ("<", "/", "[SYSTEM", "Your claude.ai usage limit")
MAX_TREFFER = 2


def toks(t):
    return [w.lower().translate(UML) for w in WORT.findall(t)]


def stamm(w):
    for s in ("ungen", "ung", "ern", "en", "er", "es", "em", "e", "n", "s"):
        if len(w) > len(s) + 3 and w.endswith(s):
            return w[:-len(s)]
    return w


def kopf(text):
    m = re.match(r"---\n(.*?)\n---\n?", text, re.S)
    k = {}
    if m:
        for z in m.group(1).splitlines():
            a, _, b = z.partition(":")
            k[a.strip()] = b.strip()
        text = text[m.end():]
    return k, text


def dateien():
    seen, out = set(), []
    for p in glob.glob(GLOB, recursive=True):
        b = os.path.basename(p)
        if b in ("MEMORY.md", "README.md") or ".bak" in b or p in seen or os.path.islink(p):
            continue
        seen.add(p)
        try:
            if os.path.getsize(p) > 200_000:
                continue
            t = open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        k, body = kopf(t)
        kt = set(map(stamm, toks(" ".join([k.get("name", ""), k.get("description", ""), os.path.basename(p)]))))
        bt = [stamm(w) for w in toks(body)]
        out.append((p, k, kt, set(bt), body))
    return out


def suche_dateien(frage, docs):
    q = {stamm(w) for w in toks(frage) if w not in STOP and len(w) > 2}
    if not q or not docs:
        return []
    n = len(docs)
    df = {w: sum(1 for d in docs if w in d[2] or w in d[3]) for w in q}
    idf = {w: math.log((n + 1) / (df[w] + 0.5)) for w in q if df[w] / n <= 0.30}
    if not idf:
        return []
    gesamt = sum(idf.values())
    res = []
    for p, k, kt, bt, body in docs:
        s = sum(idf[w] * (5.0 if w in kt else 1.0) for w in idf if w in kt or w in bt)
        deck = sum(idf[w] for w in idf if w in kt or w in bt) / gesamt
        kopftreffer = any(w in kt for w in idf)
        if not kopftreffer and sum(1 for w in idf if w in bt) < 3:
            continue                      # text-only hits need >= 3 informative words (long docs contain every common word)
        if deck >= (0.99 if len(idf) <= 3 else 0.5) and s >= (4.0 if kopftreffer else 7.0):
            res.append((s, p, k, body))
    res.sort(key=lambda r: -r[0])
    return res[:MAX_TREFFER]


def suche_db(frage, nur_f1=False):
    q = [w for w in dict.fromkeys(toks(frage)) if w not in STOP and len(w) > 4][:6]
    if not q or not os.path.exists(DB):
        return []
    try:
        c = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=1.0)
        c.execute("PRAGMA query_only=ON")
        w = " OR ".join("(subject LIKE ? OR value LIKE ?)" for _ in q)
        par = [x for t in q for x in ("%" + t + "%",) * 2]
        rows = c.execute("SELECT subject, substr(value,1,240), kind FROM durable_memory WHERE (" + w + ")" + (" AND memory_id LIKE 'f1-%'" if nur_f1 else "") + " ORDER BY ts DESC LIMIT 40", par).fetchall()
        c.close()
    except Exception:
        return []
    out = []
    for sub, val, kind in rows:
        low = (sub + " " + val).lower().translate(UML)
        n = sum(1 for t in q if t in low)
        if (n >= 2 or (n == 1 and len(q) == 1)) and not GEHEIM.search(sub + val):
            out.append((n, sub, val, kind))
    out.sort(key=lambda r: -r[0])
    return [(s_, v_, k_) for _, s_, v_, k_ in out[:2]]


def block(treffer, db):
    z = ["[Wissen aus dem Gedaechtnis des Gastes (gemessen per Stichwortsuche; Quelle nennen; nur Hinweis, vor Gebrauch pruefen)]"]
    for s, p, k, body in treffer:
        if GEHEIM.search(body[:600]) and GEHEIM.search(k.get("description", "")):
            continue
        txt = k.get("description") or " ".join(body.split())[:240]
        z.append("- %s: %s (Datei %s)" % (k.get("name") or os.path.basename(p), txt[:240], p.replace(HOME, "~")))
    for sub, val, kind in db:
        z.append("- DB unified.db/durable_memory [%s] %s: %s" % (kind, sub[:80], " ".join(val.split())))
    return "\n".join(z) if len(z) > 1 else ""


def _stumm(*_):
    raise TimeoutError()


def main():
    signal.signal(signal.SIGALRM, _stumm)
    signal.alarm(2)
    try:
        d = json.loads(sys.stdin.read() or "{}")
        prompt = (d.get("prompt") or "").strip()
        if len(prompt) < 3 or prompt.startswith(SKIP):
            return
        t = toks(prompt)
        if len(t) <= 6 and all(w in BEST for w in t):
            return
        frage = " ".join(prompt.split())
        frage = frage if len(frage) <= 500 else frage[:250] + " " + frage[-250:]
        tr = suche_dateien(frage, dateien())
        db = suche_db(frage, nur_f1=True) if tr else suche_db(frage)   # host-curated f1-* answers also when memory files matched
        text = block(tr, db)
        if text:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": text}}, ensure_ascii=False))
    except BaseException:
        pass
    finally:
        signal.alarm(0)


if __name__ == "__main__":
    main()
    sys.exit(0)
