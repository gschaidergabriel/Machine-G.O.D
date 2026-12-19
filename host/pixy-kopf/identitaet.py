"""identitaet.py -- Gesichter-Personen, Tracker, Stimm-Verknuepfung und Profil-Zuordnung des PIXY-Kopfes (alles lokal, kopf.db 0600).
Biometrik: nur 128-dim SFace-Vektoren (und Verweise auf retina-self-Stimmprofile); nie Bilder, nie Rohaudio. Keine Netzzugriffe.
Schwellen (SFace, Cosinus; OpenCV-Zoo-Wert 0.363 fuer 'gleiche Person'): JOIN 0.363, NEU 0.28, Andreas sicher 0.55."""
import collections
import json
import math
import os
import sqlite3
import time

import numpy as np

JOIN, NEU, SICHER = 0.363, 0.28, 0.55
TRACK_MAX_ALTER_S = 1.6
MAX_VEC_PRO_PERSON = 60
MIN_QUAL = 0.45
GRUPPEN = ((0, 15), (15, 35), (35, 90))         # Gier-Buckets (Grad, Betrag): frontal / seitlich / stark seitlich

SCHEMA = """
CREATE TABLE IF NOT EXISTS person(id INTEGER PRIMARY KEY, kind TEXT, label TEXT, name TEXT, profile_id INTEGER, created REAL, last_seen REAL, n_face INT DEFAULT 0, n_stimme INT DEFAULT 0, note TEXT);
CREATE TABLE IF NOT EXISTS facevec(id INTEGER PRIMARY KEY, person_id INT, ts REAL, vec BLOB, yaw REAL, qual REAL, quelle TEXT, geschuetzt INT DEFAULT 0);
CREATE INDEX IF NOT EXISTS facevec_p ON facevec(person_id);
CREATE TABLE IF NOT EXISTS stimmlink(rself_name TEXT PRIMARY KEY, rself_id INT, person_id INT, ja INT DEFAULT 0, nein INT DEFAULT 0, ts REAL, status TEXT DEFAULT 'offen');
CREATE TABLE IF NOT EXISTS stimmvote(id INTEGER PRIMARY KEY, utt_id INT UNIQUE, ts REAL, rself_name TEXT, person_id INT, art TEXT);
CREATE TABLE IF NOT EXISTS profilzuordnung(person_id INTEGER PRIMARY KEY, profile_id INT, profil_name TEXT, quelle TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS ereignis(id INTEGER PRIMARY KEY, ts REAL, art TEXT, person_id INT, text TEXT);
"""


def kosinus(a, b):
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


def norm(v):
    v = np.asarray(v, np.float32).ravel()
    return (v / (np.linalg.norm(v) + 1e-9)).astype(np.float32)


def gruppe(yaw):
    a = abs(yaw or 0.0)
    for i, (lo, hi) in enumerate(GRUPPEN):
        if lo <= a < hi:
            return i
    return len(GRUPPEN) - 1


