import json

from gyrus.recent import RecentFolders


def test_empty_when_missing(tmp_path):
    assert RecentFolders(tmp_path / "recent.json").load() == []


def test_add_moves_to_front_and_persists(tmp_path):
    f = tmp_path / "recent.json"
    r = RecentFolders(f)
    r.add("C:\\a")
    r.add("C:\\b")
    assert r.load() == ["C:\\b", "C:\\a"]
    assert RecentFolders(f).load() == ["C:\\b", "C:\\a"]


def test_dedupes_case_insensitively_keeping_newest_spelling(tmp_path):
    r = RecentFolders(tmp_path / "recent.json")
    r.add("C:\\Proj")
    r.add("C:\\other")
    r.add("c:\\proj")
    assert r.load() == ["c:\\proj", "C:\\other"]


def test_trims_to_limit(tmp_path):
    r = RecentFolders(tmp_path / "recent.json", limit=3)
    for n in range(5):
        r.add(f"C:\\{n}")
    assert r.load() == ["C:\\4", "C:\\3", "C:\\2"]


def test_corrupt_file_loads_empty(tmp_path):
    f = tmp_path / "recent.json"
    f.write_text("{nope", encoding="utf-8")
    assert RecentFolders(f).load() == []
    RecentFolders(f).add("C:\\a")
    assert json.loads(f.read_text(encoding="utf-8")) == ["C:\\a"]
