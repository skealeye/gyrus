import sys
import traceback
from pathlib import Path

if __package__ in (None, ""):  # run by script path from source (hooks): put the repo root on the import path
    sys.path.insert(0, str(Path(__file__).absolute().parent.parent.parent))


def run() -> int:
    from gyrus.app import data_dir
    from gyrus.bridge import main

    # Claude pipes UTF-8; Windows would otherwise decode stdin and encode stdout as cp1252.
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    return main(sys.argv, sys.stdin, sys.stdout, data_dir())


def _log_failure() -> None:
    """Claude swallows hook errors, so leave a trace where the user can find it."""
    try:
        from gyrus.app import data_dir

        with open(Path(data_dir()) / "bridge-errors.log", "a", encoding="utf-8") as f:
            f.write(traceback.format_exc() + "\n")
    except BaseException:
        pass


try:
    code = run()
except BaseException:  # a broken hook must never disturb Claude Code
    _log_failure()
    code = 0
sys.exit(0 if code is None else code)