class Personen:
    def __init__(self, pfad):
        self.pfad = pfad
        os.makedirs(os.path.dirname(pfad), mode=0o700, exist_ok=True)
        self.c = sqlite3.connect(pfad, timeout=20, check_same_thread=False)
        self.c.executescript(SCHEMA)
        try:
            os.chmod(pfad, 0o600)
        except OSError:
            pass
        self.cache = None                  # {pid: (matrix Nx128, yaws)} ; wird bei Aenderung verworfen
        self.t_cache = 0

    # ---- Grundlagen
    def person(self, pid):
        r = self.c.execute("SELECT id,kind,label,name,profile_id,created,last_seen,n_face,n_stimme,note FROM person WHERE id=?", (pid,)).fetchone()
        return None if not r else dict(zip(("id", "kind", "label", "name", "profile_id", "created", "last_seen", "n_face", "n_stimme", "note"), r))

    def alle(self):
        return [self.person(r[0]) for r in self.c.execute("SELECT id FROM person ORDER BY id")]

    def anzeige(self, pid):
        p = self.person(pid)
        return None if not p else (p["name"] or p["label"])

    def log(self, art, pid, text):
        self.c.execute("INSERT INTO ereignis(ts,art,person_id,text) VALUES(?,?,?,?)", (time.time(), art, pid, str(text)[:300]))
        self.c.execute("DELETE FROM ereignis WHERE id < (SELECT MAX(id) FROM ereignis) - 2000")
        self.c.commit()

    def owner_id(self):
        r = self.c.execute("SELECT id FROM person WHERE kind='owner' ORDER BY id LIMIT 1").fetchone()
        return r[0] if r else None

    def sicherstellen_owner(self, referenz_npy=None, name="Andreas"):
        """Andreas anlegen und die alte Referenz (28.9., 15 Vektoren) UEBERNEHMEN, geschuetzt (wird nie ueberschrieben/geloescht)."""
        pid = self.owner_id()
        if pid is None:
            t = time.time()
            cur = self.c.execute("INSERT INTO person(kind,label,name,created,last_seen,note) VALUES('owner',?,?,?,?,?)", (name, name, t, t, "Benutzer des Rechners (Andreas)"))
            pid = cur.lastrowid
            self.c.commit()
        if referenz_npy and os.path.exists(referenz_npy) and not self.c.execute("SELECT 1 FROM facevec WHERE person_id=? AND quelle LIKE 'ref-%' LIMIT 1", (pid,)).fetchone():
            refs = np.load(referenz_npy).astype("float32")
            if refs.ndim == 1:
                refs = refs[None, :]
            for v in refs:
                self.c.execute("INSERT INTO facevec(person_id,ts,vec,yaw,qual,quelle,geschuetzt) VALUES(?,?,?,?,?,?,1)", (pid, time.time(), norm(v).tobytes(), None, None, "ref-2026-09-28"))
            self.c.commit()
            self.cache = None
        return pid

    # ---- Vektoren
    def vecs(self, pid):
        return [(np.frombuffer(b, np.float32), y) for b, y in self.c.execute("SELECT vec,yaw FROM facevec WHERE person_id=? ORDER BY id", (pid,))]

    def _lade(self):
        if self.cache is not None and time.time() - self.t_cache < 30:
            return self.cache
        out = {}
        for (pid,) in self.c.execute("SELECT id FROM person").fetchall():
            vs = self.vecs(pid)
            if vs:
                out[pid] = (np.stack([v for v, _ in vs]), [y for _, y in vs])
        self.cache, self.t_cache = out, time.time()
        return out

    def bewerte(self, vec, yaw=None):
        """-> {person_id: score}. Score = max(Mittel der 3 besten, Mittel der 2 besten gleicher Blickrichtung). Posenbewusst: Seitenansichten werden mit Seitenansichten verglichen."""
        v = norm(vec)
        res = {}
        for pid, (M, ys) in self._lade().items():
            s = M @ v
            order = np.argsort(-s)
            alle = float(np.mean(s[order[:3]]))
            g = gruppe(yaw)
            idx = [i for i, y in enumerate(ys) if y is not None and gruppe(y) == g]
            same = float(np.mean(np.sort(s[idx])[-2:])) if len(idx) >= 2 else alle
            res[pid] = max(alle, same)
        return res

    def bester(self, vec, yaw=None):
        r = self.bewerte(vec, yaw)
        if not r:
            return None, 0.0, {}
        pid = max(r, key=r.get)
        return pid, r[pid], r

    def neue_person(self, vec, yaw, qual, quelle="auto"):
        n = self.c.execute("SELECT COUNT(*) FROM person WHERE kind='auto'").fetchone()[0] + 1
        t = time.time()
        # fortlaufende Nummer: groesste vorhandene + 1 (geloeschte/zusammengefuehrte Nummern werden nicht neu vergeben)
        mx = 0
        for (lab,) in self.c.execute("SELECT label FROM person WHERE kind='auto'"):
            try:
                mx = max(mx, int(str(lab).rsplit(" ", 1)[1]))
            except Exception:
                pass
        n = max(n, mx + 1)
        cur = self.c.execute("INSERT INTO person(kind,label,created,last_seen,n_face,note) VALUES('auto',?,?,?,0,?)", ("Person unbekannt %d" % n, t, t, "automatisch aus dem Kamerabild"))
        pid = cur.lastrowid
        self.c.commit()
        self.vec_dazu(pid, vec, yaw, qual, quelle)
        self.log("neu", pid, "Person unbekannt %d angelegt" % n)
        return pid

    def vec_dazu(self, pid, vec, yaw, qual, quelle="auto"):
        self.c.execute("INSERT INTO facevec(person_id,ts,vec,yaw,qual,quelle,geschuetzt) VALUES(?,?,?,?,?,?,0)", (pid, time.time(), norm(vec).tobytes(), yaw, qual, quelle))
        n = self.c.execute("SELECT COUNT(*) FROM facevec WHERE person_id=?", (pid,)).fetchone()[0]
        if n > MAX_VEC_PRO_PERSON:
            # aeltesten NICHT geschuetzten Vektor derselben Blickrichtung weg (Vielfalt bleibt)
            g = gruppe(yaw)
            kand = [(i, y) for i, y in self.c.execute("SELECT id,yaw FROM facevec WHERE person_id=? AND geschuetzt=0 ORDER BY id", (pid,))]
            same = [i for i, y in kand if y is not None and gruppe(y) == g] or [i for i, _ in kand]
            if same:
                self.c.execute("DELETE FROM facevec WHERE id=?", (same[0],))
        self.c.execute("UPDATE person SET last_seen=?, n_face=n_face+1 WHERE id=?", (time.time(), pid))
        self.c.commit()
        self.cache = None

    def sehen(self, pid):
        self.c.execute("UPDATE person SET last_seen=?, n_face=n_face+1 WHERE id=?", (time.time(), pid))

    def zusammenfuehren(self, behalte, weg):
        """alle Vektoren/Stimmlinks/Profil von `weg` auf `behalte`; weg wird geloescht. Andreas (owner) wird nie 'weg'."""
        if behalte == weg:
            return False
        pw = self.person(weg)
        if not pw or pw["kind"] == "owner":
            return False
        self.c.execute("UPDATE facevec SET person_id=? WHERE person_id=?", (behalte, weg))
        self.c.execute("UPDATE stimmlink SET person_id=? WHERE person_id=?", (behalte, weg))
        self.c.execute("UPDATE stimmvote SET person_id=? WHERE person_id=?", (behalte, weg))
        if not self.c.execute("SELECT 1 FROM profilzuordnung WHERE person_id=?", (behalte,)).fetchone():
            self.c.execute("UPDATE profilzuordnung SET person_id=? WHERE person_id=?", (behalte, weg))
        else:
            self.c.execute("DELETE FROM profilzuordnung WHERE person_id=?", (weg,))
        self.c.execute("DELETE FROM person WHERE id=?", (weg,))
        self.c.commit()
        self.cache = None
        self.log("merge", behalte, "%s in %s aufgegangen" % (pw["label"], self.anzeige(behalte)))
        return True

    def aufraeumen_duplikate(self, min_vec=8, schwelle=0.5):
        """auto-Personen mit genug Vektoren, deren Mittelwerte sehr aehnlich sind, zusammenfuehren (aelteste bleibt)."""
        ps = [p for p in self.alle() if p["kind"] == "auto"]
        cen = {}
        for p in ps:
            vs = [v for v, _ in self.vecs(p["id"])]
            if len(vs) >= min_vec:
                cen[p["id"]] = norm(np.mean(vs, 0))
        owner = self.owner_id()
        if owner:
            ov = [v for v, _ in self.vecs(owner)]
            if ov:
                cen[owner] = norm(np.mean(ov, 0))
        ids = sorted(cen)
        n = 0
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                if a in cen and b in cen and self.person(a) and self.person(b) and kosinus(cen[a], cen[b]) >= schwelle:
                    keep, weg = (a, b) if (a == owner or (b != owner and a < b)) else (b, a)
                    if self.zusammenfuehren(keep, weg):
                        n += 1
        return n

    # ---- Benennung / Profil
    def benenne(self, pid, name, profile_id=None, profil_name=None, quelle="andreas"):
        self.c.execute("UPDATE person SET name=? WHERE id=?", (name, pid))
        if profile_id is not None:
            self.c.execute("INSERT OR REPLACE INTO profilzuordnung(person_id,profile_id,profil_name,quelle,ts) VALUES(?,?,?,?,?)", (pid, int(profile_id), profil_name or name, quelle, time.time()))
            self.c.execute("UPDATE person SET profile_id=? WHERE id=?", (int(profile_id), pid))
        self.c.commit()
        self.log("benannt", pid, "%s (Profil %s, %s)" % (name, profile_id, quelle))

    def finde(self, was):
        """'3' | 'Person unbekannt 3' | Name -> id oder None"""
        s = str(was).strip()
        if s.isdigit() and self.person(int(s)):
            return int(s)
        r = self.c.execute("SELECT id FROM person WHERE lower(label)=lower(?) OR lower(name)=lower(?) ORDER BY id LIMIT 1", (s, s)).fetchone()
        return r[0] if r else None


