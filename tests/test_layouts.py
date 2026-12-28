import json
import os

import pytest

from gyrus.layouts import LayoutStore

DEFAULTS = {"custom": [], "active": "auto", "sidelineOpen": True, "swapOut": "auto", "fill": True, "trackFr": {}, "slots": {}, "pinned": []}


def good(id="c-1", **kw):
    d = {"id": id, "name": "Mine", "cols": [1, 2], "rows": [1], "zones": [{"c": 0, "r": 0, "cs": 1, "rs": 1}, {"c": 1, "r": 0, "cs": 1, "rs": 1}]}
    d.update(kw)
    return d


def store_with(tmp_path, data):
    p = tmp_path / "layouts.json"
    p.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return LayoutStore(p)


def test_missing_file_returns_defaults(tmp_path):
    assert LayoutStore(tmp_path / "nope.json").load() == DEFAULTS


@pytest.mark.parametrize("text", ['{"custom": [', "[]", "42", ""])
def test_corrupt_json_returns_defaults(tmp_path, text):
    assert store_with(tmp_path, text).load() == DEFAULTS


def test_deeply_nested_json_returns_defaults(tmp_path):
    # json.loads raises RecursionError (not ValueError) on this: still defaults, so the app can save again
    assert store_with(tmp_path, '{"custom": ' + "[" * 100000 + "]" * 100000 + "}").load() == DEFAULTS


def z(c, r, cs=1, rs=1):
    return {"c": c, "r": r, "cs": cs, "rs": rs}


@pytest.mark.parametrize("bad", [
    good(zones=[z(1, 0, 2)]),                      # out of bounds
    good(zones=[z(0, 0, 2), z(1, 0)]),             # overlap
    good(cols=[]),                                 # 0 columns
    good(rows=[1] * 7),                            # too many rows
    good(cols=[0.1, 1]),                           # fr too small
    good(cols=[1, 21]),                            # fr too big
    good(cols=[True, 1]),                          # bool is not a number
    good(name="x" * 500),
    good(name="   "),
    good(id="x-1"),
    good(zones=[]),
    good(zones=[z(0, 0, 0)]),
    good(zones=[{"c": 0.5, "r": 0, "cs": 1, "rs": 1}]),
    "junk",
])
def test_invalid_custom_dropped_valid_kept(tmp_path, bad):
    st = store_with(tmp_path, {"custom": [bad, good("c-ok")]})
    assert [l["id"] for l in st.load()["custom"]] == ["c-ok"]


def test_custom_normalized_sorted_trimmed(tmp_path):
    messy = good(name="  Hi  ", zones=[z(1, 1), z(0, 1), z(1, 0), z(0, 0)], cols=[1, 1], rows=[1, 1])
    out = store_with(tmp_path, {"custom": [messy]}).load()["custom"][0]
    assert out["name"] == "Hi"
    assert [(q["r"], q["c"]) for q in out["zones"]] == [(0, 0), (0, 1), (1, 0), (1, 1)]


def test_active_validation(tmp_path):
    ok = [("qbs", "qbs"), ("auto", "auto"), ("c-1", "c-1"), ("c-gone", "auto"), ("nope", "auto"), (5, "auto")]
    for given, want in ok:
        assert store_with(tmp_path, {"custom": [good("c-1")], "active": given}).load()["active"] == want


def test_flags(tmp_path):
    out = store_with(tmp_path, {"swapOut": "manual", "sidelineOpen": False}).load()
    assert out["swapOut"] == "manual" and out["sidelineOpen"] is False
    out = store_with(tmp_path, {"swapOut": "x", "sidelineOpen": "no"}).load()
    assert out["swapOut"] == "auto" and out["sidelineOpen"] is True


def test_fill_empty_slots_flag(tmp_path):
    assert store_with(tmp_path, {}).load()["fill"] is True
    assert store_with(tmp_path, {"fill": False}).load()["fill"] is False
    assert store_with(tmp_path, {"fill": "no"}).load()["fill"] is True
    assert store_with(tmp_path, {"fill": 0}).load()["fill"] is True
    assert LayoutStore(tmp_path / "f.json").save({"fill": False})["fill"] is False


