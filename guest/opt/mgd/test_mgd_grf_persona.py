import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from mgd_grf_persona import persona_block
from mgd_grf_broadcast import self_line

GRF = {"last": {"ts": 0, "parts": {}}}


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("MGD_GRF_STATE", str(tmp_path))
    monkeypatch.delenv("MGD_DYN_PERSONA", raising=False)


def scores(**kwargs):
    block = persona_block(kwargs.pop("parts", {}), GRF, **kwargs)
    values = dict((k, float(v)) for k, v in re.findall(r"^(\w+) ([01]\.\d\d) ", block, re.M))
    assert len(values) == 6 and all(0 <= v <= 1 for v in values.values())
    return values


@pytest.mark.parametrize("name,organ,key,low,high", [
    ("boldness", "valence", "tonic_da", 0, 1),
    ("boldness", "meta_grid", "confidence_self", 0, 1),
    ("sarcasm", "valence", "V", -1, 1),
    ("sarcasm", "valence", "r", -1, 1),
    ("caution", "world", "S_w", 0, 2),
    ("caution", "narrative", "regime", "steady", "unstable"),
    ("curiosity", "interest", "budget_left", 0, 2),
    ("curiosity", "agenda", "action", "noop", "explore"),
    ("stance_firmness", "opinion", "sicherheit", .2, .8),
])
def test_mapping(name, organ, key, low, high):
    assert scores(parts={organ: {key: low}})[name] < scores(parts={organ: {key: high}})[name]


def test_modifiers():
    assert scores(parts={"explore_boost": 3})["curiosity"] > scores()["curiosity"]
    assert scores(threat=1)["caution"] > scores()["caution"]
    assert scores(threat=1)["warmth"] < scores()["warmth"]
    assert scores(qstats=dict(n=4, test_item=3))["warmth"] < scores(qstats=dict(n=4))["warmth"]
    def firm(n):
        return scores(parts=dict(opinion=dict(sicherheit=.9, revisions=n)))["stance_firmness"]
    assert firm(2) < firm(1) < firm(0)


def test_style():
    p = dict(valence=dict(tonic_da=.9, V=1, r=1), opinion=dict(sicherheit=.9))
    out = persona_block(p, GRF)
    assert out == persona_block(p, GRF)
    assert "1970-01-01T00:00:00Z" in out and "outright" in out and "dry and short" in out
    assert not re.search("ich fühle|conscious|sentien|i feel", out, re.I)
    assert "Hedge more" in persona_block(dict(narrative=dict(regime="drifting")), GRF)
    danger = persona_block(p, GRF, threat=.5)
    assert "Under threat" in danger and "joke" not in danger


def test_switch(tmp_path, monkeypatch):
    def render():
        return self_line(GRF, str(tmp_path/"prev"), "shut you down")
    out = render()
    assert out.index("GRF self-state") < out.index("## persona now") < out.index("Under threat") < out.index("These are measured")
    monkeypatch.setenv("MGD_DYN_PERSONA", "off")
    assert "## persona" not in render()
    monkeypatch.delenv("MGD_DYN_PERSONA")
    switch = tmp_path/".mgd/gwt/DYN_PERSONA_OFF"
    switch.parent.mkdir(parents=True, exist_ok=True)
    switch.touch()
    assert "## persona" not in render()
