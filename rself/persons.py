"""Multi-person voice/face profiles. Assign voice clips and face vectors to persons (enrolled owner + auto-discovered).
No new dependencies; uses voiceid backends for voice, SFace for face. All state in self.db (person, personvec, staging for obs)."""
import os, time, json, numpy as np
from . import common, voiceid, face

JOIN_THRESHOLD = float(os.environ.get("RSELF_JOIN", "0.60"))
NEW_THRESHOLD = float(os.environ.get("RSELF_NEW", "0.40"))
FACE_JOIN = float(os.environ.get("RSELF_FACE_JOIN", "0.363"))
FACE_NEW = float(os.environ.get("RSELF_FACE_NEW", "0.25"))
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
    """Ensure person row for owner kind='owner' exists."""
    owner = common.OWNER
    r = c.execute("SELECT id FROM person WHERE name=? AND kind='owner'", (owner,)).fetchone()
    if r:
        return r[0]
    t = common.now()
    cur = c.execute("INSERT INTO person(name,kind,created,last_seen,n_voice,n_face,note) VALUES(?,?,?,?,?,?,?)",
                    (owner, "owner", t, t, 0, 0, "enrolled owner"))
    return cur.lastrowid


def _get_person_vecs(c, person_id, backend, modality="voice"):
    rows = c.execute("SELECT vec FROM personvec WHERE person_id=? AND backend=? AND modality=?", (person_id, backend, modality)).fetchall()
    return [np.frombuffer(b, np.float32) for (b,) in rows]


def _append_vec(c, person_id, vec, backend, source, modality="voice"):
    t = common.now()
    c.execute("INSERT INTO personvec(person_id,ts,backend,modality,vec,source) VALUES(?,?,?,?,?,?)",
              (person_id, t, backend, modality, vec.tobytes(), source))
    # keep newest MAX_VECS_PER_PERSON per modality
    old = c.execute("SELECT id FROM personvec WHERE person_id=? AND backend=? AND modality=? ORDER BY ts DESC LIMIT -1 OFFSET ?",
                    (person_id, backend, modality, MAX_VECS_PER_PERSON)).fetchall()
    if old:
        ids = [str(r[0]) for r in old]
        c.execute(f"DELETE FROM personvec WHERE id IN ({','.join(ids)})")
    col = "n_voice" if modality == "voice" else "n_face"
    c.execute(f"UPDATE person SET last_seen=?, {col}={col}+1 WHERE id=?", (t, person_id))


def _obs_person(name, person_id, action, score, source):
    common.obs(name, "person_gehoert", f"person={name}", min(0.95, max(0.2, score)),
               evid={"person_id": person_id, "action": action, "score": score, "source": source},
               key=f"person-{person_id}")


def _assign_voice(pcm, source="mic", backend=voiceid.DEFAULT_BACKEND):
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

    owner = common.OWNER
    c = common.db()
    try:
        # 1) enrolled owner verification
        owner_label, owner_score, _ = voiceid.verify(pcm, who=owner, backend=backend, min_margin=0.0)
        if owner_label == owner:
            pid = _ensure_owner_row(c, backend)
            _append_vec(c, pid, vec, backend, source)
            c.commit()
            _obs_person(owner, pid, "matched", owner_score, source)
            return (pid, owner, owner_score, "matched")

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


def _obs_person_seen(name, person_id, action, score, source, modality):
    """Stage a person sighting/hearing observation."""
    art = "person_gesehen" if modality == "face" else "person_gehoert"
    key = f"face-{person_id}" if modality == "face" else f"person-{person_id}"
    common.obs(name, art, f"person={name}", min(0.95, max(0.2, score)),
               evid={"person_id": person_id, "action": action, "score": score, "source": source, "modality": modality},
               key=key)