class Track:
    def __init__(self, tid, f, t):
        self.id, self.t_erst, self.t = tid, t, t
        self.box = f["box"]
        self.vecs = collections.deque(maxlen=10)      # (vec, yaw, qual)
        self.jaw = collections.deque(maxlen=60)       # (ts, kiefer, mund)
        self.person_id = None
        self.score = 0.0
        self.owner_score = 0.0
        self.n = 0
        self.gegen = 0
        self.bewertet = 0.0
        self.letzte = f


class Tracker:
    """Verfolgt Gesichter ueber Bilder (ID je Gesicht) und glaettet Abstand/Kopfpose zeitlich."""
    def __init__(self, personen, jetzt=time.time):
        self.p, self.jetzt = personen, jetzt
        self.tracks = {}
        self.next_id = 1
        self.verlauf = collections.deque(maxlen=4000)   # (ts, [(tid, pid, kiefer, mund, qual)])
        self.glatt = {}                                  # tid -> dict(abst, gier, nick, roll, xyz)

    @staticmethod
    def _mitte(b):
        return (b[0] + b[2] / 2.0, b[1] + b[3] / 2.0)

    def _zuordnen(self, faces, t):
        used, out = set(), []
        for f in faces:
            cx, cy = self._mitte(f["box"])
            best, bd = None, 1e9
            for tr in self.tracks.values():
                if tr.id in used or t - tr.t > TRACK_MAX_ALTER_S:
                    continue
                tx, ty = self._mitte(tr.box)
                d = math.hypot(cx - tx, cy - ty) / max(f["box"][2], tr.box[2], 1.0)
                if d < 0.9 and d < bd:
                    best, bd = tr, d
            if best is None:
                best = Track(self.next_id, f, t)
                self.next_id += 1
                self.tracks[best.id] = best
            used.add(best.id)
            out.append((best, f))
        return out

    def update(self, msg):
        """msg = Datagramm des Helfers. -> Liste dict je Gesicht (track, person, score, spricht ...)"""
        t = msg.get("ts") or self.jetzt()
        faces = msg.get("faces") or []
        res = []
        for tr, f in self._zuordnen(faces, t):
            tr.t, tr.box, tr.letzte, tr.n = t, f["box"], f, tr.n + 1
            if f.get("kiefer") is not None:                  # YuNet-Rueckfall liefert keine Mundwerte: nicht als 0 mitteln
                tr.jaw.append((t, f["kiefer"], f.get("mund") or 0.0))
            g = self.glatt.setdefault(tr.id, {})
            for k, a in (("abst", 0.25), ("gier", 0.3), ("nick", 0.3), ("roll", 0.3)):
                v = f.get(k)
                if v is not None:
                    g[k] = v if k not in g else g[k] + a * (v - g[k])
            if f.get("xyz"):
                g["xyz"] = f["xyz"] if "xyz" not in g else [g["xyz"][i] + 0.3 * (f["xyz"][i] - g["xyz"][i]) for i in range(3)]
            vec = f.get("vec")
            if vec is not None and (f.get("qual") or 0) >= MIN_QUAL and abs(f.get("gier") or 0) < 55:
                tr.vecs.append((norm(vec), f.get("gier"), f.get("qual")))
            self._identitaet(tr, t)
            res.append({"track": tr.id, "person_id": tr.person_id, "score": round(tr.score, 3), "box": f["box"], "ts": t})
        for tid in [k for k, tr in self.tracks.items() if t - tr.t > 8.0]:
            self.tracks.pop(tid, None)
            self.glatt.pop(tid, None)
        self.verlauf.append((t, [(r["track"], r["person_id"], f.get("kiefer"), f.get("mund"), f.get("qual") or 0) for r, f in zip(res, faces)]))
        return res

    def _identitaet(self, tr, t):
        """Mehrbild-Mittelung: der Mittelwert der letzten guten Vektoren des Tracks wird gegen die Personen gehalten (statt Einzelbild)."""
        if len(tr.vecs) < 2 or t - tr.bewertet < 0.8:
            return
        tr.bewertet = t
        vs = [v for v, _, _ in tr.vecs]
        ys = [y for _, y, _ in tr.vecs if y is not None]
        mv, my = norm(np.mean(vs, 0)), (float(np.median(ys)) if ys else None)
        pid, sc, alle = self.p.bester(mv, my)
        owner = self.p.owner_id()
        tr.owner_score = alle.get(owner, 0.0) if owner else 0.0
        if pid is not None and sc >= JOIN:
            if tr.person_id in (None, pid):
                tr.person_id, tr.score, tr.gegen = pid, sc, 0
            else:                                                     # Wechsel nur bei klarer Mehrheit ueber mehrere Bewertungen
                tr.gegen += 1
                if tr.gegen >= 3 or sc >= tr.score + 0.15:
                    tr.person_id, tr.score, tr.gegen = pid, sc, 0
            return
        if tr.person_id is not None and tr.person_id in alle and alle[tr.person_id] >= 0.22:
            tr.score = alle[tr.person_id]                              # Kontinuitaet: derselbe Track bleibt dieselbe Person, solange nichts klar widerspricht
            return
        if len(tr.vecs) >= 6 and (pid is None or sc < NEU):
            tr.person_id = self.p.neue_person(mv, my, float(np.mean([q for _, _, q in tr.vecs])))
            tr.score = 0.5

    def lernen(self, tr, f, quelle="passiv"):
        """passives Nachlernen: nur bei sehr sicherem Treffer, guter Qualitaet, frontal/leicht seitlich, Abstand >= 20 s je Blickgruppe."""
        pid = tr.person_id
        if pid is None or tr.score < SICHER or (f.get("qual") or 0) < 0.6 or abs(f.get("gier") or 0) > 40 or not f.get("vec"):
            return False
        g = gruppe(f.get("gier"))
        key = (pid, g)
        last = getattr(self, "_lern_t", {}).get(key, 0)
        if self.jetzt() - last < 20:
            return False
        if not hasattr(self, "_lern_t"):
            self._lern_t = {}
        n_g = sum(1 for (_, y) in self.p.vecs(pid) if y is not None and gruppe(y) == g)
        if n_g >= 20:
            return False
        self._lern_t[key] = self.jetzt()
        self.p.vec_dazu(pid, f["vec"], f.get("gier"), f.get("qual"), quelle)
        return True

    def spricht(self, tr, t0, t1, schwelle=0.05):
        """Mundbewegung des Tracks im Fenster: Standardabweichung des Kiefer-Werts (jawOpen) + Mund-Verhaeltnis. -> (bewegung, n)"""
        ks = [k for ts, k, m in tr.jaw if t0 <= ts <= t1]
        ms = [m for ts, k, m in tr.jaw if t0 <= ts <= t1]
        if len(ks) < 3:
            return 0.0, len(ks)
        return float(np.std(ks) + 0.5 * np.std(ms)), len(ks)
