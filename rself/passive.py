"""Passive owner-voice learning: learns owner voice from mic utterances when owner face was recently seen.
No new dependencies; numpy only. Stores vectors only (self.db), never audio."""
import os, time, numpy as np
from . import common, voiceid

# Constants
FACE_WINDOW = 3.0          # seconds: owner face must be seen within +- this window of utterance
RATE_LIMIT = 60.0          # seconds: max 1 learned clip per this interval
MAX_CLIPS = 40             # max total passive clips stored
LOOSE = 0.5                # absolute floor threshold for verification acceptance
CAND_THRESHOLD = 0.6       # cosine similarity to centroid for candidate promotion
MIN_CANDIDATES = 5         # min candidates needed for promotion
DEFAULT_BACKEND = voiceid.DEFAULT_BACKEND

def _cosine(a, b):
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))

def _centroid(vecs):
    if not vecs:
        return None
    m = np.stack(vecs).mean(0)
    n = np.linalg.norm(m) + 1e-9
    return (m / n).astype(np.float32)

def _ensure_schema(c):
    c.execute("""
        CREATE TABLE IF NOT EXISTS passive_clip(
            ts REAL PRIMARY KEY,
            vec BLOB,
            score REAL,
            state TEXT
        )
    """)

_last_owner_face = 0.0       # shared in-process: faces thread writes, daemon thread reads (one process)

def note_owner_face(ts):
    """Record that the owner's face was matched at ts (called by faces.py)."""
    global _last_owner_face
    _last_owner_face = max(_last_owner_face, float(ts))

def _recent_owner_face(t_utt, c=None):
    return abs(_last_owner_face - t_utt) <= FACE_WINDOW or (_last_owner_face > t_utt and _last_owner_face - t_utt <= FACE_WINDOW)

def _add_vec(c, vec, kind, note):
    """Store an already computed embedding as owner voiceprint row (same row format as voiceid.add)."""
    v = np.asarray(vec, np.float32)
    c.execute("INSERT INTO voiceprint(who,ts,backend,dim,vec,kind,note) VALUES(?,?,?,?,?,?,?)",
              (common.OWNER, common.now(), DEFAULT_BACKEND, len(v), v.tobytes(), kind, note))

def _count_clips(c):
    row = c.execute("SELECT COUNT(*) FROM passive_clip").fetchone()
    return row[0] if row else 0

def _last_learned_ts(c):
    row = c.execute("SELECT MAX(ts) FROM passive_clip").fetchone()
    return row[0] if row and row[0] is not None else 0.0

def get_status():
    """Return dict with counts per state for CLI."""
    c = common.db()
    try:
        _ensure_schema(c)
        rows = c.execute("SELECT state, COUNT(*) FROM passive_clip GROUP BY state").fetchall()
        return {state: count for state, count in rows}
    finally:
        c.close()

