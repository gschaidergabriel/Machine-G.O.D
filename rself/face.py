"""Appearance over time. The camera layer (sichtd/kamera.py `_eigner`) already enrols an owner SFace embedding (RAM only, ~/vision/owner/emb.npy, 0600)
when sichtd runs with SICHT_EIGNER=1 and the SFace model is present. This module snapshots that embedding as a DATED reference (vector only) and
tracks drift: cosine of the current embedding against every dated reference. No images stored. Needs the SFace model + SICHT_EIGNER=1 (Gabriel's OK)."""
import os, time
import numpy as np
from . import common

OWNER_EMB = os.path.expanduser(os.environ.get("RETINA_SELF_OWNER_EMB", "~/vision/owner/emb.npy"))

def add_ref(vec, who=common.OWNER, note="", backend="sface-2021dec"):
    v = np.asarray(vec, np.float32).ravel(); v = v / (np.linalg.norm(v) + 1e-9)
    c = common.db(); c.execute("INSERT INTO faceprint(who,ts,backend,dim,vec,note) VALUES(?,?,?,?,?,?)", (who, common.now(), backend, len(v), v.tobytes(), note)); c.commit(); c.close()
    common.obs(who, "aussehen_referenz", f"dim={len(v)}", 1.0, evid={"backend": backend, "note": note}, key=f"ref-{note}-{common.now():.0f}", explicit=True)

def drift(vec, who=common.OWNER):
    """cosine to each dated reference (oldest first) and to the mean; stores drift rows + one Retina obs. Returns list[(ref_ts, cos)]."""
    v = np.asarray(vec, np.float32).ravel(); v = v / (np.linalg.norm(v) + 1e-9)
    c = common.db(); rows = c.execute("SELECT ts,vec FROM faceprint WHERE who=? ORDER BY ts", (who,)).fetchall()
    out = [(ts, float(np.frombuffer(b, np.float32) @ v)) for ts, b in rows]
    for ts, cs in out: c.execute("INSERT INTO drift(ts,modality,metric,value,ref_ts) VALUES(?,?,?,?,?)", (common.now(), "face", "cos_to_ref", cs, ts))
    c.commit(); c.close()
    if out: common.obs(who, "aussehen_drift", f"cos_oldest={out[0][1]:.3f} cos_newest={out[-1][1]:.3f} n_ref={len(out)}", out[-1][1], evid={"refs": len(out), "cos_newest": out[-1][1]}, key="face-drift")
    return out

def snapshot_owner(note="auto"):
    """Copy sichtd's current owner embedding as a dated reference. Returns False if sichtd has no owner embedding (not enrolled)."""
    try: v = np.load(OWNER_EMB)
    except Exception: return False
    add_ref(v, note=note); return True
