import json
import os
import threading

import pytest

from gyrus import jsonio
from gyrus.jsonio import backup_corrupt, write_json_atomic


def test_writes_json_and_leaves_no_temp_file(tmp_path):
    p = tmp_path / "a.json"
    write_json_atomic(p, {"x": 1})
    write_json_atomic(p, {"x": 2})
    assert json.loads(p.read_text(encoding="utf-8")) == {"x": 2}
    assert [f.name for f in tmp_path.iterdir()] == ["a.json"]


def test_temp_names_are_unique_per_write(tmp_path, monkeypatch):
    seen = []
    real = os.replace
    monkeypatch.setattr(os, "replace", lambda a, b: (seen.append(str(a)), real(a, b))[1])
    write_json_atomic(tmp_path / "a.json", 1)
    write_json_atomic(tmp_path / "a.json", 2)
    assert len(set(seen)) == 2 and all(s.endswith(".tmp") for s in seen)


def test_a_failed_write_keeps_the_old_file_and_removes_the_temp(tmp_path, monkeypatch):
    p = tmp_path / "a.json"
    write_json_atomic(p, {"keep": True})
    monkeypatch.setattr(os, "replace", lambda a, b: (_ for _ in ()).throw(OSError("disk")))
    with pytest.raises(OSError):
        write_json_atomic(p, {"new": True})
    assert json.loads(p.read_text(encoding="utf-8")) == {"keep": True}
    assert [f.name for f in tmp_path.iterdir()] == ["a.json"]


def test_unserializable_data_leaves_nothing_behind(tmp_path):
    with pytest.raises(TypeError):
        write_json_atomic(tmp_path / "a.json", {"x": object()})
    assert list(tmp_path.iterdir()) == []


def test_replace_is_retried_on_permission_error(tmp_path, monkeypatch):
    monkeypatch.setattr(jsonio, "REPLACE_DELAY", 0.001)
    real, calls = os.replace, []

    def flaky(a, b):
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError("in use")
        real(a, b)

    monkeypatch.setattr(os, "replace", flaky)
    write_json_atomic(tmp_path / "a.json", 5)
    assert len(calls) == 3 and json.loads((tmp_path / "a.json").read_text(encoding="utf-8")) == 5


def test_permission_error_forever_gives_up_and_cleans_up(tmp_path, monkeypatch):
    monkeypatch.setattr(jsonio, "REPLACE_DELAY", 0.001)
    monkeypatch.setattr(os, "replace", lambda a, b: (_ for _ in ()).throw(PermissionError("in use")))
    with pytest.raises(PermissionError):
        write_json_atomic(tmp_path / "a.json", 5)
    assert list(tmp_path.iterdir()) == []


def test_concurrent_writers_never_clash(tmp_path):
    p = tmp_path / "a.json"
    errors = []

    def go(n):
        try:
            for i in range(30):
                write_json_atomic(p, {"n": n, "i": i})
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=go, args=(n,)) for n in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert errors == []
    assert set(json.loads(p.read_text(encoding="utf-8"))) == {"n", "i"}
    assert [f.name for f in tmp_path.iterdir()] == ["a.json"]


def test_backup_corrupt_copies_the_file(tmp_path):
    p = tmp_path / "a.json"
    p.write_text("{nope", encoding="utf-8")
    backup_corrupt(p)
    assert (tmp_path / "a.json.bak").read_text(encoding="utf-8") == "{nope"
    backup_corrupt(tmp_path / "missing.json")  # nothing to keep: no error