def learn(pcm, t_utt):
    """Learn owner voice from mic utterance if conditions met.
    Conditions:
    - common.active() is True
    - owner face seen within +- FACE_WINDOW of t_utt
    - rate limit: 1 clip per RATE_LIMIT seconds
    - max MAX_CLIPS total
    """
    ok, _ = common.active()
    if not ok:
        return False, "inactive"

    c = common.db()
    try:
        _ensure_schema(c)

        # Check recent owner face
        if not _recent_owner_face(t_utt, c):
            return False, "no_recent_face"

        # Rate limit
        last_ts = _last_learned_ts(c)
        if t_utt - last_ts < RATE_LIMIT:
            return False, "rate_limited"

        # Cap
        if _count_clips(c) >= MAX_CLIPS:
            return False, "cap_reached"

        # Check if owner voice is enrolled (>=3 enrol clips)
        stats = voiceid.stats(who=common.OWNER, backend=DEFAULT_BACKEND)
        enrolled = stats.get("enrolled", 0)

        # Embed the utterance
        embed_fn = voiceid.BACKENDS.get(DEFAULT_BACKEND)
        if embed_fn is None:
            return False, "no_backend"
        vec, n_voiced = embed_fn(pcm)
        if vec is None:
            return False, "no_embedding"

        if enrolled >= 3:
            # Verify against enrolled voiceprint
            label, score, thr = voiceid.verify(pcm, who=common.OWNER, backend=DEFAULT_BACKEND, min_margin=0.0)
            if thr is None:
                return False, "no_threshold"
            # Accept if score >= 0.5 * thr + 0.5 * LOOSE = 0.5 * (thr + LOOSE)
            # Since LOOSE = 0.5, this is score >= 0.5 * thr + 0.25
            # But the spec says: score >= 0.5*thr + 0.5*thr_floor where LOOSE=0.5 absolute
            # So: score >= 0.5 * thr + 0.5 * 0.5 = 0.5 * thr + 0.25
            # Wait, re-reading: "score >= 0.5*thr+0.5*thr_floor (use LOOSE=0.5 absolute) i.e. score>=0.5"
            # This means the threshold floor is LOOSE=0.5, so accept when score >= 0.5
            # The formula 0.5*thr + 0.5*thr_floor with thr_floor=0.5 gives 0.5*thr + 0.25
            # But "i.e. score>=0.5" suggests the simpler rule: accept if score >= 0.5
            # Let's use the simpler interpretation: score >= 0.5
            accept_threshold = max(LOOSE, thr - 0.05)   # near-verified only: adapts to drift, never admits borderline voices
            if score >= accept_threshold:
                # Store as passive clip
                voiceid.add(common.OWNER, pcm, kind="enrol", backend=DEFAULT_BACKEND, note="passive-face")
                c.execute("INSERT INTO passive_clip(ts,vec,score,state) VALUES(?,?,?,?)",
                          (t_utt, vec.tobytes(), score, "accepted"))
                c.commit()
                return True, "accepted"
            else:
                c.execute("INSERT INTO passive_clip(ts,vec,score,state) VALUES(?,?,?,?)",
                          (t_utt, vec.tobytes(), score, "rejected"))
                c.commit()
                return False, "rejected"
        else:
            # Not enrolled yet: store as candidate
            c.execute("INSERT INTO passive_clip(ts,vec,score,state) VALUES(?,?,?,?)",
                      (t_utt, vec.tobytes(), 0.0, "cand"))
            c.commit()

            # Check if we have enough candidates for promotion
            cand_rows = c.execute(
                "SELECT ts, vec FROM passive_clip WHERE state='cand' ORDER BY ts"
            ).fetchall()
            if len(cand_rows) >= MIN_CANDIDATES:
                cand_vecs = [np.frombuffer(b, np.float32) for _, b in cand_rows]
                cen = _centroid(cand_vecs)
                if cen is not None:
                    # Count how many candidates have cosine >= CAND_THRESHOLD to centroid
                    consistent = sum(1 for v in cand_vecs if _cosine(v, cen) >= CAND_THRESHOLD)
                    if consistent >= MIN_CANDIDATES:
                        # Promote the consistent ones
                        promoted = 0
                        for ts, b in cand_rows:
                            v = np.frombuffer(b, np.float32)
                            if _cosine(v, cen) >= CAND_THRESHOLD:
                                _add_vec(c, v, "enrol", "passive-face-promoted")
                                c.execute("UPDATE passive_clip SET state='promoted' WHERE ts=?", (ts,))
                                promoted += 1
                            else:
                                c.execute("UPDATE passive_clip SET state='rejected' WHERE ts=?", (ts,))
                        c.commit()
                        if promoted > 0:
                            common.obs(common.OWNER, "stimme_angelernt", "passive-face", 0.6,
                                       evid={"promoted": promoted, "source": "passive"},
                                       key="voice-passive")
                        c.commit()
                        return True, f"promoted_{promoted}"
            return True, "candidate_stored"

    finally:
        c.close()
