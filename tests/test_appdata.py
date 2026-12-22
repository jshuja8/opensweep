import json

import pytest

from opensweep import appdata


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(appdata, "data_dir", lambda: tmp_path / "OpenSweep")
    return tmp_path / "OpenSweep"


def test_defaults_when_nothing_saved():
    assert appdata.load_settings() == appdata.DEFAULT_SETTINGS


def test_settings_round_trip():
    s = appdata.load_settings()
    s["theme"] = "dark"
    appdata.save_settings(s)
    assert appdata.load_settings()["theme"] == "dark"


def test_corrupt_or_wrong_typed_settings_fall_back(isolated):
    isolated.mkdir(parents=True)
    (isolated / "settings.json").write_text('{"theme": "purple", "force": "yes"')  # broken JSON
    assert appdata.load_settings() == appdata.DEFAULT_SETTINGS
    (isolated / "settings.json").write_text(json.dumps({"theme": "neon", "force": "yes"}))
    s = appdata.load_settings()
    assert s["theme"] == "light" and s["force"] is False


def test_history_is_capped_and_clearable():
    for i in range(appdata.HISTORY_LIMIT + 5):
        appdata.append_history({"freed_bytes": i})
    h = appdata.load_history()
    assert len(h) == appdata.HISTORY_LIMIT and h[-1]["freed_bytes"] == appdata.HISTORY_LIMIT + 4
    appdata.clear_history()
    assert appdata.load_history() == []
