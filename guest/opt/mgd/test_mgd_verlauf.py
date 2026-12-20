#!/usr/bin/env python3
"""Checks for mgd_verlauf.py: the rolling chat summary (port of the host's vorraum/zusammenfassung.py): HARD MAX in characters, incremental (old summary + new text since an offset), long input is split into chunks
(map) and joined (reduce), secrets are redacted BEFORE anything is sent, tool bodies / system reminders never enter, a failing model keeps the old summary. Written BEFORE the module. Stub model. pytest or standalone (JSON)."""
import json, os, sys, tempfile, traceback
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mgd_verlauf as VL


class KV:
    def __init__(self):
        self.d = {}

    def get(self, k):
        return self.d.get(k)

    def put(self, k, v):
        self.d[k] = v


def mk(replies=None, **kw):
    calls, q, kv = [], list(replies or []), KV()

    def llm(model, system, prompt):
        calls.append({"model": model, "system": system, "prompt": prompt})
        r = q.pop(0) if q else "Zusammenfassung %d." % len(calls)
        if isinstance(r, Exception):
            raise r
        return r
    return VL.Verlauf(llm, kw.pop("picker", lambda: ["m1", "m2"]), kv.get, kv.put, **kw), calls, kv


TURNS = [{"rolle": "user", "text": "Bau das Modul foo."}, {"rolle": "assistant", "text": "Ich lege foo an und teste es."}]


def test_nothing_known_yet_means_empty_and_never_calls_a_model():
    v, calls, _ = mk()
    assert v.holen("s1") == "" and not calls


def test_update_stores_a_summary_within_the_hard_max_and_holen_is_instant():
    v, calls, kv = mk(["x" * 5000], max_chars=300)
    s = v.update("s1", TURNS)
    assert 0 < len(s) <= 300 and v.holen("s1") == s and len(calls) == 1, (len(s), len(calls))


def test_incremental_the_old_summary_goes_in_and_comes_out_updated():
    v, calls, _ = mk(["Erste Fassung.", "Zweite Fassung."])
    v.update("s1", TURNS)
    v.update("s1", [{"rolle": "user", "text": "Jetzt die Doku."}])
    p = json.loads(calls[1]["prompt"])
    assert p["BISHER"] == "Erste Fassung." and "Doku" in json.dumps(p["NEU"]), p
    assert v.holen("s1") == "Zweite Fassung."


def test_long_input_is_split_into_chunks_then_joined():
    v, calls, _ = mk(chunk_chars=400)
    long = [{"rolle": "user", "text": "wort " * 150} for _ in range(4)]               # about 3000 characters
    v.update("s1", long)
    assert len(calls) >= 4, len(calls)                                                 # map: several chunks, then one reduce
    assert "TEILE" in calls[-1]["prompt"], calls[-1]["prompt"][:200]


def test_secrets_are_redacted_before_sending_and_before_storing():
    v, calls, kv = mk(["Der Nutzer nutzt token=abc123SECRET."])
    v.update("s1", [{"rolle": "user", "text": "mein key sk-ABCDEFGHIJKLMNOP und password=hunter2xyz"}])
    sent = json.dumps(calls)
    assert "sk-ABCDEFGH" not in sent and "hunter2xyz" not in sent, sent
    assert "abc123SECRET" not in json.dumps(kv.d) and "abc123SECRET" not in v.holen("s1")


def test_a_failing_model_keeps_the_old_summary_and_rotates():
    v, calls, _ = mk(["Alt."])
    v.update("s1", TURNS)
    v2, calls2, kv2 = mk([RuntimeError("a"), "Neu nach Wechsel."])
    assert v2.update("s1", TURNS) == "Neu nach Wechsel." and [c["model"] for c in calls2] == ["m1", "m2"]
    v3, _, kv3 = mk([RuntimeError("a"), RuntimeError("b")])
    kv3.put("verlauf:s1", {"summary": "Bleibt.", "offset": 0})
    assert v3.update("s1", TURNS) == "Bleibt." and v3.holen("s1") == "Bleibt."
    v4, _, _ = mk([], picker=lambda: [])
    assert v4.update("s1", TURNS) == ""


def _write(path, rows, raw_tail=""):
    with open(path, "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
        f.write(raw_tail)


def test_transcript_reading_takes_only_dialogue_and_moves_the_offset():
    rows = [{"type": "user", "message": {"role": "user", "content": "Frage eins"}},
            {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "Antwort eins"}, {"type": "tool_use", "name": "Bash", "input": {"command": "TOOLBODY"}}]}},
            {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "content": "RESULTBODY"}]}},
            {"type": "user", "message": {"role": "user", "content": "<system-reminder>REMINDER</system-reminder>"}}]
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "t.jsonl")
        _write(p, rows, raw_tail='{"type": "user", "message": {"role": "user", "content": "unfertig')       # a half-written last line
        turns, off = VL.aus_transcript(p, 0)
        assert [t["text"] for t in turns] == ["Frage eins", "Antwort eins"], turns
        assert "TOOLBODY" not in json.dumps(turns) and "RESULTBODY" not in json.dumps(turns) and "REMINDER" not in json.dumps(turns)
        again, off2 = VL.aus_transcript(p, off)
        assert again == [] and off2 == off, (again, off2, off)                          # the half line is not consumed
        with open(p, "a") as f:
            f.write('"}}\n')
        more, _ = VL.aus_transcript(p, off)
        assert [t["text"] for t in more] == ["unfertig"], more
        assert VL.aus_transcript(os.path.join(d, "nope"), 0) == ([], 0)


def test_refresh_is_a_noop_when_nothing_is_new():
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "t.jsonl")
        _write(p, [{"type": "user", "message": {"role": "user", "content": "Hallo"}}])
        v, calls, _ = mk(["S1."])
        assert v.refresh("s1", p) == "S1." and len(calls) == 1
        assert v.refresh("s1", p) == "S1." and len(calls) == 1 and not v.veraltet("s1", p)
        with open(p, "a") as f:
            f.write(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "Hi"}]}}) + "\n")
        assert v.veraltet("s1", p)


def test_no_provider_of_its_own():
    src = open(os.path.join(HERE, "mgd_verlauf.py")).read().lower()
    for bad in ("http://", "https://", "integrate.api.nvidia", "api.openai", "api.anthropic", "groq", "openrouter", "ollama", "llama.cpp", "mund_say", "subprocess"):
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