def _assign_face(vec, source="camera", backend="sface-2021dec"):
    """Match a 128-d SFace embedding to enrolled owner or auto persons.
    Returns (person_id, name, score, action) where action in {'matched','created','ambiguous','skipped'}."""
    v = np.asarray(vec, np.float32).ravel()
    if v.shape[0] != 128:
        return (None, None, 0.0, "skipped")
    v = v / (np.linalg.norm(v) + 1e-9)

    c = common.db()
    try:
        # 1) enrolled owner: compare to all faceprint references for 'gabriel'
        rows = c.execute("SELECT vec FROM faceprint WHERE who=? ORDER BY ts", (common.OWNER,)).fetchall()
        if rows:
            best_owner_score = -1.0
            for (b,) in rows:
                ref = np.frombuffer(b, np.float32)
                s = _cosine(v, ref)
                if s > best_owner_score:
                    best_owner_score = s
            if best_owner_score >= FACE_JOIN:
                pid = _ensure_owner_row(c, backend)
                # rate-limit drift calls to once per 600s
                now = common.now()
                if not hasattr(assign_face, "_last_drift") or now - assign_face._last_drift >= 600:
                    assign_face._last_drift = now
                    try:
                        face.drift(v, who=common.OWNER)
                    except Exception:
                        pass
                _append_vec(c, pid, v, backend, source, modality="face")
                c.commit()
                _obs_person_seen(common.OWNER, pid, "matched", best_owner_score, source, "face")
                return (pid, common.OWNER, best_owner_score, "matched")

        # 2) compare to auto persons (kind != 'owner') with face vectors for this backend
        best_pid, best_name, best_score = None, None, -1.0
        rows = c.execute("SELECT id,name FROM person WHERE kind!='owner'").fetchall()
        for pid, name in rows:
            vecs = _get_person_vecs(c, pid, backend, modality="face")
            if not vecs:
                continue
            cen = _centroid(vecs)
            if cen is None:
                continue
            s = _cosine(v, cen)
            if s > best_score:
                best_pid, best_name, best_score = pid, name, s

        if best_pid is not None and best_score >= FACE_JOIN:
            # rate-limit: at most one vector per person per 5s (but count the sighting)
            now = common.now()
            last_ts_row = c.execute("SELECT MAX(ts) FROM personvec WHERE person_id=? AND backend=? AND modality='face'", (best_pid, backend)).fetchone()
            last_ts = last_ts_row[0] if last_ts_row and last_ts_row[0] is not None else 0
            if now - last_ts >= 5.0:
                _append_vec(c, best_pid, v, backend, source, modality="face")
            else:
                # count sighting without storing vector
                c.execute("UPDATE person SET last_seen=?, n_face=n_face+1 WHERE id=?", (now, best_pid))
            c.commit()
            _obs_person_seen(best_name, best_pid, "matched", best_score, source, "face")
            return (best_pid, best_name, best_score, "matched")

        if best_pid is None or best_score < FACE_NEW:
            t = common.now()
            cur = c.execute("INSERT INTO person(name,kind,created,last_seen,n_voice,n_face,note) VALUES(?,?,?,?,?,?,?)",
                      ("person_tmp", "auto", t, t, 0, 1, "auto face profile"))
            pid = cur.lastrowid
            c.execute("UPDATE person SET name=? WHERE id=?", (f"person_{pid}", pid))
            _append_vec(c, pid, v, backend, source, modality="face")
            c.commit()
            _obs_person_seen(f"person_{pid}", pid, "created", best_score if best_pid else 0.0, source, "face")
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
    # delete trait rows
    c.execute("DELETE FROM trait WHERE person_id=?", (person_id,))
    for tb in ('trait','prior','lens'):
        c.execute(f'DELETE FROM {tb} WHERE person_id=?', (person_id,))
    # delete person row
    n = c.execute("DELETE FROM person WHERE id=?", (person_id,)).rowcount
    # delete staging rows where key='person-<id>' or 'face-<id>' and not promoted
    c.execute("DELETE FROM staging WHERE key=? AND status!='promoted'", (f"person-{person_id}",))
    c.execute("DELETE FROM staging WHERE key=? AND status!='promoted'", (f"face-{person_id}",))
    c.commit(); c.close()
    return n > 0


def _bridge(modality, res):
    """Push a one-line, name-only notice to the Machine God GUI (never audio/transcripts). Failure never affects assignment."""
    try:
        if res[1] and res[3] in ("matched", "created"):
            from . import bridge
            bridge.emit(modality, (bridge.format_voice if modality == "audio" else bridge.format_face)(res[1], res[2]))
    except Exception:
        pass
    return res


def assign_voice(pcm, source="mic", backend=voiceid.DEFAULT_BACKEND):
    return _bridge("audio", _assign_voice(pcm, source, backend))


def assign_face(vec, source="camera", backend="sface-2021dec"):
    return _bridge("video", _assign_face(vec, source, backend))
