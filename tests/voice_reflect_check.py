#!/usr/bin/env python3
"""U6 acceptance: always-on observation + reflection loop (temp sqlite db, injected clock and sources, live mode irrelevant).
Unit under test: guest/opt/mgd/voice/reflect.py (stdlib only). Contract:
  run_once(db_path, source, now_s, off_flag=None, min_interval_s=60) -> row dict or None
      source() -> {"people":[{"emotion": str, "valence": -1..1, "arousal": 0..1}], "activity": str, "text": str(raw retina line), "frame": bytes|None}
      writes ONE row into table voice_observation(ts INTEGER, n_people INTEGER, mood TEXT, valence REAL, arousal REAL, activity TEXT)
      numbers and short labels only: mood <= 24 chars, activity <= 40 chars; the raw text and any frame are never stored
      returns None (writes nothing, does not even call source) when called again within min_interval_s or when the off_flag file exists
  reflect_once(db_path, llm, now_s, min_obs=3, off_flag=None) -> row dict or None
      llm(summary: str) -> {"change": str, "todo": str}; summary is built from the numbers only (no raw text, <= 600 chars)
      writes table voice_reflection(ts INTEGER, summary TEXT, change TEXT, todo TEXT); None when fewer than min_obs observations are new
  latest_context(db_path, n=3) -> list of observation dicts, newest first (this is what live mode reads)
Marker: VOICE-REFLECT-PASS
"""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from voice_common import load, check, finish, tmpdir  # noqa: E402

rf = load("guest/opt/mgd/voice/reflect.py", "vreflect")
SECRET_TEXT = "SECRET-RETINA-LINE " + "x" * 5000
FRAME = b"\xff\xd8\xff" + b"\x00" * 4096
calls = []


def source():
    calls.append(1)
    return {"people": [{"emotion": "happy", "valence": 0.4, "arousal": 0.5}, {"emotion": "neutral", "valence": 0.0, "arousal": 0.2}],
            "activity": "typing at the desk", "text": SECRET_TEXT, "frame": FRAME}


db = os.path.join(tmpdir(), "obs.db")
flag = os.path.join(tmpdir(), "reflect_off")
t0 = 1_000_000

r = rf.run_once(db, source, t0, flag)
check("first_observation_written", isinstance(r, dict) and r.get("n_people") == 2, str(r))
check("rate_limited_returns_none", rf.run_once(db, source, t0 + 30, flag) is None and len(calls) == 1)
check("second_after_interval", rf.run_once(db, source, t0 + 61, flag) is not None and len(calls) == 2)
rf.run_once(db, source, t0 + 130, flag)
rf.run_once(db, source, t0 + 200, flag)

con = sqlite3.connect(db)
cols = [c[1] for c in con.execute("pragma table_info(voice_observation)")]
check("observation_columns", {"ts", "n_people", "mood", "valence", "arousal", "activity"} <= set(cols), str(cols))
rows = con.execute("select * from voice_observation").fetchall()
check("four_rows", len(rows) == 4, str(len(rows)))
blob = any(isinstance(v, (bytes, bytearray)) for row in rows for v in row)
longtxt = any(isinstance(v, str) and len(v) > 80 for row in rows for v in row)
check("no_blob_no_long_text", not blob and not longtxt)
con.close()
raw = open(db, "rb").read()
check("raw_text_and_frame_not_on_disk", b"SECRET-RETINA-LINE" not in raw and FRAME[:8] not in raw)

# off switch wins
open(flag, "w").close()
n = len(calls)
check("off_flag_blocks_observation", rf.run_once(db, source, t0 + 999, flag) is None and len(calls) == n)
os.remove(flag)

# reflection
seen = []


def llm(summary):
    seen.append(summary)
    return {"change": "more people than before", "todo": "greet the new person first"}


check("reflect_needs_observations", rf.reflect_once(os.path.join(tmpdir(), "empty.db"), llm, t0 + 300) is None and seen == [])
ref = rf.reflect_once(db, llm, t0 + 300, flag)
check("reflection_written", isinstance(ref, dict) and ref.get("change") and ref.get("todo"), str(ref))
check("llm_saw_numbers_only", len(seen) == 1 and len(seen[0]) <= 600 and "SECRET" not in seen[0] and "xxxx" not in seen[0], str(seen)[:200])
check("reflect_not_repeated_without_new_obs", rf.reflect_once(db, llm, t0 + 301, flag) is None and len(seen) == 1)
con = sqlite3.connect(db)
check("reflection_row_stored", con.execute("select count(*) from voice_reflection").fetchone()[0] == 1)
con.close()
open(flag, "w").close()
for k in range(4):
    rf.run_once(db, source, t0 + 1000 + k * 100)
check("reflect_off_flag", rf.reflect_once(db, llm, t0 + 2000, flag) is None)
os.remove(flag)

# live mode context
ctx = rf.latest_context(db, 3)
check("latest_context_newest_first", len(ctx) == 3 and ctx[0]["ts"] >= ctx[1]["ts"] >= ctx[2]["ts"], str(ctx)[:200])
check("latest_context_no_raw", "SECRET" not in str(ctx))

finish("VOICE-REFLECT-PASS", 16)
