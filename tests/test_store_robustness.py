"""v1.0.8: the JSON stores write through one atomic helper, read under their lock, and keep a .bak of a corrupt file."""

import json
import os
import threading

import pytest

from gyrus import jsonio
from gyrus.layouts import LayoutStore
from gyrus.projects import ProjectStore
from gyrus.recent import RecentFolders
from gyrus.sessions import AppPrefs, RanLog, SessionStore
from gyrus.settings import SettingsStore
from gyrus.usage import Limits, LimitsStore

REC = {"cwd": "C:/x", "name": "n"}


def _only(tmp_path, name):
    assert sorted(f.name for f in tmp_path.iterdir()) == [name]


def test_every_store_writes_without_leaving_temp_files(tmp_path):
    ProjectStore(tmp_path / "projects.json").set_name("C:/a", "A")
    RecentFolders(tmp_path / "recent.json").add("C:/a")
    SessionStore(tmp_path / "sessions.json").save([REC])
    RanLog(tmp_path / "ran.json").add("x")
    AppPrefs(tmp_path / "app.json").set_on_close("keep")
    LayoutStore(tmp_path / "layouts.json").save({"active": "side"})
    SettingsStore(tmp_path / "settings.json").update({"a": 1})
    LimitsStore(tmp_path / "limits.json").save(Limits({"pct": 1, "resets_at": 2}, None, 3.0))
    assert sorted(f.name for f in tmp_path.iterdir()) == [
        "app.json", "layouts.json", "limits.json", "projects.json", "ran.json", "recent.json", "sessions.json",
        "settings.json"]


def test_stores_write_through_the_shared_helper(tmp_path, monkeypatch):
    seen = []
    real = jsonio.write_json_atomic
    monkeypatch.setattr(jsonio, "write_json_atomic", lambda p, d: (seen.append(p.name), real(p, d))[1])
    ProjectStore(tmp_path / "projects.json").set_name("C:/a", "A")
    RecentFolders(tmp_path / "recent.json").add("C:/a")
    SessionStore(tmp_path / "sessions.json").save([REC])
    RanLog(tmp_path / "ran.json").add("x")
    LayoutStore(tmp_path / "layouts.json").save({})
    SettingsStore(tmp_path / "settings.json").update({"a": 1})
    LimitsStore(tmp_path / "limits.json").save(Limits(None, None, 3.0))
    assert sorted(seen) == ["layouts.json", "limits.json", "projects.json", "ran.json", "recent.json",
                            "sessions.json", "settings.json"]


@pytest.mark.parametrize("make,write,name", [
    (lambda p: ProjectStore(p), lambda s: s.set_name("C:/a", "A"), "projects.json"),
    (lambda p: RecentFolders(p), lambda s: s.add("C:/a"), "recent.json"),
    (lambda p: SessionStore(p), lambda s: s.save([REC]), "sessions.json"),
    (lambda p: RanLog(p), lambda s: s.add("x"), "ran.json"),
    (lambda p: AppPrefs(p), lambda s: s.set_on_close("keep"), "app.json"),
    (lambda p: LayoutStore(p), lambda s: s.save({"active": "side"}), "layouts.json"),
])
def test_a_corrupt_file_is_kept_as_bak_when_replaced(tmp_path, make, write, name):
    p = tmp_path / name
    p.write_text("{corrupt", encoding="utf-8")
    write(make(p))
    assert (tmp_path / (name + ".bak")).read_text(encoding="utf-8") == "{corrupt"
    json.loads(p.read_text(encoding="utf-8"))  # and the file itself is valid again


def test_a_valid_file_makes_no_bak(tmp_path):
    p = tmp_path / "projects.json"
    s = ProjectStore(p)
    s.set_name("C:/a", "A")
    s.set_name("C:/b", "B")
    assert not (tmp_path / "projects.json.bak").exists()


def test_recent_add_does_not_replace_a_file_it_could_not_read(tmp_path, monkeypatch):
    r = RecentFolders(tmp_path / "recent.json")
    r.add("C:/a")
    real = type(r.path).read_text

    def locked(self, *a, **k):
        raise PermissionError("in use")

    monkeypatch.setattr(type(r.path), "read_text", locked)
    with pytest.raises(OSError):
        r.add("C:/b")
    monkeypatch.setattr(type(r.path), "read_text", real)
    assert r.load() == ["C:/a"]


def test_concurrent_project_writes_and_reads(tmp_path):
    store = ProjectStore(tmp_path / "projects.json")
    errors, empties = [], []
    stop = threading.Event()

    def writer(n):
        try:
            for i in range(15):
                store.set_name(f"C:/w{n}-{i}", f"name{n}-{i}")
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    def reader():
        seen_some = False
        while not stop.is_set():
            got = store.all()
            if got:
                seen_some = True
            elif seen_some:
                empties.append(1)  # once something was stored, a read must never see "nothing"

    readers = [threading.Thread(target=reader) for _ in range(3)]
    writers = [threading.Thread(target=writer, args=(n,)) for n in range(5)]
    [t.start() for t in readers + writers]
    [t.join() for t in writers]
    stop.set()
    [t.join() for t in readers]
    assert errors == [] and empties == []
    assert len(store.all()) == 75


def test_concurrent_recent_adds_keep_the_newest_and_all_valid(tmp_path):
    r = RecentFolders(tmp_path / "recent.json", limit=10)
    errors = []

    def go(n):
        try:
            for i in range(10):
                r.add(f"C:/f{n}-{i}")
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=go, args=(n,)) for n in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert errors == []
    got = r.load()
    assert len(got) == 10 and len(set(got)) == 10
    _only(tmp_path, "recent.json")


def test_concurrent_session_saves_and_loads(tmp_path):
    store = SessionStore(tmp_path / "sessions.json")
    errors = []

    def go(n):
        try:
            for i in range(20):
                store.save([{"cwd": f"C:/{n}", "name": str(i)}])
                assert len(store.load()["sessions"]) == 1
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=go, args=(n,)) for n in range(5)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert errors == []
    _only(tmp_path, "sessions.json")


def test_projects_read_under_the_lock(tmp_path):
    store = ProjectStore(tmp_path / "projects.json")
    got = []
    store._lock.acquire()
    t = threading.Thread(target=lambda: got.append(store.all()))
    t.start()
    t.join(0.3)
    assert t.is_alive()  # waits for a writer in progress
    store._lock.release()
    t.join(2)
    assert got == [{}]


def test_main_shares_one_session_store():
    import inspect
    from gyrus import __main__ as m
    assert inspect.getsource(m._main).count("SessionStore(") == 1
