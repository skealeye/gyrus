"""Where things live, from source or from the PyInstaller one-folder bundle. The one place that knows the difference.

The bundle (packaging/gyrus.spec) is a folder of three exes beside an `_internal` folder; PyInstaller puts the
data files (web UI build, icons) in `_internal`, which it reports as sys._MEIPASS. Never resolve(): mapped drives can be shares.
"""

import sys
from pathlib import Path

APP_EXE = "Gyrus.exe"
HOOK_EXE = "gyrus-hook.exe"  # console subsystem: runs inside Claude's hidden console, so nothing flashes
LAUNCH_EXE = "gyrus-launch.exe"
STUB_EXE = "gyrus-stub.exe"  # tiny native stub; Settings copies it to <install>/bin/gyrus.exe

_REPO = Path(__file__).absolute().parent.parent


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    """The folder holding the exes when frozen; the repo root from source."""
    return Path(sys.executable).absolute().parent if is_frozen() else _REPO


def _data_root() -> Path:
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        return Path(meipass) if meipass else app_dir()
    return _REPO


def web_dist() -> Path:
    return _data_root() / "web" / "dist"


def fonts_dir() -> Path:
    return web_dist() / "fonts"  # vite copies web/public/fonts into the build


def icon_path() -> Path:
    return _data_root() / "assets" / "icons" / "gyrus.ico"


def splash_dir() -> Path:
    return _data_root() / "assets" / "splash"  # the pre-rendered art (scripts/make_splash.py)


def app_exe() -> Path:
    return app_dir() / APP_EXE


def hook_exe() -> Path | None:
    """gyrus-hook.exe beside the app when frozen; None from source (hooks run python -m gyrus.bridge)."""
    return app_dir() / HOOK_EXE if is_frozen() else None


def hook_command(frozen: bool, exe_dir: Path, python: str) -> list[str]:
    """The program Claude Code runs for Gyrus's hooks and status line (the mode and session id follow)."""
    if frozen:
        return [str(exe_dir / HOOK_EXE)]
    # By script path, not `-m gyrus.bridge`: Claude runs hooks from the session's folder, where `gyrus` isn't importable.
    return [python, str(exe_dir / "gyrus" / "bridge" / "__main__.py")]
