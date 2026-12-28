"""Hook and status-line entry point that Claude Code runs for Gyrus sessions.

Rules: always exit 0, never raise, print nothing for hooks. Problems go to bridge.log.
"""

import json
import msvcrt
import os
import shutil
import subprocess
import time
from pathlib import Path

from gyrus.bridge.settings import user_statusline_command

STATUSLINE_TIMEOUT = 2.0  # seconds allowed for the user's own status-line command
LOCK_TIMEOUT = 2.0  # seconds to wait for the spool lock


def _lock(f, deadline: float) -> bool:
    """Take an exclusive lock on the first byte of f, retrying until deadline."""
    while True:
        try:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.01)


def _append(home: Path, record: dict) -> None:
    line = (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8")
    with open(home / "spool.lock", "ab") as lock:
        locked = _lock(lock, time.monotonic() + LOCK_TIMEOUT)
        if not locked:
            _log(home, "spool lock not acquired in time; appending unlocked")
        try:
            with open(home / "spool.jsonl", "ab") as f:
                f.write(line)
        finally:
            if locked:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def _log(home: Path, message: str) -> None:
    try:
        with open(home / "bridge.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n")
    except Exception:
        pass


def git_bash() -> str | None:
    """The bash Claude Code uses on Windows for hook and status-line commands."""
    configured = os.environ.get("CLAUDE_CODE_GIT_BASH_PATH")
    if configured and Path(configured).is_file():
        return configured
    git = shutil.which("git")
    if git:
        # git may be Git\cmd\git.exe or Git\mingw64\bin\git.exe; bash lives in Git\bin. Never System32's WSL bash.
        for folder in Path(git).absolute().parents[:3]:
            bash = folder / "bin" / "bash.exe"
            if bash.is_file():
                return str(bash)
    return None


NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # never a console window flashing up for these


def _run_user_statusline(command: str, raw: str) -> bytes:
    # Bytes in, bytes out: the user's status line reaches Claude exactly as it would without Gyrus.
    bash = git_bash()
    argv = [bash, "-c", command] if bash else command
    proc = subprocess.Popen(argv, shell=bash is None, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    try:
        out, _ = proc.communicate(raw.encode("utf-8"), timeout=STATUSLINE_TIMEOUT)
        return out.rstrip(b"\r\n")
    except subprocess.TimeoutExpired:
        # Kill the whole tree; waiting on pipes held by a grandchild would block past the timeout.
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, creationflags=NO_WINDOW)
        return b""


def _write_bytes(stdout, data: bytes) -> None:
    buffer = getattr(stdout, "buffer", None)
    if buffer is None:  # plain text stream (tests)
        stdout.write(data.decode("utf-8", errors="replace"))
        return
    stdout.flush()
    buffer.write(data)
    buffer.flush()


def main(argv: list[str], stdin, stdout, home: Path, claude_home: Path | None = None) -> int:
    try:
        mode, sid = argv[1], argv[2]
        raw = stdin.read()
        try:
            data = json.loads(raw)
        except ValueError:
            data = {"unparsed": raw[:2000]}
        kind = "hook" if mode == "hook" else "status"
        _append(home, {"kind": kind, "sid": sid, "at": time.time(), "data": data})
        if mode == "statusline":
            command = user_statusline_command(claude_home or Path.home() / ".claude")
            if command:
                out = _run_user_statusline(command, raw)
                if out:
                    _write_bytes(stdout, out + b"\n")
    except Exception as e:
        _log(home, f"{argv[1:3]}: {e!r}")
    return 0
