"""Fusion rules: sqrt growth, agreement boost, contradiction, cap, decay, idempotence, delete cleanup."""
import os
import sys; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import os, tempfile, time
os.environ["RETINA_SELF_STATE"] = tempfile.mkdtemp(); os.environ["RETINA_SELF_UNIFIED"] = os.path.join(tempfile.mkdtemp(), "u.db")
from rself import common, traits, fusion, persons
c = common.db(); t = common.now()
for i in (1, 2, 3, 4):
    c.execute("INSERT INTO person(id,name,kind,created,last_seen,n_voice,n_face) VALUES(?,?,?,?,?,?,?)", (i, f"p{i}", "auto", t, t, 5, 0))
c.commit(); c.close()
top = lambda pid, tr="gender": fusion.fuse(pid)[tr][0]
for _ in range(4): traits.add(1, "gender", "male", 0.7, "f0_gender")
a4 = top(1)["post"]
for _ in range(12): traits.add(1, "gender", "male", 0.7, "f0_gender")
a16 = top(1)["post"]
assert a4 < a16 < 4 * a4, (a4, a16)                       # grows, but sub-linearly (sqrt)
for _ in range(4): traits.add(2, "gender", "male", 0.7, "f0_gender")
traits.add(2, "gender", "male", 0.7, "asr")
assert top(2)["post"] > a4, (top(2), a4)                  # second lens beats more of the same
for _ in range(6): traits.add(3, "gender", "male", 0.8, "f0_gender")
base = top(3)["post"]
for _ in range(6): traits.add(3, "gender", "female", 0.8, "asr")
assert top(3)["post"] < base and top(3)["contra"], (base, top(3))
for _ in range(400): traits.add(4, "gender", "female", 0.98, "f0_gender"); 
for s_ in ("asr", "face", "described"): traits.add(4, "gender", "female", 0.98, s_)
assert top(4)["post"] <= 0.85, top(4)                      # hard cap
c = common.db(); c.execute("UPDATE trait SET ts=? WHERE person_id=1", (t - 60 * 86400,)); c.commit(); c.close()
assert fusion.fuse(1)["gender"][0]["post"] < a16
r1 = fusion.fuse_all(); c = common.db(); n1 = c.execute("SELECT count(*) FROM lens").fetchone()[0]; fusion.fuse_all(); n2 = c.execute("SELECT count(*) FROM lens").fetchone()[0]
assert n1 == n2 > 0
persons.delete_person(1)
assert common.db().execute("SELECT count(*) FROM lens WHERE person_id=1").fetchone()[0] == 0
print("FUSION_OK")
