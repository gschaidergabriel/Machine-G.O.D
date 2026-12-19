import json
import os
import stat
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mgd_omni_init as I  # noqa: E402


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(I, "HOME_DIR", str(tmp_path / "omnipool"))
    monkeypatch.setattr(I, "KEYS_FILE", str(tmp_path / "secret" / "brain-keys.env"))
    monkeypatch.setattr(I, "CLIENT_KEY", str(tmp_path / ".secret" / "omni.key"))
    return tmp_path


def settings(env):
    return json.load(open(env / "omnipool" / "settings.json"))


def test_existing_client_key_is_pinned_unchanged_and_never_printed(env, capsys):
    (env / ".secret").mkdir()
    (env / ".secret" / "omni.key").write_text("op-openai-KEEPME123\n")
    assert I.main() == 0
    s = settings(env)
    assert s["harness"]["openai"]["key"] == "op-openai-KEEPME123" and s["harness"]["claude_code"]["key"] == "op-openai-KEEPME123"
    assert s["harness"]["openai"]["an"] and s["harness"]["claude_code"]["an"]
    assert "KEEPME123" not in capsys.readouterr().out
    assert stat.S_IMODE(os.stat(env / "omnipool" / "settings.json").st_mode) == 0o600


def test_missing_client_key_is_generated_mode_600_and_stable_on_rerun(env):
    I.main()
    p = env / ".secret" / "omni.key"
    k1 = p.read_text().strip()
    assert k1.startswith("op-openai-") and stat.S_IMODE(os.stat(p).st_mode) == 0o600
    a1 = settings(env)["app_key"]
    I.main()
    assert p.read_text().strip() == k1 and settings(env)["app_key"] == a1


def test_settings_wiring_and_user_changes_survive(env):
    (env / "omnipool").mkdir()
    (env / "omnipool" / "settings.json").write_text(json.dumps({"app_key": "op-mine", "lauf_min": 7, "slot_aus": ["X_API_KEY"], "harness": {"hermes": {"an": True}}}))
    I.main()
    s = settings(env)
    assert s["app_key"] == "op-mine" and s["lauf_min"] == 7 and s["melden"] is False
    assert s["keys_file"] == I.KEYS_FILE and s["harness"]["hermes"] == {"an": True}
    assert {"X_API_KEY", "GROQ_API_KEY", "GROQ2_API_KEY"} <= set(s["slot_aus"])


def test_keys_file_is_tightened_and_counted_without_values(env, capsys):
    (env / "secret").mkdir()
    kf = env / "secret" / "brain-keys.env"
    kf.write_text("# c\nNVIDIA_API_KEY=nvapi-SECRETVALUE\nMISTRAL_API_KEY=zzSECRET2\n")
    os.chmod(kf, 0o644)
    I.main()
    out = capsys.readouterr().out
    assert stat.S_IMODE(os.stat(kf).st_mode) == 0o600 and "slots=2" in out and "SECRET" not in out


def test_corrupt_settings_are_replaced_not_crashing(env):
    (env / "omnipool").mkdir()
    (env / "omnipool" / "settings.json").write_text("{not json")
    assert I.main() == 0 and settings(env)["harness"]["openai"]["an"] is True
