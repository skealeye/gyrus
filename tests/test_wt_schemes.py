import json

from gyrus.wt_schemes import find_settings_files, read_schemes

NAMES = ["black", "red", "green", "yellow", "blue", "purple", "cyan", "white"]


def scheme(name, **extra):
    d = {"name": name, "background": "#101010", "foreground": "#eeeeee"}
    for i, n in enumerate(NAMES):
        d[n] = f"#0{i}0000"
        d["bright" + n.capitalize()] = f"#0{i}1111"
    d.update(extra)
    return d


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return path


def test_reads_packaged_and_unpackaged(tmp_path):
    pkg = write(tmp_path / "Packages" / "Microsoft.WindowsTerminal_8wekyb3d8bbwe" / "LocalState" / "settings.json",
                {"schemes": [scheme("Campbell"), scheme("One", cursorColor="#ffffff", selectionBackground="#333333")]})
    prev = write(tmp_path / "Packages" / "Microsoft.WindowsTerminalPreview_8wekyb3d8bbwe" / "LocalState" / "settings.json",
                 {"schemes": [scheme("Preview")]})
    unpkg = write(tmp_path / "Microsoft" / "Windows Terminal" / "settings.json", {"schemes": [scheme("Campbell"), scheme("Mine")]})
    assert find_settings_files(tmp_path) == [pkg, prev, unpkg]
    out = read_schemes(find_settings_files(tmp_path))
    assert [s["name"] for s in out] == ["Campbell", "One", "Preview", "Mine"]  # deduped by name, first wins
    one = out[1]
    assert one["cursorColor"] == "#ffffff" and one["selectionBackground"] == "#333333"
    assert one["brightPurple"] == "#051111" and one["black"] == "#000000"
    assert "cursorColor" not in out[0]


def test_tolerates_comments(tmp_path):
    p = write(tmp_path / "s.json", """
// top comment
{
  /* block
     comment */
  "note": "keep // this and /* this */ in strings",
  "schemes": [
    %s,   // trailing comma follows
  ],
}
""" % json.dumps(scheme("Commented", background="#112233")))
    out = read_schemes([p])
    assert [s["name"] for s in out] == ["Commented"] and out[0]["background"] == "#112233"


def test_skips_malformed_entries(tmp_path):
    bad_color = scheme("BadColor", red="red")
    missing = scheme("Missing")
    del missing["cyan"]
    p = write(tmp_path / "s.json", {"schemes": [bad_color, missing, "x", {"name": ""}, scheme("Good")]})
    assert [s["name"] for s in read_schemes([p])] == ["Good"]


def test_missing_returns_empty(tmp_path):
    assert find_settings_files(tmp_path) == []
    assert find_settings_files(None) == []
    assert read_schemes([tmp_path / "nope.json"]) == []
    bad = write(tmp_path / "bad.json", "{nope")
    assert read_schemes([bad]) == []
    assert read_schemes([write(tmp_path / "arr.json", "[1]"), write(tmp_path / "ns.json", {"schemes": 3})]) == []


def test_builtin_schemes_are_valid_and_complete():
    from gyrus.wt_builtin import BUILTIN_SCHEMES
    from gyrus.wt_schemes import _clean
    names = [s["name"] for s in BUILTIN_SCHEMES]
    for want in ["Campbell", "Campbell Powershell", "Vintage", "One Half Dark", "One Half Light", "Solarized Dark",
                 "Solarized Light", "Tango Dark", "Tango Light", "Dark+", "CGA", "IBM 5153"]:
        assert want in names
    assert len(set(names)) == len(names)
    assert all(_clean(s) == s for s in BUILTIN_SCHEMES)
    campbell = next(s for s in BUILTIN_SCHEMES if s["name"] == "Campbell")
    assert campbell["background"].lower() == "#0c0c0c" and campbell["red"].lower() == "#c50f1f"


def test_all_schemes_merges_user_over_builtins(tmp_path):
    from gyrus.wt_builtin import BUILTIN_SCHEMES
    from gyrus.wt_schemes import all_schemes
    p = write(tmp_path / "s.json", {"schemes": [scheme("Campbell", background="#123456"), scheme("Mine")]})
    out = all_schemes([p])
    names = [s["name"] for s in out]
    assert names == [s["name"] for s in BUILTIN_SCHEMES] + ["Mine"]  # same-named replaced in place, user-only after
    assert out[names.index("Campbell")]["background"] == "#123456"  # the user wins on name
    assert [s["name"] for s in all_schemes([])] == [s["name"] for s in BUILTIN_SCHEMES]  # stock install / not installed
    assert [s["name"] for s in all_schemes([tmp_path / "missing.json"])] == [s["name"] for s in BUILTIN_SCHEMES]
