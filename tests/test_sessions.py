import json
from pathlib import Path

import pytest

from gyrus.sessions import AppPrefs, RanLog, SessionStore


def rec(**kw):
    d = {"cwd": r"C:\Proj\A", "name": "A", "claudeId": "abc", "model": "opus", "effort": "high",
         "verbose": True, "slot": 2, "minimized": False, "pinned": True}
    d.update(kw)
    return d


def test_missing_file_loads_empty(tmp_path):
    assert SessionStore(tmp_path / "nope.json").load() == {"sessions": []}


def test_round_trip_keeps_order_and_fields(tmp_path):
    st = SessionStore(tmp_path / "s.json")
    sessions = [rec(cwd=r"C:\B", name="B", claudeId=None, model=None, effort=None, verbose=False, slot=None, minimized=True, pinned=False), rec()]
    st.save(sessions)
    assert st.load() == {"sessions": sessions}


def test_bad_records_dropped(tmp_path):
    p = tmp_path / "s.json"
    extra = rec(cwd="/x", bogus=1)
    p.write_text(json.dumps({"sessions": [rec(cwd=5), rec(slot="x"), "junk", extra, rec(name=None)]}), encoding="utf-8")
    st = SessionStore(p)
    out = st.load()["sessions"]
    assert len(out) == 1 and out[0]["cwd"] == "/x" and "bogus" not in out[0]
    st.save([rec(cwd=5), rec(slot="x"), extra])  # same cleaning on save
    assert [s["cwd"] for s in st.load()["sessions"]] == ["/x"]
    assert "bogus" not in p.read_text(encoding="utf-8")


@pytest.mark.parametrize("text", ['{"sessions": [', "[]", "42", "", '{"sessions": 3}'])
def test_corrupt_json_loads_empty(tmp_path, text):
    p = tmp_path / "s.json"
    p.write_text(text, encoding="utf-8")
    assert SessionStore(p).load() == {"sessions": []}


def _unreadable(monkeypatch, path):
    real = Path.read_text

    def read_text(self, *a, **k):
        if self == path:
            raise PermissionError("locked")
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "read_text", read_text)


def test_unreadable_raises_and_save_refuses(tmp_path, monkeypatch):
    path = tmp_path / "s.json"
    st = SessionStore(path)
    st.save([rec()])
    before = path.read_bytes()
    _unreadable(monkeypatch, path)
    with pytest.raises(OSError):
        st.load()
    with pytest.raises(OSError):
        st.save([])
    assert path.read_bytes() == before


def test_save_is_atomic(tmp_path, monkeypatch):
    path = tmp_path / "s.json"
    st = SessionStore(path)
    st.save([rec()])
    assert [p.name for p in tmp_path.iterdir()] == ["s.json"]
    before = path.read_bytes()

    def boom(*a, **k):
        raise OSError("disk")
    monkeypatch.setattr("os.replace", boom)
    with pytest.raises(OSError):
        st.save([rec(name="Z")])
    monkeypatch.undo()
    assert path.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ["s.json"]


def test_ran_log_trims_and_moves_to_newest(tmp_path):
    log = RanLog(tmp_path / "ran.json", limit=3)
    assert log.ids() == set()
    for c in ["a", "b", "c", "a", "d"]:
        log.add(c)
    assert log.ids() == {"c", "a", "d"}  # b was oldest after a moved to newest
    assert json.loads((tmp_path / "ran.json").read_text(encoding="utf-8"))["ids"] == ["c", "a", "d"]
    assert [p.name for p in tmp_path.iterdir()] == ["ran.json"]


def test_ran_log_unreadable_and_corrupt(tmp_path, monkeypatch):
    p = tmp_path / "ran.json"
    p.write_text("{oops", encoding="utf-8")
    log = RanLog(p)
    assert log.ids() == set()
    log.add("x")
    assert log.ids() == {"x"}
    _unreadable(monkeypatch, p)
    assert log.ids() == set()


def test_prefs_default_ask_and_ignores_unknown(tmp_path):
    pr = AppPrefs(tmp_path / "app.json")
    assert pr.on_close() == "ask"
    pr.set_on_close("keep")
    assert AppPrefs(tmp_path / "app.json").on_close() == "keep"
    pr.set_on_close("bogus")
    assert pr.on_close() == "keep"
    pr.set_on_close("close")
    assert pr.on_close() == "close"
    (tmp_path / "app.json").write_text('{"onClose": "nope"}', encoding="utf-8")
    assert pr.on_close() == "ask"


def test_asleep_records_keep_their_flag_and_time(tmp_path):
    st = SessionStore(tmp_path / "s.json")
    sleeper = rec(asleep=True, sleptAt=1766200000000, minimized=True, slot=None, pinned=False)
    st.save([sleeper, rec(cwd=r"C:\B")])
    out = st.load()["sessions"]
    assert out[0]["asleep"] is True and out[0]["sleptAt"] == 1766200000000
    assert "asleep" not in out[1] and "sleptAt" not in out[1]  # an awake record is unchanged


@pytest.mark.parametrize("bad", [{"asleep": "yes"}, {"asleep": True, "sleptAt": "x"}, {"asleep": True, "sleptAt": -1},
                                 {"asleep": True, "sleptAt": True}])
def test_bad_asleep_fields_drop_the_record(tmp_path, bad):
    st = SessionStore(tmp_path / "s.json")
    st.save([rec(**bad), rec(cwd="/ok")])
    assert [s["cwd"] for s in st.load()["sessions"]] == ["/ok"]


def test_asleep_without_a_time_is_kept_with_none(tmp_path):
    st = SessionStore(tmp_path / "s.json")
    st.save([rec(asleep=True)])
    assert st.load()["sessions"][0]["sleptAt"] is None


def test_valid_session_keeps_auto_resume_off_only():
    from gyrus.sessions import valid_session
    base = {"cwd": "C:/w", "name": "w"}
    assert valid_session({**base, "autoResume": False})["autoResume"] is False
    assert "autoResume" not in valid_session({**base, "autoResume": True})
    assert "autoResume" not in valid_session(base)
    assert valid_session({**base, "autoResume": "no"}) is None
