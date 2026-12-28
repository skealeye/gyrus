"""gyrus-launch.exe [folder]: hand the folder (or nothing) to the running Gyrus, else start Gyrus.exe.

Exits at once either way. Used by the Explorer menu and the PATH command (Plan 10 task 5). Never creates the data
folder: one made before Gyrus's first real start would stop the one-time copy from the old Gyrus folder.
"""

import os
import subprocess
import sys
from pathlib import Path

from gyrus.app import APP_ID, appdata_root
from gyrus.instance import hand_off_to, read_instance


def _start(args: list[str]) -> None:
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(args, close_fds=True, creationflags=flags, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def fix_arg(arg: str) -> str:
    """Undo the quote Windows' argument parsing leaves on a folder that ends in a backslash. Explorer passes "%V" and
    for a drive or share root (C: or a server share) the closing backslash-quote reads as an escaped quote, so
    the program gets C:" . Strip the stray quotes and give a bare drive or share its backslash back."""
    if not arg.endswith('"'):
        return arg
    path = arg.rstrip('"')
    parts = [p for p in path.split("\\") if p]
    if (len(path) == 2 and path[1] == ":") or (path.startswith("\\\\") and len(parts) == 2):
        return path + "\\"
    return path


def _norm(p: str) -> str:
    return os.path.normcase(os.path.normpath(p))


def no_arg_folder(cwd: str, *, profile: str, system32: str, app_dir: str, bin_dir: str) -> str | None:
    """The folder `gyrus` with no argument opens: the current directory, as Explorer's address bar and cmd set it.
    None (just the window, no new session) when the cwd is where Win+R and bare launches start: the user's profile
    folder, System32, or Gyrus's own folders."""
    if not cwd.strip():
        return None
    here = _norm(cwd)
    if here in (_norm(profile), _norm(system32), _norm(bin_dir)):
        return None
    app = _norm(app_dir)
    if here == app or here.startswith(app + os.sep):
        return None
    return cwd


def find_app_exe(here: Path, self_exe: str, is_file=lambda p: p.is_file()) -> Path:
    """Gyrus.exe beside this exe, or one folder up when this is <install>/bin/gyrus.exe. Windows file
    names ignore case, so bin/gyrus.exe must never count as Gyrus.exe (it would start itself forever)."""
    for folder in (here, here.parent):
        candidate = folder / "Gyrus.exe"
        if _norm(str(candidate)) != _norm(self_exe) and is_file(candidate):
            return candidate
    raise FileNotFoundError("Gyrus.exe")


def _default_folder() -> str | None:
    from gyrus.frozen import app_dir
    here = app_dir()
    if here.name.lower() == "bin":  # run from the install's bin folder: the install folder is one up
        here = here.parent
    return no_arg_folder(os.getcwd(), profile=str(Path.home()),
                         system32=os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32"),
                         app_dir=str(here), bin_dir=str(here / "bin"))


def run(argv: list[str], *, instance_file: Path, app_exe: Path, hand_off=hand_off_to, start=_start,
        default_folder=lambda: None) -> int:
    folder = str(Path(fix_arg(argv[1])).absolute()) if len(argv) > 1 else default_folder()
    running = read_instance(instance_file)
    if running is not None and hand_off(running, folder):
        return 0
    start([str(app_exe)] + ([folder] if folder else []))
    return 0


def main() -> int:
    from gyrus.frozen import app_dir
    try:
        exe = find_app_exe(app_dir(), sys.executable)
        return run(sys.argv, instance_file=appdata_root() / APP_ID / "instance.json", app_exe=exe,
                   default_folder=_default_folder)
    except Exception:
        return 1


if __name__ == "__main__":
    sys.exit(main())
