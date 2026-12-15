import unittest
from omnipool import smallh_router as S


def js(txt=None, tc=None):
    m = {"role": "assistant", "content": txt}
    if tc:
        m["tool_calls"] = tc
    return {"choices": [{"message": m}]}


class T(unittest.TestCase):
    def test_pruefe(self):
        self.assertEqual(S.pruefe({}, js("hello world")), "")
        self.assertEqual(S.pruefe({}, js("  ")), "empty")
        self.assertEqual(S.pruefe({}, js("I'm sorry, but I can't help with that.")), "refusal")
        self.assertEqual(S.pruefe({}, js("abc def ghi " * 12)), "degenerate repetition")
        rf = {"response_format": {"type": "json_object"}}
        self.assertEqual(S.pruefe(rf, js('```json\n{"a": 1}\n```')), "")
        self.assertEqual(S.pruefe(rf, js("not json")), "not valid JSON")
        self.assertEqual(S.pruefe({}, js(None, [{"function": {"name": "f", "arguments": "{bad"}}])), "tool call arguments are not JSON")

    def test_bediene_escalates(self):
        calls, pen = [], []
        answers = {("a", "1"): js("I'm sorry, I can't"), ("b", "2"): js(""), ("c", "3"): js("fine answer")}

        def fetch(cs):
            calls.append(cs[0])
            return (answers[cs[0]], cs[0][0], cs[0][1], 0)
        S.gehirn.kandidaten = lambda c, k, n=6: []
        r, info = S.bediene(None, [("a", "1"), ("b", "2"), ("c", "3")], {}, "code", fetch, lambda p, m: pen.append((p, m)))
        self.assertEqual(r[1], "c")
        self.assertEqual(calls, [("a", "1"), ("b", "2"), ("c", "3")])
        self.assertEqual(pen, [("a", "1"), ("b", "2")])
        self.assertEqual(info["tries"], 3)

    def test_bediene_keeps_best_bad(self):
        S.gehirn.kandidaten = lambda c, k, n=6: []
        r, info = S.bediene(None, [("a", "1")], {}, "code", lambda cs: (js("I'm sorry, I can't"), "a", "1", 0), lambda p, m: None)
        self.assertEqual(r[1], "a")
        self.assertIn("served the best bad answer", info["notes"])


if __name__ == "__main__":
    unittest.main()


def test_zwang_und_rolle():
    from omnipool import smallh_router as r
    assert r.erzwungen("omnipool-auto") and r.erzwungen("nvidia/x") and not r.erzwungen("chatgpt/gpt")
    ob = {"messages": [{"role": "user", "content": "hi"}]}
    o2 = r.rolle_einpraegen(ob, "head")
    assert o2["messages"][0]["role"] == "system" and ob["messages"][0]["role"] == "user"
    o3 = r.rolle_einpraegen({"messages": [{"role": "system", "content": "mine"}, {"role": "user", "content": "x"}]}, "okulus")
    assert o3["messages"][0]["content"].startswith("mine") and r.rolle_einpraegen(o3, "okulus") == o3


def test_wissen_redigiert_und_bleibt_still(tmp_path, monkeypatch):
    from omnipool import wissen as w
    monkeypatch.setattr(w, "DB", str(tmp_path / "none.db"))
    assert w.holen("omnipool key warden") == []
    ob = {"messages": [{"role": "user", "content": "x"}]}
    assert w.einpraegen(ob, "omnipool key warden") is ob
    assert "[redacted]" in w._SECRET.sub("[redacted]", "api_key: abcdef123")