def test_slots_and_pinned_normcased_and_filtered(tmp_path):
    key = os.path.normcase(r"C:\Proj\A")
    out = store_with(tmp_path, {
        "slots": {r"C:\Proj\A": 2, "b": -1, "c": "1", "d": True, "e": 1.5, "f": 3.0},
        "pinned": [r"C:\Proj\A", 5, None, "x"],
    }).load()
    assert out["slots"] == {key: 2, "f": 3}
    assert out["pinned"] == [key, "x"]
    assert store_with(tmp_path, {"slots": [1], "pinned": "x"}).load()["slots"] == {}


def test_round_trip(tmp_path):
    st = LayoutStore(tmp_path / "l.json")
    state = {"custom": [good()], "active": "c-1", "sidelineOpen": False, "swapOut": "manual", "fill": False,
             "trackFr": {"c-1|cols:2": [1.5, 0.5], "quad|rows:2": [1, 3]}, "slots": {os.path.normcase(r"C:\A"): 1}, "pinned": [os.path.normcase(r"C:\A")]}
    stored = st.save(state)
    assert stored == state
    assert st.load() == state


def test_save_drops_bad_input(tmp_path):
    st = LayoutStore(tmp_path / "l.json")
    assert st.save({"custom": [good("bad")], "active": "zzz"}) == DEFAULTS
    assert st.save("junk") == DEFAULTS


def test_failed_write_keeps_old_file(tmp_path, monkeypatch):
    st = LayoutStore(tmp_path / "l.json")
    st.save({"active": "quad"})
    before = (tmp_path / "l.json").read_text(encoding="utf-8")

    def boom(*a, **k):
        raise OSError("disk")
    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        st.save({"active": "priority"})
    monkeypatch.undo()
    assert (tmp_path / "l.json").read_text(encoding="utf-8") == before
    assert st.load()["active"] == "quad"


def _unreadable(monkeypatch, path):
    """Reads of `path` fail the way an antivirus lock does; everything else reads normally."""
    from pathlib import Path
    real = Path.read_text

    def read_text(self, *a, **k):
        if self == path:
            raise PermissionError("locked")
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "read_text", read_text)


def test_unreadable_file_raises_instead_of_reading_as_defaults(tmp_path, monkeypatch):
    store = LayoutStore(tmp_path / "layouts.json")
    store.save({"custom": [good()], "active": "c-1"})
    _unreadable(monkeypatch, tmp_path / "layouts.json")
    with pytest.raises(OSError):
        store.load()


def test_save_refuses_to_overwrite_a_file_it_cannot_read(tmp_path, monkeypatch):
    path = tmp_path / "layouts.json"
    store = LayoutStore(path)
    store.save({"custom": [good()], "active": "c-1"})
    before = path.read_bytes()
    _unreadable(monkeypatch, path)
    with pytest.raises(OSError):
        store.save({"active": "auto"})
    assert path.read_bytes() == before


def test_track_fr_keeps_only_well_formed_sizes_of_known_layouts(tmp_path):
    raw = {"custom": [good()], "trackFr": {
        "quad|cols:2": [1, 3],            # kept
        "c-1|cols:3": [2, 0.05, 0.05],    # kept: a dragged tile over empty slots goes well under a layout's MIN_FR
        "c-1|rows:1": [2],                # kept: custom layout exists
        "gone|cols:2": [1, 1],            # unknown layout
        "quad|cols:3": [1, 1],            # count does not match the key
        "quad|rows:2": [1, 0.01],         # below TRACK_MIN_FR
        "quad|rows:1": [True],            # not a number
        "quad|diag:2": [1, 1],            # bad axis
        "quad": [1, 1],                   # no axis
    }}
    assert store_with(tmp_path, raw).load()["trackFr"] == {"quad|cols:2": [1, 3], "c-1|cols:3": [2, 0.05, 0.05], "c-1|rows:1": [2]}
    assert store_with(tmp_path, {"trackFr": [1]}).load()["trackFr"] == {}
    assert store_with(tmp_path, {"trackFr": {"quad|cols:2": "ab"}}).load()["trackFr"] == {}


def test_track_fr_of_a_deleted_layout_is_dropped_on_save(tmp_path):
    st = LayoutStore(tmp_path / "l.json")
    assert st.save({"custom": [good()], "trackFr": {"c-1|cols:2": [1, 2]}})["trackFr"] == {"c-1|cols:2": [1, 2]}
    assert st.save({"custom": [], "trackFr": {"c-1|cols:2": [1, 2]}})["trackFr"] == {}
