import sys; sys.path.insert(0, __file__.rsplit('/tests/', 1)[0])
import os, tempfile, time, sqlite3, json
from fas.stream import Ledger, stream_line

Q, DEFAULT = "What do you check next?", "check:git-status"
HOOK = "check:stop-hook-diagnosis"
picks = {}
for tag in ("open", "closed"):
    runs = []
    for _ in range(5):  # fresh store per run: only the persisted state differs between the two sessions
        with tempfile.TemporaryDirectory() as d:
            led = Ledger(os.path.join(d, "l.sqlite"))
            eid = led.open("I expected the turn to finish cleanly; the stop hook reported an error, cause open", HOOK)
            if tag == "closed":
                led.close(eid, "hook ran, rc=0, effect verified")
            led.c.close(); led = Ledger(os.path.join(d, "l.sqlite"))  # restart between turns
            runs.append(led.choose(Q, DEFAULT, "abc123")[0])
    picks[tag] = runs
assert set(picks["open"]) == {HOOK} and set(picks["closed"]) == {DEFAULT}, picks  # state changes the choice, reproducibly
with tempfile.TemporaryDirectory() as d:
    led = Ledger(os.path.join(d, "l.sqlite")); eid = led.open("x", HOOK)
    try: led.close(eid, "  "); raise SystemExit("closing without evidence must fail")
    except ValueError: pass
    led.choose(Q, DEFAULT, "sha1"); p, text, closed, ev, sha = led.why(1)
    assert (p, closed, sha) == (HOOK, 0, "sha1")  # decision links back to expectation and stream evidence
# stream line: unknown when absent, aged + stale flag when present
assert stream_line("/nonexistent/x.sqlite").startswith("ECA stream unknown")
with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, "e.sqlite"); c = sqlite3.connect(p)
    c.execute("create table eca_state (id integer primary key, sha text, payload text)")
    c.execute("insert into eca_state values (1,'deadbeef00',?)", (json.dumps({"n": 7, "variant": "D", "armed": False, "retry": None, "receipts": [{"A": 1.5, "winner": None}]}),)); c.commit(); c.close()
    l = stream_line(p); assert "step 7" in l and "armed=no" in l and "STALE" not in l, l
    assert "STALE" in stream_line(p, now=time.time() + 500)
print("C19 continuity: open expectation -> 'stop-hook diagnosis' x5, closed -> default x5; stream line:", l[:60])
