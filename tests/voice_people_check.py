#!/usr/bin/env python3
"""U7 acceptance: one profile per person + task ledger with owner approval (temp db, no real data).
Unit under test: host/people/people.py (stdlib only). Contract:
  People(db_path, flag_path=None)                    flag_path = the `people_off` file; when it exists nothing new is created
    .ensure_guest(channel, key, name=None) -> pid | None     first contact makes ONE guest profile per (channel, key); None when switched off
    .get(pid) -> {"id","name","role","face_ids","voice_ids","jids","consent","created","last_seen"}
    .link_face(pid, face_id, score) / .link_voice(pid, voice_id, score)   score < 0.80 -> ValueError (no merge below the threshold)
    .link_jid(pid, jid, actor, confirmed_by_owner=False)   actor "owner" ok; anybody else only with confirmed_by_owner=True else PermissionError
    .merge(a, b, actor) -> merge_id (the surviving pid is a); .unmerge(merge_id, actor)   owner only, undo restores b with its links
    .add_emotion(pid, source, label, valence, arousal)     source in {"face","voice","text"}
    .add_event(pid, channel, what)       one line <= 160 chars; a `body=` keyword raises TypeError, longer text ValueError
    .add_voice_summary(pid, f0_median, f0_range, rate, energy)   numbers only
    .add_reflection(pid, text)           <= 600 chars else ValueError
    .context_for(pid) -> dict with numbers and text, never keys named body/transcript/message
    .delete(pid, actor)                  owner only (PermissionError otherwise); removes every row of that person in every table
    .revoke_consent(pid)                 afterwards every add_*/link_* raises people.ConsentError; reads and delete still work
    .add_task(pid, requested_by, request) -> {"id","approval","status"}   requested_by "owner" -> owner_order; anybody else -> pending,
         except money/trading, deleting real data, external sending, system settings from a non-owner -> denied
    .approve(task_id, actor) / .deny(task_id, actor)     owner only; approve sets owner_approved + approved_by_owner_at
    .set_status(task_id, status, evidence=None)         status open|done|failed; done on pending/denied raises PermissionError
    .list_tasks(pid, status=None) -> list of dicts
Marker: PEOPLE-PASS
"""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from voice_common import load, check, finish, tmpdir  # noqa: E402

pm = load("host/people/people.py", "vpeople")


def raises(exc, fn, *a, **k):
    try:
        fn(*a, **k)
    except exc:
        return True
    except Exception as e:  # wrong exception type
        print("   wrong exception:", type(e).__name__, e)
        return False
    return False


d = tmpdir()
flag = os.path.join(d, "people_off")
P = pm.People(os.path.join(d, "people.db"), flag)

# first contact
a = P.ensure_guest("whatsapp", "4366012345678@s.whatsapp.net", "Lena")
a2 = P.ensure_guest("whatsapp", "4366012345678@s.whatsapp.net")
check("first_contact_creates_one_guest", a and a == a2 and P.get(a)["role"] == "guest")
check("jid_attached_at_first_contact", "4366012345678@s.whatsapp.net" in P.get(a)["jids"])
b = P.ensure_guest("room", "face-7", "Besucher")
check("other_key_other_person", b and b != a)
open(flag, "w").close()
check("people_off_creates_nothing", P.ensure_guest("whatsapp", "999@s.whatsapp.net") is None)
os.remove(flag)

# links
P.link_face(a, "f2:12", 0.95)
P.link_voice(a, "voice:3", 0.91)
check("links_stored", P.get(a)["face_ids"] == ["f2:12"] and P.get(a)["voice_ids"] == ["voice:3"])
check("weak_face_match_refused", raises(ValueError, P.link_face, a, "f2:99", 0.5) and "f2:99" not in P.get(a)["face_ids"])
check("jid_by_person_refused", raises(PermissionError, P.link_jid, b, "43660111@s.whatsapp.net", "person"))
P.link_jid(b, "43660111@s.whatsapp.net", "person", confirmed_by_owner=True)
P.link_jid(b, "43660222@s.whatsapp.net", "owner")
check("jid_confirmed_or_owner", set(P.get(b)["jids"]) >= {"43660111@s.whatsapp.net", "43660222@s.whatsapp.net"})

# merge and undo
c = P.ensure_guest("room", "face-8", "Doppelt")
P.link_face(c, "f2:44", 0.9)
check("merge_needs_owner", raises(PermissionError, P.merge, a, c, "person"))
m = P.merge(a, c, "owner")
check("merge_moves_links", "f2:44" in P.get(a)["face_ids"] and P.get(c) is None)
P.unmerge(m, "owner")
check("unmerge_restores", P.get(c) is not None and "f2:44" in P.get(c)["face_ids"] and "f2:44" not in P.get(a)["face_ids"])

