import json
import os
import sys
from pathlib import Path

from gyrus import frozen
from gyrus.bridge.settings import write_session_settings

REPO = Path(__file__).absolute().parent.parent


def test_hook_command_source_vs_frozen(tmp_path):
    python = r"C:\Py\python.exe"
    assert frozen.hook_command(False, tmp_path, python) == [python, str(tmp_path / "gyrus" / "bridge" / "__main__.py")]
    exe_dir = Path(r"C:\Program Files\Gyrus")
    assert frozen.hook_command(True, exe_dir, python) == [str(exe_dir / "gyrus-hook.exe")]


def test_session_settings_run_the_hook_exe_when_frozen(tmp_path):
    exe_dir = Path(r"C:\Users\A B\AppData\Local\Programs\Gyrus")
    path = write_session_settings("s7", tmp_path, frozen.hook_command(True, exe_dir, sys.executable))
    data = json.loads(path.read_text(encoding="utf-8"))
    exe = str(exe_dir / "gyrus-hook.exe")
    assert data["hooks"]["Stop"][0]["hooks"][0]["command"] == f'"{exe}" hook s7'  # quoted: the path has a space
    assert data["statusLine"]["command"] == f'"{exe}" statusline s7'


def test_frozen_paths(monkeypatch, tmp_path):
    # from source: the repo's own folders
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)
    assert frozen.is_frozen() is False
    assert frozen.app_dir() == REPO
    assert frozen.web_dist() == REPO / "web" / "dist"
    assert frozen.fonts_dir() == REPO / "web" / "dist" / "fonts"
    assert frozen.icon_path() == REPO / "assets" / "icons" / "gyrus.ico"
    assert frozen.hook_exe() is None

    # PyInstaller one-folder: exes beside an _internal folder that holds the data files
    app = tmp_path / "Gyrus"
    internal = app / "_internal"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(internal), raising=False)
    monkeypatch.setattr(sys, "executable", str(app / "Gyrus.exe"))
    assert frozen.is_frozen() is True
    assert frozen.app_dir() == app
    assert frozen.web_dist() == internal / "web" / "dist"
    assert frozen.fonts_dir() == internal / "web" / "dist" / "fonts"
    assert frozen.icon_path() == internal / "assets" / "icons" / "gyrus.ico"
    assert frozen.hook_exe() == app / "gyrus-hook.exe"
    assert frozen.app_exe() == app / "Gyrus.exe"


def test_source_hook_runs_from_any_folder(tmp_path):
    """Claude runs hooks from the session's folder, where `gyrus` isn't importable: the spool must still get the record."""
    import subprocess

    env = {**os.environ, "APPDATA": str(tmp_path), "XDG_DATA_HOME": str(tmp_path)}
    env.pop("PYTHONPATH", None)
    cmd = frozen.hook_command(False, REPO, sys.executable)
    work = tmp_path / "elsewhere"
    work.mkdir()
    done = subprocess.run([*cmd, "hook", "s9"], cwd=work, env=env, input='{"hook_event_name":"SessionStart","session_id":"c1"}',
                          text=True, capture_output=True, timeout=60)
    assert done.returncode == 0
    assert "No module named" not in done.stderr
    assert any(p.name == "spool.jsonl" and p.stat().st_size > 0 for p in tmp_path.rglob("spool.jsonl"))


def test_session_settings_quote_every_part_of_the_source_command(tmp_path):
    cmd = frozen.hook_command(False, Path(r"D:\Git\Gyrus"), r"D:\Git\Gyrus\.venv\Scripts\python.exe")
    data = json.loads(write_session_settings("s7", tmp_path, cmd).read_text(encoding="utf-8"))
    assert data["hooks"]["Stop"][0]["hooks"][0]["command"] == (
        r'"D:\Git\Gyrus\.venv\Scripts\python.exe" "D:\Git\Gyrus\gyrus\bridge\__main__.py" hook s7')
