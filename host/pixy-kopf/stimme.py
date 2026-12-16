"""stimme.py -- Stimme<->Gesicht-Verknuepfung und Stimm-Einlernen des PIXY-Kopfes. Baut auf retina-self (Sprecher-Embedding wespeaker-resnet34, 256-dim, lokal; Personen person_N in self.db).
Dieser Dienst LIEST die Aeusserungen von retina-self (nur lesend) und schreibt in kopf.db: wer sprach (Name laut retina-self) <-> welches Gesicht bewegte gerade den Mund.
Einlernen von Andreas' Stimme (nur auf Befehl `pixy-kopf einlernen`): Mikro-Abschnitte, bei denen genau ein Gesicht (Andreas) im Bild ist und sich sein Mund bewegt -> retina-self voiceid.add(kind=enrol).
Rohton wird nie gespeichert: PCM lebt nur im Arbeitsspeicher, gespeichert werden Vektoren (retina-self-DB 0600)."""
import os
import queue
import sqlite3
import sys
import threading
import time
import traceback

import numpy as np

RSELF = os.path.expanduser("~/retina-self")
SELF_DB = os.path.expanduser("~/.local/share/retina-self/self.db")
MIN_VOTES, MIN_ANTEIL = 4, 0.8
SPRICHT_SCHWELLE = 0.045


def sprecher_im_fenster(verlauf, t0, t1, schwelle=SPRICHT_SCHWELLE):
    """verlauf: Liste (ts, [(tid, pid, kiefer, mund, qual)]). -> (tid, pid, bewegung) des EINEN sprechenden Gesichts im Fenster oder None.
    Genau eines muss deutlich Mundbewegung zeigen und alle anderen deutlich weniger (Faktor 2); sonst keine Aussage (kein Raten)."""
    per = {}
    n_fr = 0
    for ts, lst in verlauf:
        if t0 <= ts <= t1:
            n_fr += 1
            for tid, pid, k, m, q in lst:
                per.setdefault(tid, {"k": [], "m": [], "pid": None})
                if k is not None:                     # nur Bilder mit echten Mundwerten (nicht YuNet-Rueckfall)
                    per[tid]["k"].append(k)
                    per[tid]["m"].append(m or 0.0)
                if pid is not None:
                    per[tid]["pid"] = pid
    if n_fr < 3 or not per:
        return None
    sc = {}
    for tid, v in per.items():
        if len(v["k"]) < max(3, int(0.4 * n_fr)):
            continue
        sc[tid] = float(np.std(v["k"]) + 0.5 * np.std(v["m"]))
    if not sc:
        return None
    best = max(sc, key=sc.get)
    if sc[best] < schwelle:
        return None
    others = [s for t, s in sc.items() if t != best]
    if others and max(others) * 2.0 > sc[best]:
        return None
    # ein Gesicht, das im Fenster nicht oft genug sichtbar war, aber gleichzeitig ein zweites unsicheres existiert -> ebenfalls keine Aussage
    if len(per) > len(sc) and len(sc) == 1 and len(per) >= 2:
        return None
    return best, per[best]["pid"], sc[best]


