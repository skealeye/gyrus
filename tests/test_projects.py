import json
import os

from gyrus.projects import ProjectStore

APP = "C:/Work/App"


def test_project_store_roundtrip(tmp_path):
    store = ProjectStore(tmp_path / "projects.json")
    assert store.all() == {}
    store.set_name(APP, "My App")
    store.set_color(APP, "#4dabf7")
    got = ProjectStore(tmp_path / "projects.json").all()
    assert list(got.values()) == [{"folder": APP, "name": "My App", "color": "#4dabf7"}]
    store.set_name(APP, None)
    store.set_color(APP, None)
    assert store.all() == {}
    store.set_name(APP, "x")
    store.set_name(APP, "")
    assert store.all() == {}
    assert not (tmp_path / "projects.json.tmp").exists()


def test_project_store_case_insensitive_keys(tmp_path):
    store = ProjectStore(tmp_path / "projects.json")
    store.set_name(APP, "One")
    store.set_color(APP.lower(), "#69db7c")
    got = store.all()
    assert len(got) == 1
    entry = got[os.path.normcase(APP)]
    assert entry["name"] == "One"
    assert entry["color"] == "#69db7c"


def test_project_store_tolerates_corrupt_file(tmp_path):
    path = tmp_path / "projects.json"
    path.write_text("{not json", encoding="utf-8")
    store = ProjectStore(path)
    assert store.all() == {}
    assert path.read_text(encoding="utf-8") == "{not json"  # untouched until a successful set
    store.set_name("C:/a", "A")
    assert json.loads(path.read_text(encoding="utf-8"))
    assert list(store.all().values())[0]["name"] == "A"


def test_project_store_concurrent_setters_lose_nothing(tmp_path):
    import threading

    store = ProjectStore(tmp_path / "projects.json")
    folders = [f"C:/Work/P{i}" for i in range(24)]
    errors = []

    def go(f):
        try:
            store.set_name(f, "n")
            store.set_color(f, "#4dabf7")
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=go, args=(f,)) for f in folders]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors
    got = store.all()
    assert len(got) == len(folders)
    assert all(e.get("name") == "n" and e.get("color") == "#4dabf7" for e in got.values())


def test_project_store_read_failure_does_not_wipe_file(tmp_path, monkeypatch):
    path = tmp_path / "projects.json"
    store = ProjectStore(path)
    store.set_name(APP, "Keep")
    before = path.read_text(encoding="utf-8")
    real = type(path).read_text

    def locked(self, *a, **k):
        if self.name == "projects.json":
            raise PermissionError("locked by AV")
        return real(self, *a, **k)

    monkeypatch.setattr(type(path), "read_text", locked)
    try:
        store.set_color(APP, "#69db7c")
    except PermissionError:
        pass
    monkeypatch.undo()
    assert path.read_text(encoding="utf-8") == before


def test_project_store_remote_roundtrip(tmp_path):
    store = ProjectStore(tmp_path / "projects.json")
    key = os.path.normcase("D:/Git/App")
    store.set_name("D:/Git/App", "App")
    store.set_remote("D:/Git/App", True)
    got = store.all()[key]
    assert got["remote"] is True and got["name"] == "App"
    store.set_remote("d:/git/APP", False)
    assert store.all()[key]["remote"] is False
    assert len(store.all()) == 1


def test_project_store_ignores_non_bool_remote(tmp_path):
    path = tmp_path / "projects.json"
    path.write_text('{"k": {"folder": "K", "remote": "yes", "name": "n"}}', encoding="utf-8")
    assert "remote" not in ProjectStore(path).all()["k"]


def test_project_store_verbose_roundtrip(tmp_path):
    store = ProjectStore(tmp_path / "projects.json")
    store.set_verbose("D:/Git/App", True)
    key = os.path.normcase("D:/Git/App")
    assert store.all()[key]["verbose"] is True
    store.set_verbose("D:/Git/App", False)
    assert store.all()[key]["verbose"] is False
    (tmp_path / "p2.json").write_text('{"k": {"folder": "K", "verbose": "yes"}}', encoding="utf-8")
    assert "verbose" not in ProjectStore(tmp_path / "p2.json").all()["k"]
