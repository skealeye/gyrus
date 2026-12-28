import json

import pytest

from gyrus.sessions import AppPrefs
from gyrus.settings import SettingsStore, load_with_migration


def test_missing_loads_empty(tmp_path):
    assert SettingsStore(tmp_path / "settings.json").load() == {}


def test_corrupt_loads_empty(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text("{nope", encoding="utf-8")
    assert SettingsStore(p).load() == {}


def test_update_merges_and_deletes(tmp_path):
    s = SettingsStore(tmp_path / "settings.json")
    assert s.update({"a": 1, "b": {"x": 1}}) == {"a": 1, "b": {"x": 1}}
    assert s.update({"b": {"y": 2}, "c": "z"}) == {"a": 1, "b": {"y": 2}, "c": "z"}  # shallow
    assert s.update({"a": None}) == {"b": {"y": 2}, "c": "z"}
    assert s.load() == {"b": {"y": 2}, "c": "z"}


def test_unknown_keys_kept(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"future": [1, 2], "onClose": "keep"}), encoding="utf-8")
    s = SettingsStore(p)
    s.update({"onClose": "close"})
    assert json.loads(p.read_text(encoding="utf-8")) == {"future": [1, 2], "onClose": "close"}


def test_unreadable_never_overwritten(tmp_path, monkeypatch):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"keep": 1}), encoding="utf-8")
    s = SettingsStore(p)
    real = type(p).read_text

    def locked(self, *a, **k):
        raise PermissionError("locked")
    monkeypatch.setattr(type(p), "read_text", locked)
    with pytest.raises(OSError):
        s.load()
    with pytest.raises(OSError):
        s.update({"x": 1})
    monkeypatch.setattr(type(p), "read_text", real)
    assert json.loads(p.read_text(encoding="utf-8")) == {"keep": 1}


def test_corrupt_never_overwritten(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text("{nope", encoding="utf-8")
    with pytest.raises(OSError):
        SettingsStore(p).update({"x": 1})
    assert p.read_text(encoding="utf-8") == "{nope"


def test_migrates_on_close_once(tmp_path):
    prefs = AppPrefs(tmp_path / "app.json")
    prefs.set_on_close("close")
    s = SettingsStore(tmp_path / "settings.json")
    assert load_with_migration(s, prefs) == {"onClose": "close"}
    prefs.set_on_close("keep")
    assert load_with_migration(s, prefs) == {"onClose": "close"}
    assert prefs.on_close() == "keep"  # app.json untouched


def test_window_background_uses_a_valid_saved_color():
    from gyrus.settings import DEFAULT_WINDOW_BACKGROUND, window_background
    assert DEFAULT_WINDOW_BACKGROUND == "#0c0d10"
    assert window_background({"windowBackground": "#f6f8fa"}) == "#f6f8fa"
    assert window_background({"windowBackground": "#ABCDEF"}) == "#ABCDEF"
    for bad in [{}, {"windowBackground": "white"}, {"windowBackground": "#fff"}, {"windowBackground": 3},
                {"windowBackground": "#12345g"}, {"windowBackground": "#1234567"}, None, []]:
        assert window_background(bad) == DEFAULT_WINDOW_BACKGROUND


def test_window_background_from_a_store(tmp_path):
    from gyrus.settings import SettingsStore, startup_window_background
    store = SettingsStore(tmp_path / "settings.json")
    assert startup_window_background(store, None) == "#0c0d10"  # no file yet
    store.update({"windowBackground": "#fdf6e3"})
    assert startup_window_background(store, None) == "#fdf6e3"
    (tmp_path / "settings.json").write_text("{nope", encoding="utf-8")
    assert startup_window_background(store, None) == "#0c0d10"  # corrupt: default, file untouched
    assert (tmp_path / "settings.json").read_text(encoding="utf-8") == "{nope"
