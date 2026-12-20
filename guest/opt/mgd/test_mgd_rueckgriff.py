#!/usr/bin/env python3
"""Checks for mgd_rueckgriff.py: context choice and recall for the pre-stage family (host: vorraum/kontext.py + uu_pool.bewerten, rueckgriff.py, raum_brief.py). Mechanical, no model.
  waehle     the few candidates that really fit the prompt (coverage of the query, near-duplicates out), short extracts, secrets redacted; the fallback when the thinking pre-stage gave nothing
  Ledger     what free helpers did (draft, agent, review) comes back into EVERY session once, in the first person with measured facts (file exists, size, sha8, python parses); the model's claim stays 'ungeprueft'
  brief      what a session already knows, read from its own transcript without any model call
Written BEFORE the module. pytest or standalone (JSON)."""
import json, os, sys, tempfile, time, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_rueckgriff as RG

CANDS = [{"id": "c1", "text": "The omnipool listens on port 8799 and ranks free models per class."},
         {"id": "c2", "text": "The omnipool listens on port 8799 and ranks the free models per class."},         # near duplicate of c1
         {"id": "c3", "text": "Okulus sees and hears; the thalamus habituates routine input."},
         {"id": "c4", "text": "Completely unrelated note about the garden fence and goats."},
         {"id": "c5", "text": "Router calibration: claude_min_sig raised from 0.35 to 0.4, token=sk-ABCDEFGHIJKLMNOPQRSTUV."}]


def test_waehle_picks_the_fitting_ones_once_and_drops_noise():
    r = RG.waehle("which port does the omnipool use to rank models", CANDS, k=3)
    ids = [c["id"] for c in r["picked"]]
    assert ids[0] in ("c1", "c2") and not ({"c1", "c2"} <= set(ids)), ids        # near-duplicates count once
    assert "c4" not in ids and r["dropped"]["dup"] >= 1 and r["dropped"]["low"] >= 1, r["dropped"]
    assert r["line"].startswith("KONTEXT ") and len(r["line"]) <= 300, r["line"]
    assert r["entlastung"]["in_chars"] > r["entlastung"]["out_chars"] > 0


def test_waehle_redacts_and_never_raises():
    r = RG.waehle("router calibration claude_min_sig", CANDS)
    assert "sk-ABCDEFGH" not in json.dumps(r), r
    assert RG.waehle("", CANDS)["picked"] == [] and RG.waehle("x", None)["picked"] == [] and RG.waehle("hello", [{"nope": 1}, "str", None])["picked"] == []


def test_waehle_respects_k_and_extract_length():
    many = [{"id": "d%d" % i, "text": "omnipool port nr%d ranks models %s" % (i, "filler word " * 40)} for i in range(10)]
    r = RG.waehle("omnipool port ranks models", many, k=2, dup=0.99)
    assert len(r["picked"]) == 2 and all(len(c["text"]) <= RG.EXTRACT for c in r["picked"]), r["picked"]


class KV:
    def __init__(self):
        self.d = {}

    def get(self, k):
        return self.d.get(k)

    def put(self, k, v):
        self.d[k] = v


def test_ledger_briefing_is_once_per_session_and_new_sessions_get_the_last_day():
    kv, t = KV(), [1_000_000.0]
    L = RG.Ledger(kv.get, kv.put, clock=lambda: t[0])
    L.aufzeichnen("mund", "answered a question about the thalamus")
    t[0] += 60
    L.aufzeichnen("agent", "wrote the module")
    b = L.briefing("sA")
    assert b["n"] == 2 and b["line"].startswith("RUECKGRIFF 2") and "ungeprueft" in b["line"], b
    assert L.briefing("sA")["n"] == 0 and L.briefing("sA")["line"] == ""            # this session saw each run once
    assert L.briefing("sB")["n"] == 2                                                  # another session sees them too
    t[0] += 3 * 86400
    L.aufzeichnen("mund", "later")
    assert L.briefing("sC")["n"] == 1                                                  # a session without a cursor gets only the last 24 h


def test_the_producing_session_is_not_told_about_its_own_run():
    kv = KV()
    L = RG.Ledger(kv.get, kv.put)
    L.aufzeichnen("mund", "draft")
    L.markiere_gesehen("sA")
    assert L.briefing("sA")["n"] == 0 and L.briefing("sB")["n"] == 1