class Verknuepfer:
    def __init__(self, kopfd, self_db=SELF_DB):
        self.k = kopfd
        self.self_db = self_db
        self.last_id = None
        self.enrol = None

    def _ro(self):
        c = sqlite3.connect("file:%s?mode=ro" % self.self_db, uri=True, timeout=10)
        return c

    def lauf(self):
        while not self.k.stop.is_set():
            try:
                self.takt()
            except Exception:
                traceback.print_exc()
            time.sleep(3.0)

    def owner_name(self):
        try:
            return open(os.path.expanduser("~/.local/share/retina-self/OWNER")).read().strip() or "andreas"
        except OSError:
            return "andreas"

    def takt(self):
        c = self._ro()
        try:
            if self.last_id is None:
                r = c.execute("SELECT COALESCE(MAX(id),0) FROM utterance").fetchone()
                self.last_id = max(0, r[0] - 5)
            rows = c.execute("SELECT id,ts,speaker,score,dur_ms,flags FROM utterance WHERE id>? AND source='mic' ORDER BY id LIMIT 60", (self.last_id,)).fetchall()
        finally:
            c.close()
        for uid, ts, speaker, score, dur, flags in rows:
            self.last_id = uid
            if not dur or "echo" in (flags or ""):
                continue
            self.auswerten(uid, ts, speaker, score or 0.0, dur / 1000.0)

    def auswerten(self, uid, ts, speaker, score, dur_s, jetzt=None):
        k = self.k
        jetzt = jetzt or time.time()
        with k.lock:
            owner = self.owner_name()
            pid = None
            if speaker == owner:
                pid = k.owner
            elif speaker and speaker != "unknown":
                r = k.personen.c.execute("SELECT person_id FROM stimmlink WHERE rself_name=? AND status='fest'", (speaker,)).fetchone()
                pid = r[0] if r else None
            if pid is not None and getattr(k, "blick", None) is not None and jetzt - (ts + dur_s) < 15:
                k.blick.sprecher(pid, jetzt)
            if speaker and speaker != "unknown" and jetzt - (ts + dur_s) < 30:
                anz = k.personen.anzeige(pid) if pid else ("Stimme %s" % speaker)
                k.stimme = (ts + dur_s, anz, float(score), pid)
                if pid:
                    k.personen.c.execute("UPDATE person SET n_stimme=n_stimme+1, last_seen=? WHERE id=?", (jetzt, pid))
                    k.personen.c.commit()
            if k.ziel_sprecher and speaker and speaker != "unknown" and getattr(k, "lerner", None) is not None:
                sf = sprecher_im_fenster(list(k.tracker.verlauf), ts - 0.2, ts + dur_s)
                if sf:
                    k.lerner.sprecher_ergebnis(k.sprecher_faktor, sf[0] == k.ziel_tid)
                    k.sprecher_faktor = k.lerner.faktor()
            if not speaker or speaker == "unknown" or speaker == owner:
                return
            s = sprecher_im_fenster(list(k.tracker.verlauf), ts - 0.2, ts + dur_s)
            if not s or s[1] is None:
                return
            tid, fpid, bew = s
            try:
                k.personen.c.execute("INSERT INTO stimmvote(utt_id,ts,rself_name,person_id,art) VALUES(?,?,?,?,?)", (uid, ts, speaker, fpid, "mund"))
                k.personen.c.commit()
            except sqlite3.IntegrityError:
                return
            self.aktualisiere_link(speaker)

    def aktualisiere_link(self, speaker):
        pc = self.k.personen.c
        rows = pc.execute("SELECT person_id, COUNT(*) FROM stimmvote WHERE rself_name=? GROUP BY person_id ORDER BY 2 DESC", (speaker,)).fetchall()
        tot = sum(n for _, n in rows)
        if not rows:
            return
        best, nb = rows[0]
        status = "fest" if (nb >= MIN_VOTES and nb / tot >= MIN_ANTEIL) else "offen"
        pc.execute("INSERT OR REPLACE INTO stimmlink(rself_name,rself_id,person_id,ja,nein,ts,status) VALUES(?,?,?,?,?,?,?)", (speaker, None, best, nb, tot - nb, time.time(), status))
        pc.commit()
        if status == "fest":
            self.k.personen.log("stimme", best, "%s gehoert zu %s (%d von %d Abschnitten)" % (speaker, self.k.personen.anzeige(best), nb, tot))

    # ------------------------------------------------------------------ Stimme von Andreas einlernen
    def einlernen(self, sekunden, min_clips=3):
        """blockierend (eigener Thread). Fuegt Abschnitte, bei denen Andreas allein im Bild den Mund bewegt, als enrol hinzu."""
        sys.path.insert(0, RSELF)
        from rself import audio, common, voiceid
        k = self.k
        out = queue.Queue()
        ch = audio.Channel("mic", out)
        ch.start()
        t_ende = time.time() + sekunden
        clips, versucht = 0, 0
        st = {"clips": 0, "versucht": 0, "grund": {}}
        self.enrol = st
        try:
            while time.time() < t_ende:
                try:
                    src, t0, pcm = out.get(timeout=1.0)
                except queue.Empty:
                    continue
                dur = len(pcm) / 16000.0
                if dur < 2.0:
                    st["grund"]["zu_kurz"] = st["grund"].get("zu_kurz", 0) + 1
                    continue
                versucht += 1
                with k.lock:
                    v = list(k.tracker.verlauf)
                inwin = [(ts, lst) for ts, lst in v if t0 - 0.2 <= ts <= t0 + dur]
                pids = {pid for _, lst in inwin for _t, pid, *_ in lst}
                max_faces = max(len(lst) for _, lst in inwin)
                if len(inwin) < 3 or max_faces != 1 or not pids <= {k.owner, None}:
                    st["grund"]["nicht_genau_ein_gesicht"] = st["grund"].get("nicht_genau_ein_gesicht", 0) + 1
                    continue
                # Abschnitt als Ganzes zu einer Spur zusammenfassen (Spur-IDs koennen wechseln, es ist immer das eine Gesicht)
                inwin = [(ts, [(0, k.owner, kk, mm, qq) for _t, _p, kk, mm, qq in lst]) for ts, lst in inwin]
                s = sprecher_im_fenster(inwin, t0 - 0.2, t0 + dur, schwelle=0.035)
                if not s:
                    st["grund"]["kein_mundbewegung"] = st["grund"].get("kein_mundbewegung", 0) + 1
                    continue
                if voiceid.add(common.OWNER, pcm, kind="enrol", note="pixy-kopf einlernen %s" % time.strftime("%Y%m%d %H:%M")):
                    clips += 1
                    st["clips"] = clips
                else:
                    st["grund"]["zu_wenig_sprache"] = st["grund"].get("zu_wenig_sprache", 0) + 1
            st["versucht"] = versucht
        finally:
            ch.stop_ev.set()
        st["fertig"] = True
        if clips >= min_clips:
            st["stats"] = voiceid.stats()
            st["verknuepft"] = self.verknuepfe_vorhandene()
        return st

    def verknuepfe_vorhandene(self, schwelle=0.55):
        """Nach dem Einlernen: retina-self-Personen (person_N, automatisch angelegt), deren Stimmvektoren zu Andreas' Einlern-Stimme passen, dem Besitzer zuordnen (nur in kopf.db; retina-self bleibt unveraendert)."""
        sys.path.insert(0, RSELF)
        from rself import common, voiceid
        c = common.db()
        try:
            g = [np.frombuffer(b, np.float32) for (b,) in c.execute("SELECT vec FROM voiceprint WHERE who=? AND kind='enrol' AND backend=?", (common.OWNER, voiceid.DEFAULT_BACKEND))]
            if len(g) < 3:
                return []
            cen = np.mean(g, 0)
            cen = cen / (np.linalg.norm(cen) + 1e-9)
            out = []
            for pid, name in c.execute("SELECT id,name FROM person WHERE kind!='owner'").fetchall():
                vs = [np.frombuffer(b, np.float32) for (b,) in c.execute("SELECT vec FROM personvec WHERE person_id=? AND modality='voice' AND backend=?", (pid, voiceid.DEFAULT_BACKEND))]
                if len(vs) < 3:
                    continue
                m = np.mean(vs, 0)
                m = m / (np.linalg.norm(m) + 1e-9)
                s = float(m @ cen)
                if s >= schwelle:
                    self.k.personen.c.execute("INSERT OR REPLACE INTO stimmlink(rself_name,rself_id,person_id,ja,nein,ts,status) VALUES(?,?,?,?,?,?,?)", (name, pid, self.k.owner, len(vs), 0, time.time(), "fest"))
                    out.append((name, round(s, 3)))
            self.k.personen.c.commit()
            return out
        finally:
            c.close()


def rself_faceprint_saeen(kopfd, n=8):
    """Andreas' Gesichtsvektoren (verteilt aus der geschuetzten Referenz + neuen) als dated Referenz in retina-self (faceprint, who=Besitzer). Nur wenn dort noch keine stehen.
    Danach erkennt retina-self vom Kopf weitergereichte Besitzer-Gesichter (-> passives Stimm-Lernen mit Gesicht)."""
    sys.path.insert(0, RSELF)
    from rself import common, face
    c = common.db()
    try:
        if c.execute("SELECT COUNT(*) FROM faceprint WHERE who=?", (common.OWNER,)).fetchone()[0] > 0:
            return 0
    finally:
        c.close()
    vs = [v for v, _ in kopfd.personen.vecs(kopfd.owner)]
    if not vs:
        return 0
    idx = np.linspace(0, len(vs) - 1, min(n, len(vs))).astype(int)
    for i in idx:
        face.add_ref(vs[i], note="pixy-kopf %s" % time.strftime("%Y%m%d"))
    return len(idx)
