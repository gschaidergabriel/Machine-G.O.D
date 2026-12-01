"""mgd_rl2.py — stands in for the host RL2 (sidecar index, encoder daemon, learning ledger are not in the guest)."""
import sys, os, re, sqlite3, hashlib, math, glob
from collections import Counter

STOP = {"the","and","for","are","but","not","you","all","any","can","had","her","was","one","our","out","day","get","has","him","his","how","its","may","new","now","old","see","two","who","boy","did","let","put","say","she","too","use","der","die","das","und","ein","eine","einer","eines","einem","einen","ist","ich","du","er","sie","es","wir","ihr","mir","dir","dem","den","des","von","zu","mit","auf","für","ist","war","hat","hatte","wird","wurde","kann","könnte","soll","sollte","muss","musste","will","wollte","bei","nach","über","unter","vor","zwischen","durch","ohne","gegen","um","am","im","vom","zum","zur","ins","ans","wenn","dass","als","wie","so","oder","aber","denn","sondern","weil","da","hier","dort","wo","was","wer","welche","welcher","welches","diese","dieser","dieses","jene","jener","jenes","mein","dein","sein","ihr","unser","euer","ihrer","ihren","ihrem","ihres"}

SECRET_RE = re.compile(r'(sk-[a-zA-Z0-9]{20,}|gsk_[a-zA-Z0-9]{20,}|nvapi-[a-zA-Z0-9_-]{20,}|bearer\s+[a-zA-Z0-9._-]{20,}|(api[_\-]?key|token|password|secret)\s*=\s*\S+)', re.I)
WORD_RE = re.compile(r'[a-zäöüß0-9_]{4,}')

def extract_words(text):
    return [w for w in WORD_RE.findall(text.lower()) if w not in STOP]

def doc_id(kind, key):
    return int(hashlib.sha1(f"{kind}:{key}".encode()).hexdigest()[:7], 16)

def load_db_docs(db_path):
    docs = []
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        cur = conn.cursor()
        tables = {
            'fehler': ('id', 'art', 'was_passiert', 'wie_vermieden', 'fehler'),
            'durable_memory': ('memory_id', 'subject', 'value', '', 'memory'),
            'themen_status': ('thema_key', 'thema', 'status_text', '', 'thema'),
            'entityos_arbeitspaket': ('paket_id', 'auftrag', 'ergebnis', '', 'paket'),
            'artikel_suchtext': ('artikel_id', 'titel', 'substr(text,1,300)', '', 'artikel'),
        }
        for table, (id_col, *cols, kind) in tables.items():
            try:
                col_names = ','.join([c for c in cols if c])
                cur.execute(f"SELECT {id_col}, {col_names} FROM {table}")
                for row in cur.fetchall():
                    key = str(row[0])
                    text = ' '.join(str(c) for c in row[1:] if c)
                    if text and not SECRET_RE.search(text):
                        docs.append((kind, key, text))
            except sqlite3.Error:
                pass
        conn.close()
    except Exception:
        pass
    return docs

def load_note_docs():
    docs = []
    base = os.path.expanduser("~/.claude/projects")
    for md in glob.glob(os.path.join(base, "*", "memory", "*.md")):
        try:
            with open(md, 'r', encoding='utf-8') as f:
                text = f.read(600)
            key = os.path.basename(md)
            if text and not SECRET_RE.search(text):
                docs.append(('note', key, text))
        except Exception:
            pass
    return docs

def main():
    if len(sys.argv) < 3 or sys.argv[1] != 'q':
        return
    prompt = ' '.join(sys.argv[2:])
    pwords = set(extract_words(prompt))
    if not pwords:
        return

    all_docs = load_db_docs(os.environ.get('MGD_UNIFIED_DB', os.path.expanduser('~/.local/share/agentzero/unified.db')))
    all_docs += load_note_docs()

    N = len(all_docs)
    df = Counter()
    for _, _, text in all_docs:
        df.update(set(extract_words(text)))

    idf = {w: math.log(1 + N / (1 + df[w])) for w in pwords if w in df}

    results = []
    for kind, key, text in all_docs:
        words = set(extract_words(text))
        matched = pwords & words
        if not matched:
            continue
        if len(matched) >= 2 or any(len(w) >= 8 and df[w] <= 2 for w in matched):
            score = sum(idf.get(w, 0) for w in matched)
            if score > 0:
                snippet = ' '.join(text.split())[:240]
                results.append((score, doc_id(kind, key), snippet, kind))

    for _, did, snippet, kind in sorted(results, key=lambda x: -x[0])[:3]:
        print(f"PASS #{did} | {snippet} | [{kind}]")

if __name__ == '__main__':
    try:
        main()
    except Exception:
        pass
    sys.exit(0)