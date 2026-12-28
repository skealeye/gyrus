from pathlib import Path

from gyrus import claude_detect, launcher
import ctypes

import pytest

from gyrus.claude_detect import find_claude, is_cmd_wrapped, to_cmdline, wrap_command


def _touch(p: Path) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("")
    return p


def test_found_on_path(tmp_path):
    exe = _touch(tmp_path / "bin" / "claude.exe")
    assert find_claude(str(tmp_path / "bin"), [], pathext=".EXE;.CMD") == exe


def test_found_in_standard_location(tmp_path):
    exe = _touch(tmp_path / "home" / ".local" / "bin" / "claude.exe")
    assert find_claude(str(tmp_path / "empty"), [tmp_path / "nope.exe", exe]) == exe


def test_missing_returns_none(tmp_path):
    assert find_claude(str(tmp_path / "a") + ";" + str(tmp_path / "b"), [tmp_path / "x" / "claude.exe"]) is None
    assert find_claude("", []) is None


def test_path_honors_pathext_order_and_cmd(tmp_path):
    cmd = _touch(tmp_path / "bin" / "claude.cmd")
    assert find_claude(str(tmp_path / "bin"), [], pathext=".COM;.EXE;.BAT;.CMD") == cmd
    both = _touch(tmp_path / "bin" / "claude.exe")
    assert find_claude(str(tmp_path / "bin"), [], pathext=".EXE;.CMD") == both


def test_path_beats_standard_location(tmp_path):
    on_path = _touch(tmp_path / "bin" / "claude.exe")
    std = _touch(tmp_path / "std" / "claude.exe")
    assert find_claude(str(tmp_path / "bin"), [std]) == on_path


def test_standard_candidates_are_the_documented_ones():
    env = {"USERPROFILE": "C:/u", "APPDATA": "C:/a", "LOCALAPPDATA": "C:/l"}
    c = [p.as_posix() for p in claude_detect.standard_candidates(env)]
    assert c == ["C:/u/.local/bin/claude.exe", "C:/a/npm/claude.cmd", "C:/l/Programs/claude/claude.exe"]
    assert claude_detect.standard_candidates({}) == []


def _argv_of(cmdline: str) -> list[str]:
    """CommandLineToArgvW, the way a C runtime splits a command line."""
    shell32 = ctypes.windll.shell32
    shell32.CommandLineToArgvW.restype = ctypes.POINTER(ctypes.c_wchar_p)
    n = ctypes.c_int()
    ptr = shell32.CommandLineToArgvW(cmdline, ctypes.byref(n))
    try:
        return [ptr[i] for i in range(n.value)]
    finally:
        ctypes.windll.kernel32.LocalFree(ptr)


def _as_cmd_s_would(argv: list[str]) -> list[str]:
    """What `cmd.exe /d /s /c "<inner>"` runs: /s strips the outer quote pair, then the inner line is split."""
    assert argv[:4] == ["cmd.exe", "/d", "/s", "/c"]
    outer = to_cmdline(argv).split(" /c ", 1)[1]
    assert outer.startswith('"') and outer.endswith('"')
    return _argv_of(outer[1:-1])


def test_exe_is_not_wrapped():
    assert wrap_command("C:/u/claude.exe", ["--a"]) == ["C:/u/claude.exe", "--a"]
    assert not is_cmd_wrapped(["C:/u/claude.exe", "--a"])


def test_cmd_uses_d_s_c_with_outer_quotes():
    argv = wrap_command("C:/a/npm/claude.cmd", ["--settings", "C:/s.json"])
    assert argv[:4] == ["cmd.exe", "/d", "/s", "/c"] and is_cmd_wrapped(argv)
    assert argv[4].startswith('"') and argv[4].endswith('"')
    assert _as_cmd_s_would(argv) == ["C:/a/npm/claude.cmd", "--settings", "C:/s.json"]


def test_cmd_with_spaced_shim_and_spaced_settings_round_trips():
    shim = r"C:\Users\Jane Doe\AppData\Roaming\npm\claude.cmd"
    settings = r"C:\Users\Jane Doe\AppData\Roaming\Gyrus\sessions\s 1\settings.json"
    argv = wrap_command(shim, ["--settings", settings, "--resume", "abc-123"])
    assert _as_cmd_s_would(argv) == [shim, "--settings", settings, "--resume", "abc-123"]


def test_cmd_metacharacters_are_quoted_not_interpreted():
    nasty = r"C:\a&b\x^y|z<w>(v)\\"
    argv = wrap_command(r"C:\n\claude.cmd", ["--settings", nasty])
    assert _as_cmd_s_would(argv)[2] == nasty
    # every metacharacter sits inside a quoted token
    assert argv[4].count('"') % 2 == 0 and '"C:\\a&b' in argv[4]


@pytest.mark.parametrize("bad", ['a"b', "50%", "%PATH%", "a\nb", "a\rb"])
def test_cmd_rejects_args_it_cannot_quote_safely(bad):
    with pytest.raises(ValueError):
        wrap_command(r"C:\n\claude.cmd", ["--model", bad])
    with pytest.raises(ValueError):
        wrap_command("C:\\" + bad + "\\claude.cmd", [])


def test_exe_args_are_not_restricted():
    assert wrap_command("C:/u/claude.exe", ["--model", 'a"b%']) == ["C:/u/claude.exe", "--model", 'a"b%']


def test_to_cmdline_plain_argv_uses_list2cmdline():
    assert to_cmdline(["C:/u/claude.exe", "--settings", "C:/a b/s.json"]) == ' --settings "C:/a b/s.json"'


def test_claude_argv_wraps_cmd(monkeypatch, tmp_path):
    monkeypatch.setattr(launcher, "resolve_claude", lambda: "C:/a/npm/claude.cmd")
    argv = launcher.claude_argv("s1", "D:/x", tmp_path, cont=True)
    settings = tmp_path / "sessions" / "s1" / "settings.json"
    assert _as_cmd_s_would(argv) == ["C:/a/npm/claude.cmd", "--settings", str(settings), "--continue"]


def test_claude_argv_missing_raises_claude_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(launcher, "resolve_claude", lambda: None)
    try:
        launcher.claude_argv("s1", "D:/x", tmp_path)
    except claude_detect.ClaudeMissing as e:
        assert isinstance(e, FileNotFoundError)
    else:
        raise AssertionError("expected ClaudeMissing")


def test_desktop_api_claude_status(tmp_path):
    from gyrus.desktop_api import DesktopApi
    exe = tmp_path / "claude.exe"
    assert DesktopApi(claude_finder=lambda: exe).claude_status() == {"found": True, "path": str(exe)}
    assert DesktopApi(claude_finder=lambda: None).claude_status() == {"found": False, "path": None}


def test_desktop_api_open_external_only_https(tmp_path):
    from gyrus.desktop_api import DesktopApi
    opened = []
    api = DesktopApi(open_url=opened.append)
    assert api.open_external("https://docs.claude.com/en/docs/claude-code/setup") is True
    assert api.open_external("file:///C:/x") is False
    assert api.open_external("calc.exe") is False
    assert opened == ["https://docs.claude.com/en/docs/claude-code/setup"]