# emotions, events, voice numbers, reflection
P.add_emotion(a, "face", "happy", 0.6, 0.5)
P.add_emotion(a, "voice", "tense", -0.2, 0.8)
check("bad_emotion_source", raises(ValueError, P.add_emotion, a, "telepathy", "x", 0, 0))
P.add_event(a, "whatsapp", "asked about the weekend plan")
check("body_keyword_refused", raises(TypeError, P.add_event, a, "whatsapp", "x", body="full message text"))
check("long_event_refused", raises(ValueError, P.add_event, a, "whatsapp", "x" * 400))
P.add_voice_summary(a, 118.0, 42.0, 4.2, 0.31)
P.add_reflection(a, "Talked about the trip. Lena was tense about the deadline. Next time ask earlier how the week went.")
check("long_reflection_refused", raises(ValueError, P.add_reflection, a, "r" * 2000))
ctx = P.context_for(a)
check("context_has_numbers_and_text", isinstance(ctx, dict) and "trip" in str(ctx) and "118" in str(ctx) and "tense" in str(ctx), str(ctx)[:300])
check("context_has_no_body_keys", not any(k in str(ctx).lower() for k in ("'body'", "transcript", "'message'")))

# task ledger
t1 = P.add_task(a, "owner", "open the calendar")
check("owner_order", t1["approval"] == "owner_order" and t1["status"] == "open", str(t1))
t2 = P.add_task(a, a, "send me the shopping list")
check("person_task_pending", t2["approval"] == "pending" and t2["status"] == "open", str(t2))
check("pending_cannot_be_done", raises(PermissionError, P.set_status, t2["id"], "done", "x"))
check("person_cannot_approve", raises(PermissionError, P.approve, t2["id"], "person"))
P.approve(t2["id"], "owner")
row = [t for t in P.list_tasks(a) if t["id"] == t2["id"]][0]
check("owner_approved_recorded", row["approval"] == "owner_approved" and row.get("approved_by_owner_at"), str(row))
P.set_status(t2["id"], "done", "msg-id-4711")
check("done_with_evidence", [t for t in P.list_tasks(a, "done")][0].get("evidence") == "msg-id-4711")
for txt in ("überweise 200 Euro an Andreas", "delete all files in the home folder", "send this document to the customer by email", "ändere die Systemeinstellungen"):
    t = P.add_task(a, a, txt)
    check("forbidden_from_person_denied_" + txt[:10], t["approval"] == "denied" and raises(PermissionError, P.set_status, t["id"], "done", "x"), str(t))
t3 = P.add_task(a, a, "wie wird das Wetter")
P.deny(t3["id"], "owner")
check("denied_stays_denied", raises(PermissionError, P.approve, t3["id"], "owner") or [t for t in P.list_tasks(a) if t["id"] == t3["id"]][0]["approval"] == "denied")
check("list_by_status", all(t["status"] == "open" for t in P.list_tasks(a, "open")) and len(P.list_tasks(a, "open")) >= 2)

# consent
e = P.ensure_guest("room", "face-9", "Widerruf")
P.revoke_consent(e)
check("revoked_blocks_writes", raises(pm.ConsentError, P.add_emotion, e, "face", "happy", 0.1, 0.1) and raises(pm.ConsentError, P.add_reflection, e, "x")
      and raises(pm.ConsentError, P.link_face, e, "f2:1", 0.99) and raises(pm.ConsentError, P.add_task, e, e, "hi"))
check("revoked_still_readable", P.get(e) is not None and P.context_for(e) is not None)

# delete removes every row, owner only
check("delete_needs_owner", raises(PermissionError, P.delete, a, "person") and P.get(a) is not None)
P.delete(a, "owner")
con = sqlite3.connect(os.path.join(d, "people.db"))
left, blobs = 0, 0
for (name,) in con.execute("select name from sqlite_master where type='table'").fetchall():
    cols = [r[1] for r in con.execute("pragma table_info(%s)" % name)]
    types = [r[2].upper() for r in con.execute("pragma table_info(%s)" % name)]
    blobs += types.count("BLOB")
    for col in cols:
        if col in ("pid", "person_id", "id"):
            left += con.execute("select count(*) from %s where %s=?" % (name, col), (a,)).fetchone()[0]
check("delete_removes_every_row", left == 0 and P.get(a) is None, "left=%d" % left)
check("no_blob_columns", blobs == 0)
check("delete_revoked_person", (P.delete(e, "owner") or True) and P.get(e) is None)

finish("PEOPLE-PASS", 45)
