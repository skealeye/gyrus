import pytest

from gyrus import launcher


def test_claude_argv_uses_settings_file(monkeypatch, tmp_path):
    monkeypatch.setattr(launcher, "resolve_claude", lambda: "C:/x/claude.exe")
    argv = launcher.claude_argv("s1", "D:/Git/Gyrus", tmp_path)
    settings = tmp_path / "sessions" / "s1" / "settings.json"
    assert argv == ["C:/x/claude.exe", "--settings", str(settings)]
    assert settings.is_file()


def test_claude_argv_missing_claude_raises(monkeypatch, tmp_path):
    monkeypatch.setattr(launcher, "resolve_claude", lambda: None)
    with pytest.raises(FileNotFoundError, match="claude"):
        launcher.claude_argv("s1", "D:/Git/Gyrus", tmp_path)


def test_session_env_strips_parent_session_markers():
    parent = {"PATH": "C:/bin", "CLAUDECODE": "1", "CLAUDE_CODE_CHILD_SESSION": "1", "CLAUDE_CODE_SESSION_ID": "abc",
              "CLAUDE_PID": "9", "CLAUDE_CODE_ENTRYPOINT": "cli", "CLAUDE_BUDDY_RELEASE_KEY": "keep"}
    env = launcher.session_env(parent)
    assert env == {"PATH": "C:/bin", "CLAUDE_BUDDY_RELEASE_KEY": "keep"}
    assert parent["CLAUDECODE"] == "1"  # caller's dict untouched


def test_claude_argv_continue_appends_flag(monkeypatch, tmp_path):
    monkeypatch.setattr(launcher, "resolve_claude", lambda: "C:/x/claude.exe")
    argv = launcher.claude_argv("s1", "D:/Git/Gyrus", tmp_path, cont=True)
    settings = tmp_path / "sessions" / "s1" / "settings.json"
    assert argv == ["C:/x/claude.exe", "--settings", str(settings), "--continue"]


def test_claude_argv_remote_appends_flag(monkeypatch, tmp_path):
    monkeypatch.setattr(launcher, "resolve_claude", lambda: "C:/x/claude.exe")
    argv = launcher.claude_argv("s1", "D:/Git/Gyrus", tmp_path, remote=True)
    assert argv[-1] == "--remote-control"
    assert "--remote-control" not in launcher.claude_argv("s2", "D:/Git/Gyrus", tmp_path)


def test_claude_argv_resume_verbose_model_effort(monkeypatch, tmp_path):
    monkeypatch.setattr(launcher, "resolve_claude", lambda: "C:/x/claude.exe")
    argv = launcher.claude_argv("s1", "D:/Git/Gyrus", tmp_path, resume="abc-123", verbose=True, remote=True,
                                model="claude-haiku-5-5", effort="high")
    assert argv[3:] == ["--resume", "abc-123", "--remote-control", "--verbose", "--model", "claude-haiku-5-5",
                        "--effort", "high"]
    plain = launcher.claude_argv("s1", "D:/Git/Gyrus", tmp_path, verbose=False)
    assert "--verbose" not in plain and "--resume" not in plain


def test_console_python_swaps_pythonw_for_python(tmp_path):
    # Hooks run inside Claude's hidden console; pythonw.exe has none, so anything it starts flashes a window.
    (tmp_path / "python.exe").write_text("")
    assert launcher.console_python(str(tmp_path / "pythonw.exe")) == str(tmp_path / "python.exe")
    assert launcher.console_python(str(tmp_path / "PYTHONW.EXE")) == str(tmp_path / "python.exe")
    assert launcher.console_python(str(tmp_path / "python.exe")) == str(tmp_path / "python.exe")


def test_console_python_keeps_pythonw_without_a_sibling(tmp_path):
    assert launcher.console_python(str(tmp_path / "pythonw.exe")) == str(tmp_path / "pythonw.exe")


def test_session_env_appends_ffmpeg_dir():
    assert launcher.session_env({"Path": r"C:\x"}, r"D:\ff")["Path"] == r"C:\x;D:\ff"


def test_session_env_sets_path_when_missing():
    assert launcher.session_env({"A": "1"}, r"D:\ff") == {"A": "1", "PATH": r"D:\ff"}


def test_session_env_no_extra_unchanged():
    assert launcher.session_env({"Path": r"C:\x"}) == {"Path": r"C:\x"}


def test_claude_argv_auto_resume_off_goes_in_the_settings_file(monkeypatch, tmp_path):
    import json
    monkeypatch.setattr(launcher, "resolve_claude", lambda: "C:/x/claude.exe")
    launcher.claude_argv("s1", "D:/Git/Gyrus", tmp_path, auto_resume=False)
    data = json.loads((tmp_path / "sessions" / "s1" / "settings.json").read_text())
    assert data["autoContinueAtUsageLimit"] is False
    launcher.claude_argv("s1", "D:/Git/Gyrus", tmp_path)
    assert "autoContinueAtUsageLimit" not in json.loads((tmp_path / "sessions" / "s1" / "settings.json").read_text())
