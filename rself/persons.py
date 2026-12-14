"""Multi-person voice profiles. Assign voice clips to persons (enrolled owner + auto-discovered).
No new dependencies; uses voiceid backends. All state in self.db (person, personvec, staging for obs)."""
import os, time, json, numpy as np
from . import common, voiceid

JOIN_THRESHOLD = float(os.environ.get("RSELF_JOIN", "0.60"))
NEW_THRESHOLD = float(os.environ.get("RSELF_NEW", "0.40"))
MIN_DURATION_S = 2.0
MAX_VECS_PER_PERSON = 30


def _cosine(a, b):
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


def _centroid(vecs):
    if not vecs:
        return None
    m = np.stack(vecs).mean(0)
    n = np.linalg.norm(m) + 1e-9
    return (m / n).astype(np.float32)


def _ensure_owner_row(c, backend):
    """Ensure person row for 'gabriel' kind='owner' exists."""
    r = c.execute("SELECT id FROM person WHERE name='gabriel' AND kind='owner'").fetchone()
    if r:
        return r[0]
    t = common.now()
    c.execute("INSERT INTO person(name,kind,created,last_seen,n_voice,n_face,note) VALUES(?,?,?,?,?,?,?)",
              ("gabriel", "owner", t, t, 0, 0, "enrolled owner"))
    return c.lastrowid


def _get_person_vecs(c, person_id, backend):
    rows = c.execute("SELECT vec FROM personvec WHERE person_id=? AND backend=? AND modality='voice'", (person_id, backend)).fetchall()
    return [np.frombuffer(b, np.float32) for (b,) in rows]


def _append_vec(c, person_id, vec, backend, source):
    t = common.now()
    c.execute("INSERT INTO personvec(person_id,ts,backend,modality,vec,source) VALUES(?,?,?,?,?,?)",
              (person_id, t, backend, "voice", vec.tobytes(), source))
    # keep newest MAX_VECS_PER_PERSON
    old = c.execute("SELECT id FROM personvec WHERE person_id=? AND backend=? AND modality='voice' ORDER BY ts DESC LIMIT -1 OFFSET ?",
                    (person_id, backend, MAX_VECS_PER_PERSON)).fetchall()
    if old:
        ids = [str(r[0]) for r in old]
        c.execute(f"DELETE FROM personvec WHERE id IN ({','.join(ids)})")
    c.execute("UPDATE person SET last_seen=?, n_voice=n_voice+1 WHERE id=?", (t, person_id))


def _obs_person(name, person_id, action, score, source):
    common.obs(name, "person_gehoert", f"person={name}", min(0.95, max(0.2, score)),
               evid={"person_id": person_id, "action": action, "score": score, "source": source},
               key=f"person-{person_id}")


def assign_voice(pcm, source="mic", backend=voiceid.DEFAULT_BACKEND):
    """Embed pcm via voiceid backend; match to enrolled owner or auto persons.
    Returns (person_id, name, score, action) where action in {'matched','created','ambiguous','skipped'}."""
    embed_fn = voiceid.BACKENDS.get(backend)
    if embed_fn is None:
        return (None, None, 0.0, "skipped")
    # require >= 2.0 s of total audio
    dur_s = len(pcm) / 16000.0
    if dur_s < MIN_DURATION_S:
        return (None, None, 0.0, "skipped")
    vec, n_voiced = embed_fn(pcm)
    if vec is None:
        return (None, None, 0.0, "skipped")

    c = common.db()
    try:
        # 1) enrolled owner verification
        owner_label, owner_score, _ = voiceid.verify(pcm, who="gabriel", backend=backend, min_margin=0.0)
        if owner_label == "gabriel":
            pid = _ensure_owner_row(c, backend)
            _append_vec(c, pid, vec, backend, source)
            c.commit()
            _obs_person("gabriel", pid, "matched", owner_score, source)
            return (pid, "gabriel", owner_score, "matched")

        # 2) compare to auto persons (kind != 'owner') with same backend
        best_pid, best_name, best_score = None, None, -1.0
        rows = c.execute("SELECT id,name FROM person WHERE kind!='owner'").fetchall()
        for pid, name in rows:
            vecs = _get_person_vecs(c, pid, backend)
            if not vecs:
                continue
            cen = _centroid(vecs)
            if cen is None:
                continue
            s = _cosine(vec, cen)
            if s > best_score:
                best_pid, best_name, best_score = pid, name, s

        if best_pid is not None and best_score >= JOIN_THRESHOLD:
            _append_vec(c, best_pid, vec, backend, source)
            c.commit()
            _obs_person(best_name, best_pid, "matched", best_score, source)
            return (best_pid, best_name, best_score, "matched")

        if best_pid is None or best_score < NEW_THRESHOLD:
            t = common.now()
            cur = c.execute("INSERT INTO person(name,kind,created,last_seen,n_voice,n_face,note) VALUES(?,?,?,?,?,?,?)",
                      ("person_tmp", "auto", t, t, 1, 0, "auto voice profile"))
            pid = cur.lastrowid
            c.execute("UPDATE person SET name=? WHERE id=?", (f"person_{pid}", pid))
            _append_vec(c, pid, vec, backend, source)
            c.commit()
            _obs_person(f"person_{pid}", pid, "created", best_score if best_pid else 0.0, source)
            return (pid, f"person_{pid}", best_score if best_pid else 0.0, "created")

        # in between -> ambiguous
        return (None, None, best_score, "ambiguous")
    finally:
        c.close()


def list_persons():
    c = common.db()
    rows = c.execute("SELECT id,name,kind,created,last_seen,n_voice,n_face FROM person ORDER BY id").fetchall()
    c.close()
    return rows


def rename(person_id, new_name):
    c = common.db()
    n = c.execute("UPDATE person SET name=? WHERE id=?", (new_name, person_id)).rowcount
    c.commit(); c.close()
    return n > 0


def delete_person(person_id):
    c = common.db()
    # delete personvec rows
    c.execute("DELETE FROM personvec WHERE person_id=?", (person_id,))
    # delete person row
    n = c.execute("DELETE FROM person WHERE id=?", (person_id,)).rowcount
    # delete staging rows where key='person-<id>' and not promoted
    c.execute("DELETE FROM staging WHERE key=? AND status!='promoted'", (f"person-{person_id}",))
    c.commit(); c.close()
    return n > 0
