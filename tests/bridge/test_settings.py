import json
import sys
from pathlib import Path

from gyrus import frozen
from gyrus.bridge import main
from gyrus.bridge.settings import HOOK_EVENTS, user_statusline_command, write_session_settings

import io


def test_settings_contains_all_hooks_and_statusline(tmp_path):
    path = write_session_settings("s42", tmp_path, frozen.hook_command(False, frozen.app_dir(), sys.executable))
    data = json.loads(path.read_text())
    assert set(data["hooks"]) == {"SessionStart", "UserPromptSubmit", "Stop", "StopFailure", "Notification",
                                  "SubagentStart", "SubagentStop", "SessionEnd"}
    assert "autoContinueAtUsageLimit" not in data  # auto-resume on: Claude Code's own setting applies
    assert set(HOOK_EVENTS) == set(data["hooks"])
    stop_cmd = data["hooks"]["Stop"][0]["hooks"][0]["command"]
    assert stop_cmd.endswith('__main__.py" hook s42')
    assert "s42" in data["statusLine"]["command"]
    assert path == tmp_path / "sessions" / "s42" / "settings.json"


def test_settings_path_not_unc(monkeypatch):
    monkeypatch.setattr(Path, "mkdir", lambda self, *a, **k: None)
    monkeypatch.setattr(Path, "write_text", lambda self, *a, **k: 0)
    path = write_session_settings("s1", Path("D:/Git/x"), [sys.executable, "-m", "gyrus.bridge"])
    assert str(path).startswith("D:")


def test_user_statusline_command_reads_and_tolerates_missing(tmp_path):
    assert user_statusline_command(tmp_path) is None
    (tmp_path / "settings.json").write_text('{"statusLine": {"type": "command", "command": "buddy.exe"}}')
    assert user_statusline_command(tmp_path) == "buddy.exe"
    (tmp_path / "settings.json").write_text("{broken")
    assert user_statusline_command(tmp_path) is None


def test_never_touches_user_settings(tmp_path):
    claude_home = tmp_path / "claude"
    claude_home.mkdir()
    settings = claude_home / "settings.json"
    settings.write_text('{"statusLine": {"type": "command", "command": "echo hi"}}')
    before = (settings.read_bytes(), settings.stat().st_mtime_ns)
    write_session_settings("s1", tmp_path, [sys.executable, "-m", "gyrus.bridge"])
    main(["bridge", "statusline", "s1"], io.StringIO("{}"), io.StringIO(), tmp_path, claude_home)
    main(["bridge", "hook", "s1"], io.StringIO("{}"), io.StringIO(), tmp_path, claude_home)
    assert (settings.read_bytes(), settings.stat().st_mtime_ns) == before


# ---- v1.0.8: per-session settings folders are cleaned up ----

def test_remove_session_settings_deletes_that_sessions_folder_only(tmp_path):
    from gyrus.bridge.settings import remove_session_settings
    a = write_session_settings("a1", tmp_path, [sys.executable])
    b = write_session_settings("b2", tmp_path, [sys.executable])
    remove_session_settings("a1", tmp_path)
    assert not a.parent.exists() and b.is_file()
    remove_session_settings("a1", tmp_path)  # already gone: quiet
    remove_session_settings("../x", tmp_path)  # not a session id: ignored


def test_prune_removes_only_old_folders(tmp_path):
    import os
    import time
    from gyrus.bridge.settings import prune_session_settings
    old = write_session_settings("old", tmp_path, [sys.executable])
    new = write_session_settings("new", tmp_path, [sys.executable])
    t = time.time() - 10 * 86400
    os.utime(old, (t, t))
    os.utime(old.parent, (t, t))
    assert prune_session_settings(tmp_path, max_age_days=7) == 1
    assert not old.parent.exists() and new.is_file()
    assert prune_session_settings(tmp_path / "nowhere", max_age_days=7) == 0


def test_settings_auto_resume_off_turns_claudes_continue_off(tmp_path):
    path = write_session_settings("s7", tmp_path, [sys.executable, "-m", "gyrus.bridge"], auto_resume=False)
    assert json.loads(path.read_text())["autoContinueAtUsageLimit"] is False