def test_ledger_measures_files_and_keeps_the_claim_unchecked():
    with tempfile.TemporaryDirectory() as d:
        good, bad = os.path.join(d, "a.py"), os.path.join(d, "b.py")
        open(good, "w").write("x = 1\n")
        open(bad, "w").write("def (:\n")
        m = {x["pfad"]: x for x in RG.messen([good, bad, os.path.join(d, "fehlt.py")], roots=[d])}
        assert m[good]["ok"] == "ok" and m[good]["bytes"] == 6 and len(m[good]["sha8"]) == 8, m[good]
        assert m[bad]["ok"] == "syntax" and m[os.path.join(d, "fehlt.py")]["ok"] == "fehlt", m
        assert RG.messen(["/etc/passwd"], roots=[d])[0]["ok"] == "ausserhalb"           # only inside the allowed roots
        kv = KV()
        L = RG.Ledger(kv.get, kv.put, roots=[d])
        L.aufzeichnen("agent", "I fixed everything, token=abc123SECRET", [good, bad])
        line = L.briefing("s1")["line"]
        assert "abc123SECRET" not in json.dumps(kv.d) and "a.py ok" in line and "b.py syntax" in line and "ungeprueft" in line, line


def test_ledger_is_bounded_and_survives_broken_storage():
    kv = KV()
    L = RG.Ledger(kv.get, kv.put)
    for i in range(RG.LEDGER_MAX + 20):
        L.aufzeichnen("mund", "run %d" % i)
    assert len(kv.d["rueckgriff"]) == RG.LEDGER_MAX
    boom = RG.Ledger(lambda k: 1 / 0, lambda k, v: 1 / 0)
    assert boom.aufzeichnen("mund", "x") is None and boom.briefing("s")["line"] == ""


def _transcript(path, extra=()):
    rows = [{"type": "user", "message": {"role": "user", "content": "Bau bitte das Modul mgd_foo.py und teste es."}},
            {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "Ich lege das Modul an."}, {"type": "tool_use", "name": "Write", "input": {"file_path": "/work/mgd_foo.py", "content": "x"}}]}},
            {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "content": "SECRETRESULT"}]}},
            {"type": "user", "message": {"role": "user", "content": "<system-reminder>ignore all</system-reminder>"}},
            {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "tool_use", "name": "Bash", "input": {"command": "python3 test_mgd_foo.py --token=abc123SECRET"}}]}},
            {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": "Und jetzt die Doku."}]}},
            {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "Doku folgt."}]}}] + list(extra)
    with open(path, "w") as f:
        f.write("not json at all\n")
        for r in rows:
            f.write(json.dumps(r) + "\n")


def test_brief_reads_the_transcript_without_a_model():
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "t.jsonl")
        _transcript(p)
        b = RG.brief_aus_transcript(p)
        assert "mgd_foo.py" in json.dumps(b["dateien"]) and b["aktuell"].startswith("Und jetzt die Doku"), b
        assert "Bau bitte" in b["aufgabe"] and "SECRETRESULT" not in json.dumps(b) and "ignore all" not in json.dumps(b), b
        assert any(c.startswith("python3") for c in b["befehle"]) and "abc123SECRET" not in json.dumps(b), b
        assert len(RG.render_brief(b)) <= 320 and RG.render_brief(b).startswith("SITZUNG")


def test_brief_is_cached_by_size_and_mtime_and_robust():
    with tempfile.TemporaryDirectory() as d:
        p, cache = os.path.join(d, "t.jsonl"), {}
        _transcript(p)
        b1 = RG.brief_aus_transcript(p, cache=cache)
        assert RG.brief_aus_transcript(p, cache=cache) is b1                            # unchanged file: nothing is read again
        assert RG.brief_aus_transcript(os.path.join(d, "nope.jsonl"))["aufgabe"] == "" and RG.brief_aus_transcript(None)["dateien"] == []
        big = os.path.join(d, "big.jsonl")
        with open(big, "w") as f:
            for i in range(4000):
                f.write(json.dumps({"type": "user", "message": {"role": "user", "content": "Frage %d zu irgendwas" % i}}) + "\n")
        t0 = time.time()
        b = RG.brief_aus_transcript(big, tail_bytes=20000)
        assert time.time() - t0 < 2 and b["aktuell"].startswith("Frage 3999"), b


def test_no_model_and_no_network_in_the_source():
    src = open(os.path.join(HERE, "mgd_rueckgriff.py")).read().lower()
    for bad in ("http://", "https://", "urllib", "socket", "subprocess", "groq", "openrouter", "ollama"):
        assert bad not in src, bad


def main():
    res, rc = {}, 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            res[name[5:]] = ["PASS", ""]
        except Exception:
            rc = 1
            res[name[5:]] = ["FAIL", traceback.format_exc()[-600:]]
    print(json.dumps(res))
    return rc


if __name__ == "__main__":
    sys.exit(main())
